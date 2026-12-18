// Prepara una sesión Discover con Saved Objects y el esquema del tag v9.5.6.
// Conserva sesiones existentes y nunca imprime credenciales ni modifica negocio.
import assert from 'node:assert/strict';
import {randomUUID} from 'node:crypto';
import {mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const origin = 'http://localhost:5601';
const id = 'corestream-audit-discover-v1';
const path = `/api/saved_objects/search/${id}`;
const url = `${origin}/app/discover#/view/${id}`;
const verifyOnly = process.argv.includes('--verify-only');
assert.ok(process.argv.slice(2).every(arg => arg === '--verify-only'), 'unsupported argument');

// Columnas casi siempre presentes; actor.id, resource.* y request_id siguen al expandir la fila.
const columns = ['occurred_at', 'action', 'outcome', 'actor.role', 'http.method', 'http.route',
  'http.status', 'source.ip'];
// El chequeo de salud de Docker llega cada pocos segundos, sin actor ni recurso: se excluye
// de la primera pestaña para que se vea la actividad real. Un chequeo fallido sigue en «Errores».
const tabs = [
  ['todos', 'Actividad', 'not action : "http.health_check"'],
  ['errores', 'Errores y parciales', 'outcome : (error or partial) or http.status >= 500'],
  ['rechazos', 'Accesos rechazados', 'outcome : denied or http.status : (401 or 403)'],
  ['cambios', 'Cambios confirmados', 'action : "database.commit"'],
];
const indexReference = 'kibanaSavedObjectMeta.searchSourceJSON.index';
const references = [{name: indexReference, type: 'index-pattern', id: 'corestream-audit-v1'}];
const configuration = {
  title: 'CoreStream — Auditoría',
  description: 'TRV-07 local: eventos, errores, rechazos y commits confirmados. '
    + 'Actor por UUID/rol; detalles del evento al expandir la fila. Últimos 7 días.',
  tabs: tabs.map(([tabId, label, expression]) => ({
    id: tabId, label,
    attributes: {
      kibanaSavedObjectMeta: {searchSourceJSON: JSON.stringify({indexRefName: indexReference,
        query: {language: 'kuery', query: expression}, filter: []})},
      columns,
      grid: {columns: {'occurred_at': {width: 190}, 'action': {width: 210},
        'outcome': {width: 100}, 'actor.role': {width: 130}, 'http.method': {width: 90},
        'http.route': {width: 260}, 'http.status': {width: 90}}},
      sort: [['occurred_at', 'desc']],
      timeRestore: true, timeRange: {from: 'now-7d', to: 'now'},
      refreshInterval: {pause: true, value: 10000},
      rowsPerPage: 25, rowHeight: 2,
      hideChart: false, hideTable: false, isTextBasedQuery: false,
    },
  })),
};

function authorization(user) {
  const filename = user === 'audit_reader' ? 'reader-password' : 'elastic-password';
  const password = readFileSync(join(root, '.local/audit', filename), 'utf8').trim();
  assert.ok(password, 'local console credential is missing');
  return `Basic ${Buffer.from(`${user}:${password}`).toString('base64')}`;
}

async function request(endpoint, {user = 'audit_reader', method = 'GET', body} = {}) {
  const response = await fetch(origin + endpoint, {
    method,
    headers: {Authorization: authorization(user), 'Content-Type': 'application/json',
      'kbn-xsrf': 'corestream-audit', 'x-elastic-internal-origin': 'kibana'},
    body: body === undefined ? undefined : JSON.stringify(body),
    signal: AbortSignal.timeout(30000),
  }).catch(error => { throw Error(`${method} ${endpoint.split('?')[0]}: ${error.message}`); });
  const data = response.headers.get('content-type')?.includes('application/json')
    ? await response.json() : undefined;
  return {status: response.status, data};
}

function matches(saved) {
  const current = saved?.attributes?.tabs ?? [];
  return current.length === tabs.length && current.every((tab, index) =>
    tab.id === tabs[index][0] && tab.label === tabs[index][1]
    && JSON.parse(tab.attributes.kibanaSavedObjectMeta.searchSourceJSON).query.query === tabs[index][2]
    && JSON.stringify(tab.attributes.columns) === JSON.stringify(columns));
}

async function run() {
  let saved = await request(path);
  let created = false;
  let updated = false;
  if (saved.status === 404 && !verifyOnly) {
    const result = await request(`${path}?overwrite=false`, {
      user: 'elastic', method: 'POST', body: {attributes: configuration, references},
    });
    assert.ok([200, 409].includes(result.status), 'create the dedicated audit Discover session');
    created = result.status === 200;
    saved = await request(path);
  } else if (saved.status === 200 && !verifyOnly && !matches(saved.data)) {
    // Una vista creada con una versión anterior de este script se actualiza a la actual.
    const result = await request(`${path}?overwrite=true`, {
      user: 'elastic', method: 'POST', body: {attributes: configuration, references},
    });
    assert.equal(result.status, 200, 'update the dedicated audit Discover session');
    updated = true;
    saved = await request(path);
  }
  assert.equal(saved.status, 200, 'reader can open the saved Discover session');
  // Al iniciar sesión, Kibana abre directamente la vista de auditoría en vez de «Welcome home».
  const defaultRoute = `/app/discover#/view/${id}`;
  let settings = await request('/api/kibana/settings', {user: 'elastic'});
  if (settings.data?.settings?.defaultRoute?.userValue !== defaultRoute && !verifyOnly) {
    const result = await request('/api/kibana/settings', {
      user: 'elastic', method: 'POST', body: {changes: {defaultRoute}},
    });
    assert.equal(result.status, 200, 'set the audit view as Kibana default route');
    settings = await request('/api/kibana/settings', {user: 'elastic'});
  }
  assert.equal(settings.data?.settings?.defaultRoute?.userValue, defaultRoute, 'audit view is the default route');
  assert.equal(saved.data.id, id);
  assert.equal(saved.data.attributes.tabs.length, 4);
  assert.deepEqual(saved.data.references, references);
  for (const [index, tab] of saved.data.attributes.tabs.entries()) {
    assert.equal(tab.id, tabs[index][0]);
    const source = JSON.parse(tab.attributes.kibanaSavedObjectMeta.searchSourceJSON);
    assert.equal(source.query.query, tabs[index][2]);
    assert.equal(source.query.language, 'kuery');
    assert.equal(source.indexRefName, indexReference);
    assert.deepEqual(tab.attributes.columns, columns);
    assert.deepEqual(tab.attributes.sort, configuration.tabs[index].attributes.sort);
    assert.equal(tab.attributes.timeRange.from, 'now-7d');
    assert.equal(tab.attributes.timeRange.to, 'now');
    assert.equal(tab.attributes.timeRestore, true);
  }
  // Un intento idéntico sobre la configuración guardada debe ser rechazado.
  // La prueba de borrado siempre usa un ID nuevo e inexistente.
  assert.equal((await request(path, {method: 'PUT', body: {
    attributes: saved.data.attributes, references: saved.data.references,
  }})).status, 403,
    'reader cannot change the Discover session');
  assert.equal((await request(`/api/saved_objects/search/audit-missing-${randomUUID()}`, {
    method: 'DELETE',
  })).status, 403, 'reader cannot delete Discover sessions');
  const shell = await fetch(`${origin}/app/discover`, {
    headers: {Authorization: authorization('audit_reader')}, signal: AbortSignal.timeout(30000),
  });
  assert.equal(shell.status, 200, 'authenticated Discover HTML is available');
  assert.ok(shell.headers.get('content-type')?.includes('text/html'));
  await shell.body?.cancel();
  const report = {verifiedAt: new Date().toISOString(), id, url, created, updated, defaultRoute,
    readerSessionStatus: saved.status, readerWriteDenied: true, readerDeleteDenied: true,
    consoleShellStatus: shell.status, tabs: tabs.map(([tabId, label, query]) => ({id: tabId, label, query})),
    columns, timeRange: {from: 'now-7d', to: 'now'}};
  mkdirSync(join(root, '.verification'), {recursive: true});
  writeFileSync(join(root, '.verification/audit-console-report.json'),
    JSON.stringify(report, null, 2) + '\n', {mode: 0o600});
  console.log(JSON.stringify(report, null, 2));
}

run().catch(error => {
  console.error(`Audit console setup failed: ${error.message}`);
  process.exitCode = 1;
});
