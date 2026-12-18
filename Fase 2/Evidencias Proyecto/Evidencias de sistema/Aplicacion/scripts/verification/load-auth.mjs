// Volumen y sesiones repetidas V-01 a V-08 (docs/plan-pruebas.md, sección 8), sobre la empresa de pruebas.
// Uso: node scripts/verification/load-auth.mjs --scenario <nombre> [opciones] [--reset-limits]
//   repeat    V-01  un usuario ingresa varias veces           --attempts 10 --wrong
//   sessions  V-03  un usuario con 3 sesiones; cierra una
//   logout    V-04  sesiones que cierran a la vez              --users 20
//   burst     V-05  usuarios distintos ingresan a la vez       --users 30
//   capacity  V-06  usuarios distintos con IP simulada         --users 50   (requiere docker-compose.qa.yml)
//   read      V-07  lectura concurrente                        --sessions 10 --vus 50 --duration 60
//   ws        V-08  conexiones de tiempo real                  --sessions 10 --connections 50 --duration 120
// Límites del backend: 8 ingresos por correo y 20 por IP cada 5 minutos, contando también los correctos.
// --reset-limits vacía solo esos contadores en Redis antes de empezar, para repetir una medición.
import {API, arg, call, intArg, latency, login, pool, qaAccounts, resetRateLimits, statuses, writeReport} from './qa-common.mjs';

const scenario = arg('scenario', null);
const qa = qaAccounts();
if (!qa || !qa.users.length) {
  console.error('Sin usuarios de prueba: ejecutar app.scripts.qa_users create (ver docs/plan-pruebas.md).');
  process.exit(2);
}
if (arg('reset-limits', false)) resetRateLimits();

const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const users = n => {
  if (n > qa.users.length) throw new Error(`Se piden ${n} usuarios y el lote tiene ${qa.users.length}: crear más con qa_users`);
  return qa.users.slice(0, n);
};

async function sessionsFor(n) {
  const accounts = users(n);
  const results = [];
  for (const account of accounts) results.push({account, ...(await login(account.email, qa.password))});
  const tokens = results.filter(r => r.token).map(r => r.token);
  if (tokens.length < n) throw new Error(`Solo ${tokens.length} de ${n} ingresos funcionaron (${JSON.stringify(statuses(results))}); esperar 5 minutos o usar --reset-limits`);
  return tokens;
}

const scenarios = {
  async repeat() {
    const attempts = intArg('attempts', 10, 50);
    const wrong = Boolean(arg('wrong', false));
    const email = qa.users[0].email;
    const samples = [];
    for (let i = 1; i <= attempts; i++) {
      const result = await login(email, wrong ? 'Incorrecta-123!' : qa.password);
      samples.push({attempt: i, status: result.status, ms: result.ms, retryAfter: result.retryAfter});
      if (result.token) await call('/api/auth/logout', {method: 'POST', token: result.token});
    }
    const first429 = samples.find(s => s.status === 429);
    const ok = samples.slice(0, 8).every(s => s.status === (wrong ? 401 : 200)) && samples.slice(8).every(s => s.status === 429);
    return {ok, expectation: `intentos 1-8: ${wrong ? 401 : 200}; desde el 9.º: 429 con Retry-After`,
      firstBlockedAttempt: first429?.attempt ?? null, retryAfterSeconds: first429?.retryAfter ?? null,
      statuses: statuses(samples), latency: latency(samples), samples};
  },

  async sessions() {
    const email = qa.users[0].email;
    const tokens = [];
    for (let i = 0; i < 3; i++) {
      const result = await login(email, qa.password);
      if (!result.token) throw new Error(`ingreso ${i + 1}: HTTP ${result.status}`);
      tokens.push(result.token);
    }
    const before = await Promise.all(tokens.map(token => call('/api/auth/me', {token})));
    const closed = await call('/api/auth/logout', {method: 'POST', token: tokens[0]});
    const after = await Promise.all(tokens.map(token => call('/api/auth/me', {token})));
    await Promise.all(tokens.slice(1).map(token => call('/api/auth/logout', {method: 'POST', token})));
    const ok = before.every(r => r.status === 200) && closed.status === 200 && after[0].status === 401
      && after.slice(1).every(r => r.status === 200);
    return {ok, expectation: '3 sesiones válidas; cerrar la primera solo invalida esa',
      before: before.map(r => r.status), logout: closed.status, after: after.map(r => r.status)};
  },

  async logout() {
    const n = intArg('users', 20, 20);
    const tokens = await sessionsFor(n);
    const closing = await Promise.all(tokens.map(token => call('/api/auth/logout', {method: 'POST', token})));
    const after = await Promise.all(tokens.map(token => call('/api/auth/me', {token})));
    const ok = closing.every(r => r.status === 200) && after.every(r => r.status === 401);
    return {ok, expectation: `${n} cierres correctos y ningún token sigue válido`,
      logout: {statuses: statuses(closing), latency: latency(closing)}, afterLogout: statuses(after)};
  },

  async burst() {
    const n = intArg('users', 30, 200);
    const results = await Promise.all(users(n).map(account => login(account.email, qa.password)));
    await Promise.all(results.filter(r => r.token).map(r => call('/api/auth/logout', {method: 'POST', token: r.token})));
    const granted = results.filter(r => r.status === 200).length;
    const blocked = results.filter(r => r.status === 429).length;
    const ok = granted <= 20 && granted + blocked === n && (n <= 20 || blocked > 0);
    return {ok, expectation: 'a lo sumo 20 ingresos por IP cada 5 minutos; el resto 429',
      granted, blocked, statuses: statuses(results), latency: latency(results)};
  },

  async capacity() {
    const n = intArg('users', 50, 200);
    // Cada usuario virtual simula su propia IP. Solo sirve con XFF_CLIENT_POSITION=1 (docker-compose.qa.yml).
    const results = await Promise.all(users(n).map((account, i) =>
      login(account.email, qa.password, {'X-Forwarded-For': `10.250.${Math.floor(i / 250)}.${(i % 250) + 1}`})));
    await Promise.all(results.filter(r => r.token).map(r => call('/api/auth/logout', {method: 'POST', token: r.token})));
    const errors = results.filter(r => r.status >= 500 || r.status === 0).length;
    const blocked = results.filter(r => r.status === 429).length;
    return {ok: errors === 0 && blocked === 0, expectation: `${n} ingresos simultáneos sin errores 5xx`,
      note: blocked ? 'Hubo 429: el backend no está con docker-compose.qa.yml (XFF_CLIENT_POSITION=1)' : undefined,
      errors5xx: errors, blocked, statuses: statuses(results), latency: latency(results)};
  },

  async read() {
    const tokens = await sessionsFor(intArg('sessions', 10, 20));
    const vus = intArg('vus', 50, 500);
    const seconds = intArg('duration', 60, 600);
    const paths = ['/api/applications/', '/api/notifications/unread-count'];
    const deadline = Date.now() + seconds * 1000;
    const samples = [];
    await pool(Array.from({length: vus}, (_, i) => i), vus, async vu => {
      let i = 0;
      while (Date.now() < deadline) {
        const result = await call(paths[i++ % paths.length], {token: tokens[vu % tokens.length]});
        samples.push({status: result.status, ms: result.ms});
      }
    });
    await Promise.all(tokens.map(token => call('/api/auth/logout', {method: 'POST', token})));
    const errors = samples.filter(s => s.status >= 500 || s.status === 0).length;
    return {ok: errors === 0, expectation: `${vus} usuarios virtuales durante ${seconds} s sin errores 5xx`,
      requests: samples.length, requestsPerSecond: Math.round(samples.length / seconds), errors5xx: errors,
      statuses: statuses(samples), latency: latency(samples)};
  },

  async ws() {
    const tokens = await sessionsFor(intArg('sessions', 10, 20));
    const total = intArg('connections', 50, 500);
    const seconds = intArg('duration', 120, 1200);
    const ids = await Promise.all(tokens.map(async token => (await call('/api/auth/me', {token})).data.id));
    const connections = await pool(Array.from({length: total}, (_, i) => i), 20, async i => {
      const token = tokens[i % tokens.length];
      const ticket = await call('/api/auth/ws-ticket', {method: 'POST', token});
      if (ticket.status !== 200) return {connected: false, reason: `ticket HTTP ${ticket.status}`};
      const url = `${API.replace(/^http/, 'ws')}/api/ws/${ids[i % ids.length]}?ticket=${encodeURIComponent(ticket.data.ticket)}`;
      const state = {connected: false, pings: 0, closedEarly: null, socket: new WebSocket(url)};
      await new Promise(resolve => {
        const timer = setTimeout(resolve, 10000);
        state.socket.addEventListener('message', event => {
          const message = JSON.parse(event.data);
          if (message.type === 'connected') { state.connected = true; clearTimeout(timer); resolve(); }
          if (message.type === 'ping') { state.pings++; state.socket.send(JSON.stringify({type: 'pong'})); }
        });
        state.socket.addEventListener('close', event => { if (!state.done) state.closedEarly = event.code; clearTimeout(timer); resolve(); });
      });
      return state;
    });
    await sleep(seconds * 1000);
    for (const c of connections) { if (c.socket) { c.done = true; c.socket.close(1000); } }
    await Promise.all(tokens.map(token => call('/api/auth/logout', {method: 'POST', token})));
    const connected = connections.filter(c => c.connected).length;
    const dropped = connections.filter(c => c.connected && c.closedEarly !== null).length;
    return {ok: connected === total && dropped === 0, expectation: `${total} conexiones abiertas ${seconds} s sin cortes`,
      connected, dropped, pingsReceived: connections.reduce((sum, c) => sum + (c.pings ?? 0), 0),
      closeCodes: connections.filter(c => c.closedEarly !== null).map(c => c.closedEarly)};
  },
};

if (!scenarios[scenario]) {
  console.error(`Escenario desconocido. Opciones: ${Object.keys(scenarios).join(', ')}`);
  process.exit(2);
}
const startedAt = new Date().toISOString();
let result;
try {
  result = await scenarios[scenario]();
} catch (error) {
  result = {ok: false, error: error.message};
}
const report = {kind: 'load', scenario, api: API, clientCode: qa.clientCode, startedAt, finishedAt: new Date().toISOString(), ...result};
const file = await writeReport(`load-${scenario}`, report);
const {samples, ...summary} = report;
console.log(JSON.stringify(summary, null, 2));
console.log(`\n${report.ok ? 'CUMPLE' : 'NO CUMPLE'}: ${report.expectation ?? report.error}. Reporte: ${file}`);
process.exitCode = report.ok ? 0 : 1;
