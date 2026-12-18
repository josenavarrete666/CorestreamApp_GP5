// Preparación idempotente de claves/secretos locales TRV-07. No imprime valores.
import {createHash, createPrivateKey, createPublicKey, generateKeyPairSync, randomBytes} from 'node:crypto';
import {existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync} from 'node:fs';
import {dirname, join, resolve} from 'node:path';
import {fileURLToPath} from 'node:url';

const root = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const environment = join(root, '.env');
if (!existsSync(environment)) throw new Error('Prepare .env with scripts/init-env.ps1 first.');
const directory = join(root, 'backend', '.local', 'audit');
// Motor credentials must never be under backend/, which is mounted in the API.
const credentialsDirectory = join(root, '.local', 'audit');
mkdirSync(credentialsDirectory, {recursive: true, mode: 0o700});
const publicDirectory = join(directory, 'public');
mkdirSync(publicDirectory, {recursive: true, mode: 0o700});
const privateFile = join(directory, 'signing-key.pem');
if (!existsSync(privateFile)) {
  const {privateKey} = generateKeyPairSync('ed25519');
  writeFileSync(privateFile, privateKey.export({type: 'pkcs8', format: 'pem'}), {flag: 'wx', mode: 0o600});
}
const key = createPrivateKey(readFileSync(privateFile));
if (key.asymmetricKeyType !== 'ed25519') throw new Error('Audit key must be Ed25519.');
const publicKey = createPublicKey(key);
// Raw Ed25519 public key is the final 32 bytes of the SPKI DER.
const keyId = createHash('sha256').update(publicKey.export({type: 'spki', format: 'der'}).subarray(-32)).digest('hex').slice(0, 32);
const publicFile = join(publicDirectory, `${keyId}.pem`);
if (!existsSync(publicFile)) writeFileSync(publicFile, publicKey.export({type: 'spki', format: 'pem'}), {flag: 'wx', mode: 0o644});
for (const name of ['elastic-password', 'ingest-password', 'reader-password', 'kibana-password', 'console-key',
  'retention-password']) {
  const path = join(credentialsDirectory, name);
  const legacy = join(directory, name);
  if (existsSync(legacy)) {
    if (!existsSync(path)) renameSync(legacy, path);
    else if (readFileSync(path).equals(readFileSync(legacy))) unlinkSync(legacy);
    else throw new Error(`Conflicting ${name} locations; reconcile without replacing credentials.`);
  }
  if (!existsSync(path)) writeFileSync(path, randomBytes(24).toString('hex') + '\n', {flag: 'wx', mode: 0o600});
}
// TRV-08: credencial de solo lectura que usa la API para exportar. Vive en su propia
// carpeta, fuera de backend/, montada en la API en solo lectura: la API no ve las demás.
const exportDirectory = join(root, '.local', 'audit-export');
mkdirSync(exportDirectory, {recursive: true, mode: 0o700});
const exportFile = join(exportDirectory, 'export-password');
if (!existsSync(exportFile)) writeFileSync(exportFile, randomBytes(24).toString('hex') + '\n', {flag: 'wx', mode: 0o600});
let content = readFileSync(environment, 'utf8');
const settings = {
  AUDIT_SPOOL_DIR: '/app/audit', AUDIT_SIGNING_KEY_FILE: '/app/.local/audit/signing-key.pem', AUDIT_REQUIRED: 'true',
  AUDIT_SEARCH_URL: 'http://audit-search:9200', AUDIT_EXPORT_PASSWORD_FILE: '/run/audit-export/export-password',
};
for (const [name, value] of Object.entries(settings)) {
  const matcher = new RegExp(`^${name}=.*$`, 'gm');
  const found = [...content.matchAll(matcher)];
  if (found.length > 1) throw new Error(`Duplicate ${name}; reconcile .env before proceeding.`);
  if (found.length && found[0][0] !== `${name}=` && found[0][0] !== `${name}=false` && found[0][0] !== `${name}=${value}`) {
    throw new Error(`Existing ${name} differs; preserve it and configure the audit deployment explicitly.`);
  }
  content = found.length ? content.replace(matcher, `${name}=${value}`) : `${content.replace(/\s*$/, '')}\n${name}=${value}\n`;
}
writeFileSync(environment, content, {mode: 0o600});
console.log(JSON.stringify({status: 'prepared', keyId, directory: 'backend/.local/audit',
  credentialsDirectory: '.local/audit', secretsPrinted: false}));
