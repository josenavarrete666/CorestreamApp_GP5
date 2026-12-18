// Pruebas de humo H-01 a H-08 (docs/plan-pruebas.md, sección 4): ¿está todo arriba y respondiendo?
// Solo un ingreso y consultas; no modifica datos. Uso: node scripts/verification/smoke.mjs [--with-audit]
import {spawnSync} from 'node:child_process';
import {join} from 'node:path';
import {performance} from 'node:perf_hooks';

import {API, arg, call, login, qaAccounts, writeReport} from './qa-common.mjs';
import {projectRoot} from './paths.mjs';

const WEB = arg('web', 'http://localhost:7358');
const PANEL = arg('panel', 'http://localhost:7359');
const MAILPIT = arg('mailpit', 'http://localhost:8025');
const KIBANA = arg('kibana', 'http://localhost:5601');
const checks = [];

async function check(id, name, run) {
  const started = performance.now();
  try {
    const detail = await run();
    checks.push({id, name, ok: true, detail, ms: Math.round(performance.now() - started)});
  } catch (error) {
    checks.push({id, name, ok: false, detail: error.message, ms: Math.round(performance.now() - started)});
  }
}

const skip = (id, name, reason) => checks.push({id, name, ok: null, detail: reason, ms: 0});

async function httpOk(url) {
  const response = await fetch(url, {signal: AbortSignal.timeout(10000)});
  if (response.status !== 200) throw new Error(`HTTP ${response.status}`);
  return 'HTTP 200';
}

function waitConnected(url) {
  return new Promise((resolve, reject) => {
    const socket = new WebSocket(url);
    const timer = setTimeout(() => { socket.close(); reject(new Error('sin mensaje connected en 10 s')); }, 10000);
    socket.addEventListener('message', event => {
      const message = JSON.parse(event.data);
      if (message.type === 'connected') { clearTimeout(timer); socket.close(1000); resolve('mensaje connected recibido'); }
    });
    socket.addEventListener('error', () => { clearTimeout(timer); reject(new Error('conexión rechazada')); });
  });
}

await check('H-01', 'Salud de la API', async () => {
  const result = await call('/api/health');
  const checksOk = result.data?.checks && Object.values(result.data.checks).every(value => value === 'ok');
  if (result.status !== 200 || !checksOk) throw new Error(`HTTP ${result.status} ${JSON.stringify(result.data?.checks ?? {})}`);
  return `HTTP 200, ${Object.keys(result.data.checks).join(', ')} en ok`;
});
await check('H-02a', 'App web', () => httpOk(WEB));
await check('H-02b', 'Panel de plataforma', () => httpOk(PANEL));

const qa = qaAccounts();
if (!qa || !qa.users.length) {
  const reason = 'sin usuarios de prueba: ejecutar app.scripts.qa_users create (ver docs/plan-pruebas.md)';
  for (const [id, name] of [['H-03', 'Ingreso y perfil'], ['H-04', 'Consultas con sesión'], ['H-05', 'Tiempo real']]) skip(id, name, reason);
} else {
  let token = null;
  let userId = null;
  await check('H-03', 'Ingreso y perfil', async () => {
    const result = await login(qa.users[0].email, qa.password);
    if (result.status === 202) throw new Error('la empresa de pruebas exige 2FA: desactivarlo para el humo');
    if (!result.token) throw new Error(`login HTTP ${result.status}`);
    token = result.token;
    const me = await call('/api/auth/me', {token});
    if (me.status !== 200 || !me.data?.plan) throw new Error(`perfil HTTP ${me.status}`);
    userId = me.data.id;
    return `rol ${me.data.role}, empresa ${me.data.client?.code}, plan ${me.data.plan.code}`;
  });
  await check('H-04', 'Consultas con sesión', async () => {
    if (!token) throw new Error('sin sesión');
    const [apps, unread] = await Promise.all([call('/api/applications/', {token}), call('/api/notifications/unread-count', {token})]);
    if (apps.status !== 200 || unread.status !== 200) throw new Error(`HTTP ${apps.status} y ${unread.status}`);
    return `proyectos y no leídas en HTTP 200 (${Math.round(apps.ms)} y ${Math.round(unread.ms)} ms)`;
  });
  await check('H-05', 'Tiempo real', async () => {
    if (!token || !userId) throw new Error('sin sesión');
    const ticket = await call('/api/auth/ws-ticket', {method: 'POST', token});
    if (ticket.status !== 200) throw new Error(`ticket HTTP ${ticket.status}`);
    const wsUrl = `${API.replace(/^http/, 'ws')}/api/ws/${userId}?ticket=${encodeURIComponent(ticket.data.ticket)}`;
    return waitConnected(wsUrl);
  });
  if (token) await call('/api/auth/logout', {method: 'POST', token});
}

await check('H-06', 'Ruta protegida sin token', async () => {
  const result = await call('/api/applications/');
  if (result.status !== 401) throw new Error(`HTTP ${result.status}, se esperaba 401`);
  return 'HTTP 401';
});
await check('H-07', 'Mailpit', () => httpOk(MAILPIT));
await check('H-08a', 'Kibana', () => httpOk(`${KIBANA}/login`));
if (arg('with-audit', false)) {
  await check('H-08b', 'Auditoría de punta a punta', async () => {
    const result = spawnSync(process.execPath, [join(projectRoot, 'scripts/verification/check-audit.mjs')], {encoding: 'utf8', timeout: 170000});
    if (result.status !== 0) throw new Error(`check-audit terminó con código ${result.status}`);
    return 'check-audit.mjs con código 0';
  });
} else {
  skip('H-08b', 'Auditoría de punta a punta', 'usar --with-audit para incluir check-audit.mjs (tarda un minuto)');
}

const failed = checks.filter(c => c.ok === false);
const report = {kind: 'smoke', ranAt: new Date().toISOString(), api: API, passed: checks.filter(c => c.ok).length,
  failed: failed.length, skipped: checks.filter(c => c.ok === null).length, checks};
const file = await writeReport('smoke', report);
for (const c of checks) console.log(`${c.ok === null ? 'OMITIDA' : c.ok ? 'OK     ' : 'FALLA  '} ${c.id.padEnd(6)} ${c.name.padEnd(28)} ${c.detail}`);
console.log(`\n${report.passed} aprobadas, ${report.failed} con falla, ${report.skipped} omitidas. Reporte: ${file}`);
process.exitCode = failed.length ? 1 : 0;
