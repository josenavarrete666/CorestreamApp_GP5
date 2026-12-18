// Aceptación A/B TRV-01 contra el stack Compose de ensayo (HTTP/WS reales, FCM simulado).
// node scripts/verification/trv01-acceptance.mjs seed-legacy | accept | fixtures
// Solo usa cuentas sintéticas de .verification/trv01/rehearsal.json; no imprime secretos.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {readFile, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const output = path.join(root, '.verification/trv01');
const API = process.env.TRV01_API ?? 'http://localhost:8091';
const config = JSON.parse(await readFile(path.join(output, 'rehearsal.json'), 'utf8'));
const statePath = path.join(output, 'rehearsal-state.json');
const checks = [];
const check = (name, value = true) => { assert.ok(value, name); checks.push(name); console.log(`ok - ${name}`); };
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));

class Session {
  constructor(base) { this.base = base; this.cookies = {}; this.access = null; }
  async call(method, url, {body, headers = {}, raw, anonymous} = {}) {
    const response = await fetch(url.startsWith('/') ? API + url : url, {method, headers: {
      ...(body === undefined || raw ? {} : {'Content-Type': 'application/json'}),
      ...(this.access && !anonymous ? {Authorization: `Bearer ${this.access}`} : {}),
      ...(Object.keys(this.cookies).length ? {Cookie: Object.entries(this.cookies).map(([k, v]) => `${k}=${v}`).join('; ')} : {}),
      ...headers,
    }, body: raw ?? (body === undefined ? undefined : JSON.stringify(body)), redirect: 'manual'});
    for (const line of response.headers.getSetCookie()) {
      const [pair] = line.split(';'); const at = pair.indexOf('=');
      this.cookies[pair.slice(0, at)] = pair.slice(at + 1).replace(/^"|"$/g, '');
    }
    const text = await response.text();
    let json; try { json = JSON.parse(text); } catch { json = undefined; }
    return {status: response.status, json, text};
  }
  async login(email, password) {
    const r = await this.call('POST', `${this.base}/login`, {body: {email, password}});
    assert.equal(r.status, 200, `login ${r.text}`);
    this.access = r.json.access_token;
    return r.json;
  }
}
const business = () => new Session('/api/auth');
const platform = () => new Session('/api/platform/auth');
const ok = (r, status = 200) => { assert.equal(r.status, status, r.text); return r.json; };

async function openSocket(session, userId) {
  const ticket = ok(await session.call('POST', '/api/auth/ws-ticket')).ticket;
  const socket = new WebSocket(`${API.replace('http', 'ws')}/api/ws/${userId}?ticket=${ticket}`);
  const frames = []; const state = {closed: null, frames};
  socket.addEventListener('message', event => frames.push(JSON.parse(event.data)));
  socket.addEventListener('close', event => { state.closed = event.code; state.closedAt = Date.now(); });
  await new Promise((resolve, reject) => {
    socket.addEventListener('open', resolve, {once: true});
    socket.addEventListener('error', () => reject(Error('ws')), {once: true});
  });
  for (let i = 0; i < 50 && !frames.some(f => f.type === 'connected'); i++) await delay(100);
  assert.ok(frames.some(f => f.type === 'connected'));
  return {socket, state, ticket};
}
const waitClose = async (state, limit) => {
  const started = Date.now();
  while (state.closed === null && Date.now() - started < limit) await delay(100);
  return {code: state.closed, elapsed: Date.now() - started};
};
function psql(sql) {
  return execFileSync('wsl', ['-d', 'Ubuntu-24.04', '-u', 'root', '--cd', root, '--exec', '/bin/bash',
    'scripts/verification/trv01-rehearsal.sh', 'psql', sql], {encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore']}).trim();
}

async function seedCompany(session, label) {
  const application = ok(await session.call('POST', '/api/applications/', {body: {name: `App ${label}`}}), 201);
  const epic = ok(await session.call('POST', '/api/epics/', {body: {title: `Epic ${label}`, application_id: application.id}}), 201);
  return {application: application.id, epic: epic.id};
}
async function createDeveloper(admin, label) {
  const email = `dev-${label}-${randomUUID().slice(0, 8)}@example.com`;
  const invitation = ok(await admin.call('POST', '/api/invitations/', {body: {email, role: 'DEVELOPER'}}), 201);
  const password = `Dev-${randomUUID()}!`;
  ok(await new Session('').call('POST', `/api/invitations/${invitation.token}/accept`, {body: {full_name: `Dev ${label}`, password}}), 201);
  const session = business();
  await session.login(email, password);
  const profile = ok(await session.call('GET', '/api/auth/me'));
  return {session, id: profile.id, email, password, token: invitation.token};
}
async function createTicket(admin, epic, assignee, title) {
  return ok(await admin.call('POST', '/api/tickets/', {body: {title, epic_id: epic, assignee_id: assignee}}), 201);
}
async function upload(session, epicId, content) {
  const started = ok(await session.call('POST', '/api/documents/upload-url', {body: {
    filename: 'fixture.txt', content_type: 'text/plain', size: content.length, epic_id: epicId}}));
  assert.equal((await session.call('PUT', started.url, {raw: content, headers: {...started.headers}, anonymous: true})).status, 200);
  return ok(await session.call('POST', '/api/documents/confirm', {body: {upload_token: started.upload_token}}), 201);
}

const action = process.argv[2];
if (action === 'seed-legacy') {
  const admin = business();
  await admin.login(config.admin_email, config.admin_password);
  const ids = await seedCompany(admin, 'legacy');
  const ticket = await createTicket(admin, ids.epic, null, 'Ticket legacy');
  const document = await upload(admin, ids.epic, 'contenido-legacy');
  await writeFile(statePath, JSON.stringify({...ids, ticket: ticket.id, document: document.id, legacy_access: admin.access}));
  console.log(JSON.stringify({seeded: true, health: (await admin.call('GET', '/api/health')).json?.status}));
} else if (action === 'accept') {
  const state = JSON.parse(await readFile(statePath, 'utf8'));
  const stale = business(); stale.access = state.legacy_access;
  check('token legacy anterior rechazado', (await stale.call('GET', '/api/auth/me')).status === 401);
  const adminA = business();
  const tokenA = await adminA.login(config.admin_email, config.admin_password);
  check('ADMIN existente conserva contraseña y queda en la empresa inicial', tokenA.client_id === config.initial_client_id);
  check('recursos legacy visibles en la empresa inicial', (await adminA.call('GET', `/api/tickets/${state.ticket}`)).status === 200);
  const legacyUrl = ok(await adminA.call('GET', `/api/documents/${state.document}/download-url`)).url;
  check('documento legacy descargable sin renombrar', (await adminA.call('GET', legacyUrl, {anonymous: true})).text === 'contenido-legacy');

  const operator = platform();
  await operator.login(config.operator_email, config.operator_password);
  check('plataforma no accede a contenido empresarial', (await operator.call('GET', '/api/tickets/')).status === 401);
  check('ADMIN empresarial no accede a plataforma', (await adminA.call('GET', '/api/platform/clients/')).status === 401);
  const code = `ensayo-b-${randomUUID().slice(0, 8)}`;
  const emailB = `admin-${code}@example.com`;
  const created = ok(await operator.call('POST', '/api/platform/clients/', {body: {name: 'Empresa B de ensayo', code, admin_email: emailB, plan: 'PROFESSIONAL'}}), 201);
  check('alta de empresa pendiente de primer ADMIN', created.client.onboarding_status === 'pending');
  const passwordB = `Admin-${randomUUID()}!`;
  const accepted = await new Session('').call('POST', `/api/invitations/${created.invitation.token}/accept`, {body: {full_name: 'Admin B', password: passwordB}});
  check('invitación crea el primer ADMIN', accepted.status === 201);
  check('invitación consumida no se reutiliza', (await new Session('').call('POST', `/api/invitations/${created.invitation.token}/accept`, {body: {full_name: 'Otra', password: passwordB}})).status === 410);
  const adminB = business();
  const tokenB = await adminB.login(emailB, passwordB);
  const clientB = created.client.id;
  check('ADMIN B pertenece a la empresa nueva', tokenB.client_id === clientB);
  check('alta completada no reemite', (await operator.call('POST', `/api/platform/clients/${clientB}/initial-admin-invitation`)).status === 409);

  const idsB = await seedCompany(adminB, 'B');
  for (const [path_, session] of [[`/api/tickets/${state.ticket}`, adminB], [`/api/applications/${state.application}`, adminB],
    [`/api/epics/${state.epic}`, adminB], [`/api/documents/${state.document}/download-url`, adminB],
    [`/api/applications/${idsB.application}`, adminA], [`/api/epics/${idsB.epic}`, adminA]]) {
    check(`404 entre empresas en ${path_.replace(/[0-9a-f-]{36}/, '{id}')}`, (await session.call('GET', path_)).status === 404);
  }
  check('listados sin datos ajenos', !(await adminB.call('GET', '/api/applications/')).text.includes('App legacy')
    && !(await adminA.call('GET', '/api/applications/')).text.includes('App B'));
  check('asignar empresa en el body devuelve 422', (await adminA.call('POST', '/api/applications/', {body: {name: 'X', client_id: clientB}})).status === 422);

  const devA = await createDeveloper(adminA, 'a');
  const devB = await createDeveloper(adminB, 'b');
  check('RBAC: developer no crea aplicaciones', (await devA.session.call('POST', '/api/applications/', {body: {name: 'No'}})).status === 403);
  const ticketA = await createTicket(adminA, state.epic, devA.id, 'Trabajo A');
  check('RBAC: ADMIN no inicia trabajo', (await adminA.call('POST', `/api/tickets/${ticketA.id}/start`)).status === 403);

  const socketA = await openSocket(devA.session, devA.id);
  const socketB = await openSocket(devB.session, devB.id);
  ok(await devA.session.call('POST', `/api/tickets/${ticketA.id}/start`));
  await createTicket(adminA, state.epic, devA.id, 'Aviso solo A');
  await delay(1000);
  check('WS A recibe sus eventos', socketA.state.frames.some(f => ['update', 'notification'].includes(f.type)));
  check('WS B no recibe eventos de A', !socketB.state.frames.some(f => ['update', 'notification'].includes(f.type)));
  const reused = await new Promise(resolve => {
    const socket = new WebSocket(`${API.replace('http', 'ws')}/api/ws/${devA.id}?ticket=${socketA.ticket}`);
    socket.addEventListener('open', () => resolve('open'));
    socket.addEventListener('close', () => resolve('closed'));
  });
  check('ticket WS de un solo uso', reused === 'closed');

  const fcm = `ensayo-${randomUUID()}`;
  const register = (session, token) => session.call('POST', '/api/devices/', {body: {fcm_token: token, platform: 'ANDROID'}});
  check('registro de dispositivo en A', (await register(devA.session, fcm)).status === 201);
  const conflict = await register(devB.session, fcm);
  check('token activo no se transfiere a B', conflict.status === 409 && conflict.json.code === 'DEVICE_BINDING_CONFLICT');
  const logoutDev = await createDeveloper(adminA, 'a2');
  ok(await register(logoutDev.session, `seq-${fcm}`), 201);
  const lateCredential = business(); await lateCredential.login(logoutDev.email, logoutDev.password);
  check('logout desactiva el dispositivo propio', ok(await logoutDev.session.call('POST', '/api/auth/logout', {body: {fcm_token: `seq-${fcm}`}})).device_deactivated === true);
  check('el teléfono pasa a B tras el logout', (await register(devB.session, `seq-${fcm}`)).status === 201);
  check('logout tardío de A no afecta a B', ok(await lateCredential.call('POST', '/api/auth/logout', {body: {fcm_token: `seq-${fcm}`}})).device_deactivated === false);
  check('B conserva la vinculación', psql(`SELECT count(*) FROM user_devices WHERE token='seq-${fcm}' AND is_active AND client_id='${clientB}'`) === '1');

  const documentB = await upload(adminB, idsB.epic, 'contenido-b');
  check('clave nueva bajo el prefijo de empresa', psql(`SELECT file_path LIKE 'clients/${clientB}/documents/%' FROM documents WHERE id='${documentB.id}'`) === 't');
  check('A no obtiene URL de documento B', (await adminA.call('GET', `/api/documents/${documentB.id}/download-url`)).status === 404);

  const started = Date.now();
  ok(await operator.call('POST', `/api/platform/clients/${clientB}/suspend`));
  const closed = await waitClose(socketB.state, 30000);
  check(`suspensión cierra WS 4403 con aviso (${Date.now() - started} ms)`, closed.code === 4403);
  const blocked = await devB.session.call('GET', '/api/tickets/');
  check('empresa suspendida bloqueada con código', blocked.status === 403 && blocked.json.code === 'CLIENT_SUSPENDED');
  check('A sigue operando y su WS abierto', (await devA.session.call('GET', '/api/tickets/')).status === 200 && socketA.state.closed === null);
  check('suspensión desactiva dispositivos de B', psql(`SELECT count(*) FROM user_devices WHERE client_id='${clientB}' AND is_active`) === '0');
  ok(await operator.call('POST', `/api/platform/clients/${clientB}/reactivate`));
  check('JWT previos no reviven tras reactivar', (await devB.session.call('GET', '/api/tickets/')).status === 401);
  await devB.session.login(devB.email, devB.password);
  check('nuevo login tras reactivar', (await devB.session.call('GET', '/api/tickets/')).status === 200);

  // Aviso perdido: cambio directo en BD, sin publicar en Redis.
  const silent = await openSocket(devB.session, devB.id);
  const silentStart = Date.now();
  psql(`UPDATE clients SET status='SUSPENDED', auth_version=auth_version+1 WHERE id='${clientB}'`);
  const silentClosed = await waitClose(silent.state, 30000);
  check(`sin aviso Redis cierra dentro de 30 s (${Date.now() - silentStart} ms)`, silentClosed.code === 4403 && Date.now() - silentStart <= 30000);
  ok(await operator.call('POST', `/api/platform/clients/${clientB}/reactivate`));
  socketA.socket.close();
  check('auditoría de plataforma y salud', (await new Session('').call('GET', '/api/health')).json.status === 'ok');
  await writeFile(path.join(output, 'acceptance-report.json'), JSON.stringify({
    finished_at: new Date().toISOString(), checks, delivery: 'FCM simulado; no acredita entrega Android'}, null, 2));
  console.log(JSON.stringify({passed: checks.length}));
} else if (action === 'fixtures') {
  // Cuentas A/B frescas para Edge y la sesión Android: se guardan solo en .verification.
  const operator = platform();
  await operator.login(config.operator_email, config.operator_password);
  const adminA = business();
  await adminA.login(config.admin_email, config.admin_password);
  const ids = JSON.parse(await readFile(statePath, 'utf8'));
  const devA = await createDeveloper(adminA, 'android-a');
  const code = `android-b-${randomUUID().slice(0, 8)}`;
  const emailB = `admin-${code}@example.com`, passwordB = `Admin-${randomUUID()}!`;
  const created = ok(await operator.call('POST', '/api/platform/clients/', {body: {name: 'Empresa Android B', code, admin_email: emailB, plan: 'PROFESSIONAL'}}), 201);
  ok(await new Session('').call('POST', `/api/invitations/${created.invitation.token}/accept`, {body: {full_name: 'Admin Android B', password: passwordB}}), 201);
  const adminB = business(); await adminB.login(emailB, passwordB);
  const devB = await createDeveloper(adminB, 'android-b');
  const seeded = await seedCompany(adminB, 'Android B');
  await writeFile(path.join(output, 'acceptance-fixtures.json'), JSON.stringify({
    company_a: {admin: {email: config.admin_email, password: config.admin_password}, developer: {email: devA.email, password: devA.password, id: devA.id}, epic: ids.epic},
    company_b: {id: created.client.id, code, admin: {email: emailB, password: passwordB}, developer: {email: devB.email, password: devB.password, id: devB.id}, epic: seeded.epic},
  }, null, 2));
  console.log(JSON.stringify({fixtures: '.verification/trv01/acceptance-fixtures.json'}));
} else { throw Error('Uso: seed-legacy | accept | fixtures'); }
process.exit(0);
