// Utilidades compartidas por smoke.mjs y load-auth.mjs (docs/plan-pruebas.md).
// Sin dependencias: Node 22 trae fetch y WebSocket.
import {spawnSync} from 'node:child_process';
import {existsSync, readFileSync} from 'node:fs';
import {writeFile} from 'node:fs/promises';
import {join} from 'node:path';
import {performance} from 'node:perf_hooks';

import {artifactFile, projectRoot} from './paths.mjs';

export const API = process.env.CS_API_URL || 'http://localhost:8001';
const QA_DIR = join(projectRoot, 'backend', '.local', 'qa');

export function arg(name, fallback) {
  const index = process.argv.indexOf(`--${name}`);
  if (index < 0) return fallback;
  const value = process.argv[index + 1];
  return value === undefined || value.startsWith('--') ? true : value;
}

export function intArg(name, fallback, max) {
  const value = Number.parseInt(arg(name, fallback), 10);
  if (!Number.isInteger(value) || value < 1 || (max && value > max)) throw new Error(`--${name} debe estar entre 1 y ${max ?? 'el máximo'}`);
  return value;
}

/** Usuarios sintéticos creados por `app.scripts.qa_users`; la contraseña nunca se imprime. */
export function qaAccounts() {
  const manifest = join(QA_DIR, 'manifest.json');
  const secret = join(QA_DIR, 'qa-password');
  if (!existsSync(manifest) || !existsSync(secret)) return null;
  const data = JSON.parse(readFileSync(manifest, 'utf8'));
  return {clientCode: data.client_code, users: data.users, password: readFileSync(secret, 'utf8').trim()};
}

export async function call(path, {method = 'GET', token, body, headers = {}, timeout = 15000} = {}) {
  const started = performance.now();
  try {
    const response = await fetch(API + path, {
      method,
      headers: {'Content-Type': 'application/json', ...(token ? {Authorization: `Bearer ${token}`} : {}), ...headers},
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: AbortSignal.timeout(timeout),
    });
    const text = await response.text();
    let data = null;
    try { data = text ? JSON.parse(text) : null; } catch { data = null; }
    return {status: response.status, data, ms: performance.now() - started, retryAfter: response.headers.get('retry-after')};
  } catch (error) {
    return {status: 0, data: null, ms: performance.now() - started, error: error.name};
  }
}

export async function login(email, password, headers) {
  const result = await call('/api/auth/login', {method: 'POST', body: {email, password}, headers});
  return {...result, token: result.status === 200 ? result.data?.access_token : null};
}

export function percentile(values, p) {
  if (!values.length) return null;
  const sorted = [...values].sort((a, b) => a - b);
  return Math.round(sorted[Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1)]);
}

export function latency(samples) {
  const ms = samples.map(s => s.ms);
  return {count: ms.length, p50: percentile(ms, 50), p95: percentile(ms, 95), max: ms.length ? Math.round(Math.max(...ms)) : null};
}

export function statuses(samples) {
  return samples.reduce((acc, s) => ({...acc, [s.status]: (acc[s.status] ?? 0) + 1}), {});
}

/** Ejecuta tareas con a lo sumo `limit` en paralelo. */
export async function pool(items, limit, task) {
  const results = new Array(items.length);
  let next = 0;
  const workers = Array.from({length: Math.min(limit, items.length)}, async () => {
    while (next < items.length) {
      const index = next++;
      results[index] = await task(items[index], index);
    }
  });
  await Promise.all(workers);
  return results;
}

/** Vacía solo los contadores de límite de intentos en Redis (opción explícita --reset-limits). */
export function resetRateLimits() {
  const result = spawnSync('docker', ['compose', 'exec', '-T', 'redis', 'sh', '-c',
    "redis-cli --scan --pattern 'corestream:ratelimit:*' | xargs -r redis-cli del"], {cwd: projectRoot, encoding: 'utf8'});
  if (result.status !== 0) throw new Error('No se pudieron reiniciar los contadores de intentos (¿Docker arriba?)');
}

export async function writeReport(prefix, report) {
  const stamp = new Date().toISOString().replace(/[:.]/g, '-').toLowerCase();
  const file = await artifactFile(`${prefix}-${stamp}.json`);
  await writeFile(file, JSON.stringify(report, null, 2));
  return file;
}
