// Aceptación live TRV-07: API -> spool firmado -> recolector -> Elasticsearch.
// Solo genera una sonda GET de salud y comprueba permisos sobre su propio evento.
import assert from 'node:assert/strict';
import {createHash, createPublicKey, randomUUID, verify} from 'node:crypto';
import {existsSync, mkdirSync, readFileSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '../..');
const secretDirectory = join(root, '.local/audit');
const requestIdArg = process.argv.indexOf('--request-id');
const requestId = requestIdArg >= 0 ? process.argv[requestIdArg + 1] : `audit-probe-${randomUUID()}`;
assert.match(requestId ?? '', /^[A-Za-z0-9._-]{1,64}$/);
const skipGenerate = process.argv.includes('--skip-generate');
const probeOnly = process.argv.includes('--probe-only');
assert.ok(!(skipGenerate && probeOnly), 'probe-only generates a probe');
const search = 'http://localhost:9201';
const password = user => readFileSync(join(secretDirectory, `${user === 'audit_reader' ? 'reader' : 'ingest'}-password`), 'utf8').trim();

async function request(path, {user, method = 'GET', body} = {}) {
  const headers = {'Content-Type': 'application/json'};
  if (user) headers.Authorization = `Basic ${Buffer.from(`${user}:${password(user)}`).toString('base64')}`;
  const response = await fetch(search + path, {
    method, headers, body: body ? JSON.stringify(body) : undefined, signal: AbortSignal.timeout(10000),
  });
  const data = await response.json();
  return {status: response.status, data};
}

const sorted = value => Array.isArray(value) ? value.map(sorted) : value && typeof value === 'object'
  ? Object.fromEntries(Object.keys(value).sort().map(key => [key, sorted(value[key])])) : value;

async function run() {
  const directory = join(root, '.verification');
  if (!existsSync(directory)) mkdirSync(directory);
  const proofFile = join(directory, `audit-probe-${requestId}.json`);
  let healthProof;
  if (!skipGenerate) {
    const response = await fetch('http://localhost:8001/api/health', {
      headers: {'X-Request-ID': requestId}, signal: AbortSignal.timeout(10000),
    });
    assert.equal(response.status, 200, 'API must be healthy');
    assert.equal(response.headers.get('X-Request-ID'), requestId);
    let searchAvailable = false;
    try { searchAvailable = (await request('/corestream-audit-v1/_search')).status === 401; }
    catch { /* A stopped search engine must not block the API or lose the probe. */ }
    healthProof = {observedAt: new Date().toISOString(), requestId, apiStatus: response.status, searchAvailable};
    writeFileSync(proofFile, JSON.stringify(healthProof, null, 2) + '\n', {mode: 0o600});
  } else if (existsSync(proofFile)) {
    healthProof = JSON.parse(readFileSync(proofFile, 'utf8'));
  }
  if (probeOnly) { console.log(JSON.stringify(healthProof, null, 2)); return; }
  assert.equal((await request('/corestream-audit-v1/_search')).status, 401, 'anonymous search denied');
  let event;
  for (let attempt = 0; attempt < 30; attempt++) {
    const response = await request('/corestream-audit-v1/_search', {
      user: 'audit_reader', method: 'POST', body: {query: {term: {request_id: requestId}}, size: 10},
    });
    assert.equal(response.status, 200, 'reader search allowed');
    event = response.data.hits.hits.map(hit => hit._source).find(value => value.kind === 'request');
    if (event) break;
    await new Promise(resolve => setTimeout(resolve, 1000));
  }
  assert.ok(event, 'correlated event must reach the real search engine');
  assert.equal(event.http.route, '/api/health');
  assert.equal(event.http.status, 200);
  assert.equal(event.outcome, 'success');
  assert.equal(event.integrity.algorithm, 'Ed25519');
  const integrity = {...event.integrity};
  const signature = integrity.signature;
  const expected = integrity.payload_sha256;
  delete integrity.signature;
  delete integrity.payload_sha256;
  const bytes = Buffer.from(JSON.stringify(sorted({...event, integrity})));
  const digest = createHash('sha256').update(bytes).digest();
  assert.equal(digest.toString('hex'), expected, 'content hash verified independently in Node');
  assert.match(integrity.key_id, /^[0-9a-f]{32}$/);
  const publicKey = createPublicKey(readFileSync(join(root, 'backend/.local/audit/public', `${integrity.key_id}.pem`)));
  assert.ok(verify(null, digest, publicKey, Buffer.from(signature, 'base64')), 'trusted public key verifies signature');
  const permissions = {};
  for (const user of ['audit_reader', 'audit_ingest']) {
    const checked = ['read', 'create_doc', 'index', 'write', 'delete', 'manage'];
    const response = await request('/_security/user/_has_privileges', {
      user, method: 'POST', body: {index: [{names: ['corestream-audit-v1'], privileges: checked}]},
    });
    assert.equal(response.status, 200);
    const grants = response.data.index['corestream-audit-v1'];
    for (const privilege of checked) {
      assert.equal(grants[privilege], privilege === (user === 'audit_reader' ? 'read' : 'create_doc'), `${user}/${privilege}`);
    }
    permissions[user] = grants;
  }
  const document = `/corestream-audit-v1/_doc/${event.event_id}`;
  for (const user of ['audit_reader', 'audit_ingest']) {
    assert.equal((await request(document, {user, method: 'PUT', body: event})).status, 403, `${user} cannot overwrite`);
    assert.equal((await request(`/corestream-audit-v1/_doc/${randomUUID()}`, {user, method: 'DELETE'})).status, 403, `${user} cannot delete`);
  }
  assert.equal((await request(`/corestream-audit-v1/_create/${event.event_id}`, {
    user: 'audit_ingest', method: 'PUT', body: event,
  })).status, 409, 'duplicate event rejected without overwriting');
  assert.equal((await request('/corestream-audit-v1/_search', {user: 'audit_ingest'})).status, 403, 'ingest cannot read');
  const consoleResponse = await fetch('http://localhost:5601/api/data_views', {
    headers: {Authorization: `Basic ${Buffer.from(`audit_reader:${password('audit_reader')}`).toString('base64')}`},
    signal: AbortSignal.timeout(10000),
  });
  assert.equal(consoleResponse.status, 200, 'auditor can consult the Kibana data view');
  const consoleViews = await consoleResponse.json();
  assert.ok(consoleViews.data_view.some(view => view.id === 'corestream-audit-v1'));
  const report = {verifiedAt: new Date().toISOString(), requestId, eventId: event.event_id,
    generatedHealthProbe: !skipGenerate, realSearchEngine: true, independentSignatureVerification: true,
    anonymousSearchDenied: true, overwriteDenied: true, deleteDenied: true, duplicateCreateStatus: 409,
    consoleReaderVerified: true, permissions};
  if (healthProof) report.healthProbe = healthProof;
  writeFileSync(join(directory, `audit-check-${requestId}.json`), JSON.stringify(report, null, 2) + '\n', {mode: 0o600});
  console.log(JSON.stringify(report, null, 2));
}

run().catch(error => { console.error(`Audit acceptance failed: ${error.message}`); process.exitCode = 1; });
