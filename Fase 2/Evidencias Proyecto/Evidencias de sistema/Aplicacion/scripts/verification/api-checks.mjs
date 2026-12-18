// Pruebas funcionales y de seguridad en vivo contra la API (docs/plan-pruebas.md, secciones 5 y 6),
// con los usuarios sintéticos de la empresa de pruebas. Crea un dispositivo de prueba y lo borra al final.
// Uso: node scripts/verification/api-checks.mjs
import {spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {performance} from 'node:perf_hooks';

import {API, call, qaAccounts, writeReport} from './qa-common.mjs';
import {projectRoot} from './paths.mjs';

const qa = qaAccounts();
if (!qa || qa.users.length < 2) {
  console.error('Se necesitan al menos 2 usuarios de prueba: ejecutar app.scripts.qa_users create.');
  process.exit(2);
}
const results = [];

async function check(id, name, expected, run) {
  const started = performance.now();
  try {
    const {ok, observed} = await run();
    results.push({id, name, expected, observed, ok, ms: Math.round(performance.now() - started)});
  } catch (error) {
    results.push({id, name, expected, observed: `error: ${error.message}`, ok: false, ms: Math.round(performance.now() - started)});
  }
}

/** Ingreso que conserva las cookies de renovación (refresh y CSRF) para las pruebas de sesión. */
async function session(email) {
  const response = await fetch(`${API}/api/auth/login`, {
    method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({email, password: qa.password}),
    signal: AbortSignal.timeout(15000),
  });
  const data = await response.json();
  if (response.status !== 200) throw new Error(`login HTTP ${response.status}`);
  const cookies = Object.fromEntries(response.headers.getSetCookie().map(c => c.split(';')[0].split('=')).map(([k, ...v]) => [k, v.join('=')]));
  return {token: data.access_token, cookies};
}

async function refresh(cookies, withCsrf) {
  const response = await fetch(`${API}/api/auth/refresh`, {
    method: 'POST',
    headers: {Cookie: `refresh_token=${cookies.refresh_token}; csrf_token=${cookies.csrf_token}`,
      ...(withCsrf ? {'X-CSRF-Token': cookies.csrf_token} : {})},
    signal: AbortSignal.timeout(15000),
  });
  return response.status;
}

function wsOutcome(url) {
  return new Promise(resolve => {
    const socket = new WebSocket(url);
    const timer = setTimeout(() => { socket.close(); resolve('sin respuesta'); }, 8000);
    socket.addEventListener('message', event => {
      if (JSON.parse(event.data).type === 'connected') { clearTimeout(timer); socket.close(1000); resolve('connected'); }
    });
    socket.addEventListener('close', event => { clearTimeout(timer); resolve(`cerrado ${event.code}`); });
    socket.addEventListener('error', () => { clearTimeout(timer); resolve('rechazado'); });
  });
}

function foreignApplicationId() {
  // Solo lectura: un proyecto de otra empresa, para comprobar que no es visible (S-04).
  const sql = "select a.id from applications a join clients c on c.id = a.client_id where c.code <> '" + qa.clientCode.replace(/'/g, '') + "' limit 1";
  const result = spawnSync('docker', ['compose', 'exec', '-T', 'postgres', 'psql', '-U', 'corestream', '-d', 'corestream', '-tAc', sql],
    {cwd: projectRoot, encoding: 'utf8'});
  return result.status === 0 ? result.stdout.trim() : '';
}

const [a, b] = [qa.users[0], qa.users[1]];
const userA = await session(a.email);
const userB = await session(b.email);

await check('S-01', 'Token alterado', '401', async () => {
  const [head, payload, signature] = userA.token.split('.');
  const tampered = `${head}.${payload}.${signature.slice(0, -2)}${signature.endsWith('AA') ? 'BB' : 'AA'}`;
  const r = await call('/api/auth/me', {token: tampered});
  return {ok: r.status === 401, observed: `HTTP ${r.status}`};
});
await check('S-03', 'Rol insuficiente (DEVELOPER crea proyecto e invita)', '403 y 403', async () => {
  const project = await call('/api/applications/', {method: 'POST', token: userA.token, body: {name: `QA ${randomUUID()}`}});
  const invite = await call('/api/invitations/', {method: 'POST', token: userA.token, body: {email: 'nadie@example.com', role: 'DEVELOPER'}});
  return {ok: project.status === 403 && invite.status === 403, observed: `HTTP ${project.status} y ${invite.status}`};
});
await check('S-04', 'Proyecto de otra empresa por su UUID', '404 al leer y al borrar', async () => {
  const id = foreignApplicationId();
  if (!id) return {ok: false, observed: 'no hay proyectos en otras empresas para probar'};
  const read = await call(`/api/applications/${id}`, {token: userA.token});
  const remove = await call(`/api/applications/${id}`, {method: 'DELETE', token: userA.token});
  return {ok: read.status === 404 && remove.status === 404, observed: `HTTP ${read.status} y ${remove.status}`};
});
await check('S-05', 'Renovar sesión sin cabecera CSRF', '403 sin cabecera; 200 con cabecera', async () => {
  const fresh = await session(a.email);
  const without = await refresh(fresh.cookies, false);
  const withHeader = await refresh(fresh.cookies, true);
  return {ok: without === 403 && withHeader === 200, observed: `HTTP ${without} y ${withHeader}`};
});
await check('S-06', 'client_id en el cuerpo para cambiar de empresa', '422', async () => {
  const r = await call('/api/auth/me', {method: 'PUT', token: userA.token, body: {client_id: randomUUID()}});
  return {ok: r.status === 422, observed: `HTTP ${r.status}`};
});
await check('S-08', 'Campo más largo que el límite (nombre de 300 caracteres)', '422, nunca 500', async () => {
  const r = await call('/api/auth/me', {method: 'PUT', token: userA.token, body: {full_name: 'x'.repeat(300)}});
  return {ok: r.status === 422, observed: `HTTP ${r.status}`};
});

let deviceId = null;
await check('F-03', 'Registro de dispositivo idempotente', '201 y luego 200, mismo id', async () => {
  const body = {fcm_token: `qa-evidence-${randomUUID()}`, platform: 'ANDROID', device_name: 'QA evidencia'};
  const first = await call('/api/devices/', {method: 'POST', token: userA.token, body});
  const second = await call('/api/devices/', {method: 'POST', token: userA.token, body});
  deviceId = first.data?.id ?? null;
  return {ok: first.status === 201 && second.status === 200 && first.data?.id === second.data?.id,
    observed: `HTTP ${first.status} y ${second.status}`};
});
await check('F-04', 'Borrar el dispositivo de otro usuario', '403 o 404, sin efecto', async () => {
  if (!deviceId) return {ok: false, observed: 'sin dispositivo de prueba'};
  const r = await call(`/api/devices/${deviceId}`, {method: 'DELETE', token: userB.token});
  const still = await call('/api/devices/', {token: userA.token});
  const exists = Array.isArray(still.data) && still.data.some(d => d.id === deviceId);
  return {ok: [403, 404].includes(r.status) && exists, observed: `HTTP ${r.status}; el dispositivo sigue: ${exists}`};
});
await check('F-05', 'Preferencias push con un tipo de aviso inexistente', '422; las válidas se guardan (200)', async () => {
  // El contrato vigente es {enabled, muted_types}; el horario de silencio de la especificación (§4.4-4.5)
  // no está implementado (docs/contratos-api.md) y se registra como brecha, no como caso de esta prueba.
  const invalid = await call('/api/devices/preferences', {method: 'PUT', token: userA.token,
    body: {enabled: true, muted_types: ['NO_EXISTE']}});
  const valid = await call('/api/devices/preferences', {method: 'PUT', token: userA.token,
    body: {enabled: true, muted_types: []}});
  return {ok: invalid.status === 422 && valid.status === 200, observed: `HTTP ${invalid.status} y ${valid.status}`};
});
await check('F-06', 'Ticket de tiempo real reutilizado', 'primer uso conecta; el segundo se rechaza', async () => {
  const me = await call('/api/auth/me', {token: userA.token});
  const ticket = await call('/api/auth/ws-ticket', {method: 'POST', token: userA.token});
  const url = `${API.replace(/^http/, 'ws')}/api/ws/${me.data.id}?ticket=${encodeURIComponent(ticket.data.ticket)}`;
  const first = await wsOutcome(url);
  const second = await wsOutcome(url);
  return {ok: first === 'connected' && second !== 'connected', observed: `${first}; ${second}`};
});
await check('F-08', 'Función del plan Profesional disponible', '200 en incidencias', async () => {
  const r = await call('/api/incidents/', {token: userA.token});
  return {ok: r.status === 200, observed: `HTTP ${r.status}`};
});
await check('F-01', 'Cierre de sesión revoca el acceso y la renovación', '401 con el token y 401 al renovar', async () => {
  const s = await session(a.email);
  const closed = await fetch(`${API}/api/auth/logout`, {method: 'POST',
    headers: {Authorization: `Bearer ${s.token}`, Cookie: `refresh_token=${s.cookies.refresh_token}; csrf_token=${s.cookies.csrf_token}`},
    signal: AbortSignal.timeout(15000)});
  const me = await call('/api/auth/me', {token: s.token});
  const renewed = await refresh(s.cookies, true);
  return {ok: closed.status === 200 && me.status === 401 && renewed === 401,
    observed: `logout HTTP ${closed.status}; token HTTP ${me.status}; renovar HTTP ${renewed}`};
});

if (deviceId) await call(`/api/devices/${deviceId}`, {method: 'DELETE', token: userA.token});
await call('/api/auth/logout', {method: 'POST', token: userA.token});
await call('/api/auth/logout', {method: 'POST', token: userB.token});

const report = {kind: 'api-checks', ranAt: new Date().toISOString(), api: API, clientCode: qa.clientCode,
  passed: results.filter(r => r.ok).length, failed: results.filter(r => !r.ok).length, results};
const file = await writeReport('api-checks', report);
for (const r of results) console.log(`${r.ok ? 'OK   ' : 'FALLA'} ${r.id.padEnd(5)} ${r.name.padEnd(52)} esperado: ${r.expected} | obtenido: ${r.observed}`);
console.log(`\n${report.passed} aprobadas, ${report.failed} con falla. Reporte: ${file}`);
process.exitCode = report.failed ? 1 : 0;
