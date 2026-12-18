// Pruebas destructivas controladas D-04, D-06 y D-07 (docs/plan-pruebas.md, sección 7) sobre la instalación
// local: detienen y reanudan servicios con `docker compose stop/start/restart` (nunca `down -v`) y comprueban
// que no se pierden datos. Exige --confirm porque deja servicios caídos unos segundos.
// Uso: node scripts/verification/destructive.mjs --confirm [--only d04,d06,d07]
import {spawnSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {readFileSync} from 'node:fs';
import {join} from 'node:path';
import {performance} from 'node:perf_hooks';

import {API, arg, call, writeReport} from './qa-common.mjs';
import {projectRoot} from './paths.mjs';

if (!arg('confirm', false)) {
  console.error('Estas pruebas detienen servicios de la instalación local. Ejecutar con --confirm.');
  process.exit(2);
}
const only = String(arg('only', 'd04,d06,d07')).split(',');
const COMPOSE = ['compose', '-f', 'docker-compose.yml', '-f', 'docker-compose.trv01.yml', '--profile', 'audit', '--profile', 'mail'];
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const results = [];

function docker(...args) {
  const r = spawnSync('docker', [...COMPOSE, ...args], {cwd: projectRoot, encoding: 'utf8'});
  if (r.status !== 0) throw new Error(`docker ${args.join(' ')}: ${r.stderr.trim().split('\n').pop()}`);
  return r.stdout.trim();
}

function health(service) {
  const id = docker('ps', '-q', service);
  const r = spawnSync('docker', ['inspect', '--format', '{{.State.Health.Status}}', id], {encoding: 'utf8'});
  return r.stdout.trim();
}

async function waitHealthy(service, seconds = 180) {
  const started = performance.now();
  for (let i = 0; i < seconds; i++) {
    if (health(service) === 'healthy') return Math.round((performance.now() - started) / 1000);
    await sleep(1000);
  }
  throw new Error(`${service} no volvió a healthy en ${seconds} s`);
}

function sql(query) {
  const r = spawnSync('docker', ['compose', 'exec', '-T', 'postgres', 'psql', '-U', 'corestream', '-d', 'corestream', '-tAc', query],
    {cwd: projectRoot, encoding: 'utf8'});
  return r.stdout.trim();
}

async function searchByPrefix(prefix) {
  const password = readFileSync(join(projectRoot, '.local/audit/reader-password'), 'utf8').trim();
  const response = await fetch('http://localhost:9201/corestream-audit-v1/_search', {
    method: 'POST',
    headers: {'Content-Type': 'application/json', Authorization: `Basic ${Buffer.from(`audit_reader:${password}`).toString('base64')}`},
    body: JSON.stringify({size: 100, _source: ['event_id', 'request_id'], query: {prefix: {request_id: prefix}}}),
    signal: AbortSignal.timeout(10000),
  });
  const data = await response.json();
  return (data.hits?.hits ?? []).map(h => h._source);
}

async function record(id, name, expected, run) {
  const started = performance.now();
  try {
    const {ok, observed, details} = await run();
    results.push({id, name, expected, observed, ok, details, seconds: Math.round((performance.now() - started) / 1000)});
  } catch (error) {
    results.push({id, name, expected, observed: `error: ${error.message}`, ok: false, seconds: Math.round((performance.now() - started) / 1000)});
  }
  console.log(`${results.at(-1).ok ? 'OK   ' : 'FALLA'} ${id} ${name}: ${results.at(-1).observed}`);
}

if (only.includes('d04')) {
  await record('D-04', 'Caída de Elasticsearch sin pérdida de eventos', 'API responde; al volver, los 20 eventos se indexan sin duplicados', async () => {
    const prefix = `qa-d04-${randomUUID()}`;
    docker('stop', 'audit-search');
    const during = [];
    for (let i = 0; i < 20; i++) during.push((await call('/api/health', {headers: {'X-Request-ID': `${prefix}-${i}`}})).status);
    docker('start', 'audit-search');
    const recovery = await waitHealthy('audit-search');
    let events = [];
    for (let i = 0; i < 90 && events.length < 20; i++) { await sleep(2000); events = await searchByPrefix(prefix); }
    const unique = new Set(events.map(e => e.event_id)).size;
    const apiOk = during.every(s => s === 200);
    return {ok: apiOk && events.length === 20 && unique === 20,
      observed: `API ${apiOk ? '200 en las 20 peticiones' : JSON.stringify(during)}; motor de vuelta en ${recovery} s; ${events.length} eventos indexados, ${unique} distintos`,
      details: {requestIdPrefix: prefix, statusesDuringOutage: during, indexed: events.length, distinct: unique}};
  });
}

if (only.includes('d06')) {
  await record('D-06', 'Caída de Redis', 'Salud 503 durante la caída; vuelve a 200 sin intervención', async () => {
    const before = (await call('/api/health')).status;
    docker('stop', 'redis');
    await sleep(3000);
    const during = await call('/api/health');
    const loginDuring = await call('/api/auth/login', {method: 'POST', body: {email: 'qa-001@pruebas-qa.example.com', password: 'x'}});
    docker('start', 'redis');
    const recovery = await waitHealthy('redis');
    let after = 0;
    for (let i = 0; i < 30 && after !== 200; i++) { await sleep(1000); after = (await call('/api/health')).status; }
    return {ok: before === 200 && during.status === 503 && loginDuring.status !== 200 && after === 200,
      observed: `antes ${before}; durante ${during.status} (${JSON.stringify(during.data?.checks ?? {})}); ingreso durante ${loginDuring.status}; Redis de vuelta en ${recovery} s; después ${after}`,
      details: {before, during: during.status, checksDuring: during.data?.checks, loginDuring: loginDuring.status, after}};
  });
}

if (only.includes('d07')) {
  await record('D-07', 'Reinicio del backend en plena operación', 'Sin pérdida de datos; la API vuelve sola', async () => {
    const counts = () => sql("select (select count(*) from users) || '/' || (select count(*) from applications) || '/' || (select count(*) from tickets)");
    const before = counts();
    const timeline = [];
    let running = true;
    const probe = (async () => {
      while (running) {
        const r = await call('/api/health', {timeout: 3000});
        timeline.push({t: Date.now(), status: r.status});
        await sleep(250);
      }
    })();
    await sleep(1500);
    docker('restart', 'backend');
    await waitHealthy('backend');
    await sleep(1500);
    running = false;
    await probe;
    const failures = timeline.filter(x => x.status !== 200);
    const downtime = failures.length ? Math.round((failures.at(-1).t - failures[0].t) / 100) / 10 : 0;
    const after = counts();
    return {ok: before === after && timeline.at(-1)?.status === 200,
      observed: `usuarios/proyectos/tickets antes ${before}, después ${after}; ${failures.length} sondeos fallidos (~${downtime} s sin servicio); último sondeo ${timeline.at(-1)?.status}`,
      details: {countsBefore: before, countsAfter: after, probes: timeline.length, failedProbes: failures.length, downtimeSeconds: downtime}};
  });
}

const report = {kind: 'destructive', ranAt: new Date().toISOString(), api: API,
  passed: results.filter(r => r.ok).length, failed: results.filter(r => !r.ok).length, results};
const file = await writeReport('destructive', report);
console.log(`\n${report.passed} aprobadas, ${report.failed} con falla. Reporte: ${file}`);
process.exitCode = report.failed ? 1 : 0;
