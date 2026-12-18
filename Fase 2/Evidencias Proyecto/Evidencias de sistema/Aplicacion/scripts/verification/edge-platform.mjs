// Aceptación Edge TRV-01.6: panel (7359) e invitación/suspensión en la app (7358).
// Perfil temporal, sin capturas; solo cuentas sintéticas de .verification/trv01.
import assert from 'node:assert/strict';
import {execFileSync, spawn} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {mkdtemp, readFile, rm, writeFile} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const output = path.join(root, '.verification/trv01');
const config = JSON.parse(await readFile(path.join(output, 'rehearsal.json'), 'utf8'));
const PANEL = 'http://localhost:7359/', APP = 'http://localhost:7358/', PORT = 9344;
const edge = path.join(process.env['ProgramFiles(x86)'], 'Microsoft/Edge/Application/msedge.exe');
const profile = await mkdtemp(path.join(os.tmpdir(), 'cs-trv01-edge-'));
const browser = spawn(edge, ['--headless=new', `--remote-debugging-port=${PORT}`, `--user-data-dir=${profile}`,
  '--no-first-run', '--disable-extensions', '--window-size=1280,900', 'about:blank'], {stdio: 'ignore'});
const delay = ms => new Promise(resolve => setTimeout(resolve, ms));
const checks = [], exceptions = [];
const check = name => { checks.push(name); console.log(`ok - ${name}`); };

async function target() {
  for (let i = 0; i < 100; i++) {
    try {
      const page = (await fetch(`http://127.0.0.1:${PORT}/json/list`).then(r => r.json())).find(t => t.type === 'page');
      if (page) return page;
    } catch { /* arrancando */ }
    await delay(200);
  }
  throw Error('Edge no disponible');
}
const socket = new WebSocket((await target()).webSocketDebuggerUrl);
await new Promise((resolve, reject) => { socket.addEventListener('open', resolve, {once: true}); socket.addEventListener('error', reject, {once: true}); });
let sequence = 0; const pending = new Map();
socket.addEventListener('message', event => {
  const m = JSON.parse(event.data);
  if (m.id && pending.has(m.id)) { const p = pending.get(m.id); pending.delete(m.id); m.error ? p.reject(Error(m.error.message)) : p.resolve(m.result); }
  if (m.method === 'Runtime.exceptionThrown') exceptions.push(m.params.exceptionDetails.text);
});
const command = (method, params = {}) => new Promise((resolve, reject) => {
  const id = ++sequence; pending.set(id, {resolve, reject}); socket.send(JSON.stringify({id, method, params}));
});
const evaluate = async expression => {
  const r = await command('Runtime.evaluate', {expression, awaitPromise: true, returnByValue: true});
  assert(!r.exceptionDetails, 'Evaluación fallida');
  return r.result.value;
};
const state = () => evaluate(`(()=>({text:document.body.innerText,controls:[...document.querySelectorAll('flt-semantics,input,textarea')]
  .map(e=>({role:e.getAttribute('role'),label:e.getAttribute('aria-label'),text:e.innerText,tag:e.tagName,disabled:e.disabled,readOnly:e.readOnly,rect:e.getBoundingClientRect().toJSON()}))
  .filter(e=>e.rect.width>0&&e.rect.height>0)}))()`);
const has = (s, text) => s.text.includes(text) || s.controls.some(c => c.label?.includes(text));
async function wait(text, tries = 200) {
  for (let i = 0; i < tries; i++) {
    await evaluate(`document.querySelector('flt-semantics-placeholder')?.click()`);
    if (has(await state(), text)) return;
    await delay(150);
  }
  throw Error(`UI esperada: ${text}\n${(await state()).text.slice(0, 400)}`);
}
async function click(rect) {
  for (const type of ['mousePressed', 'mouseReleased']) {
    await command('Input.dispatchMouseEvent', {type, x: rect.x + rect.width / 2, y: rect.y + rect.height / 2, button: 'left', clickCount: 1});
  }
  await delay(350);
}
async function tap(text) {
  await wait(text);
  const items = (await state()).controls.filter(c => c.role === 'button' && !c.disabled && ((c.text ?? '').includes(text) || (c.label ?? '').includes(text)));
  items.sort((a, b) => a.rect.width * a.rect.height - b.rect.width * b.rect.height);
  assert(items.length, `Botón ausente: ${text}`);
  await click(items[0].rect);
}
async function fill(label, value) {
  await wait(label);
  const input = (await state()).controls.find(c => ['INPUT', 'TEXTAREA'].includes(c.tag) && c.label?.startsWith(label) && !c.readOnly && !c.disabled);
  assert(input, `Campo ausente: ${label}`);
  // Flutter mueve el foco de forma asíncrona: escribir solo cuando el campo es el activo.
  const label_ = JSON.stringify(label);
  for (let attempt = 0; ; attempt++) {
    await click(input.rect);
    if (await evaluate(`document.activeElement.getAttribute('aria-label')?.startsWith(${label_})`)) break;
    assert(attempt < 8, `Sin foco: ${label}`);
    await delay(200);
  }
  await evaluate('document.activeElement.select()');
  await command('Input.insertText', {text: value});
  await delay(150);
}
const open = async url => { await command('Page.navigate', {url}); await delay(1500); };

try {
  await command('Page.enable'); await command('Runtime.enable');
  await open(PANEL);
  await wait('Panel de plataforma');
  check('panel sin sesión muestra su propio login');
  await fill('Correo', config.operator_email);
  await fill('Contraseña', 'Credencial-Equivocada-123');
  await tap('Ingresar');
  await wait('Credenciales de plataforma incorrectas');
  check('credencial errónea visible y sin acceso');
  await fill('Contraseña', config.operator_password);
  await tap('Ingresar');
  await wait('Operador de ensayo');
  await wait('Empresa inicial de ensayo');
  check('login y listado con datos reales del servidor');
  await command('Page.reload'); await delay(1500);
  await wait('Empresa inicial de ensayo');
  check('recarga restaura la sesión de plataforma por cookie propia');

  const code = `edge-${randomUUID().slice(0, 8)}`, email = `admin-${code}@example.com`, password = `Edge-${randomUUID()}!`;
  await tap('Nueva empresa');
  await fill('Nombre', `Empresa ${code}`);
  await fill('Código', code);
  await fill('Correo del primer ADMIN', email);
  await tap('Crear');
  await wait('Este enlace se muestra una sola vez');
  const link = (await state()).text.match(/http:\/\/localhost:7358\/#\/invite\/[\w-]+/)?.[0]
    ?? (await state()).controls.map(c => c.label ?? '').join(' ').match(/http:\/\/localhost:7358\/#\/invite\/[\w-]+/)?.[0];
  assert(link, 'Enlace no visible');
  check('alta muestra el enlace de invitación una vez');
  await tap('Cerrar');
  await wait(`Empresa ${code}`);
  assert(!has(await state(), link), 'El enlace siguió visible');
  check('la lista no conserva el enlace');
  await tap(`Empresa ${code}`);
  await wait('Alta pendiente');
  await wait('Reemitir invitación inicial');
  check('detalle ofrece reemitir mientras el alta está pendiente');

  // Invitación y app empresarial en otra pestaña lógica del mismo perfil.
  await open(link);
  await wait('Aceptar invitación');
  await fill('Contraseña', password);
  await fill('Nombre completo', 'Admin Edge');
  await delay(400);
  const names = await evaluate(`[...document.querySelectorAll('input')].filter(e=>e.getAttribute('aria-label')?.startsWith('Nombre')).map(e=>e.value)`);
  assert.deepEqual(names, ['Admin Edge'], 'El navegador alteró el nombre');
  await tap('Crear cuenta');
  await wait('Cuenta creada');
  check('invitación crea el primer ADMIN desde la web');
  await tap('Ir a iniciar sesión');
  await wait('Ingresar');
  await fill('Correo electrónico', email);
  await fill('Contraseña', password);
  const typed = await evaluate(`[...document.querySelectorAll('input')].map(e=>({label:e.getAttribute('aria-label'),length:e.value.length,email:e.type==='email'||e.getAttribute('aria-label')?.startsWith('Correo')?e.value:null}))`);
  assert(typed.some(field => field.email === email), `Correo no escrito: ${JSON.stringify(typed)}`);
  await tap('Ingresar');
  await wait('Inicio');
  check('el primer ADMIN entra a su empresa');
  assert(!has(await state(), 'Incidencias'), 'Plan Básico mostró Incidencias');
  check('plan Básico oculta Incidencias');
  const persisted = execFileSync('wsl', ['-d', 'Ubuntu-24.04', '-u', 'root', '--cd', root, '--exec', '/bin/bash',
    'scripts/verification/trv01-rehearsal.sh', 'psql', `SELECT full_name FROM users WHERE email='${email}'`], {encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore']}).trim();
  assert.equal(persisted, 'Admin Edge', 'Nombre persistido distinto');
  check('el nombre persistido es el escrito en el formulario');
  const cookies = await evaluate('document.cookie');
  assert(cookies.includes('csrf_token=') && cookies.includes('platform_csrf_token='));
  check('cookies CSRF de empresa y plataforma conviven separadas');

  await open(PANEL);
  await wait(`Empresa ${code}`);
  check('sesión empresarial no cierra ni sustituye la de plataforma');
  await tap(`Empresa ${code}`);
  await wait('Alta completada');
  assert(!has(await state(), 'Reemitir invitación inicial'));
  check('alta completada sin reemisión');
  await wait('Plan: Básico');
  await tap('Cambiar a Profesional');
  await tap('Confirmar');
  await wait('Plan: Profesional');
  check('cambio de plan confirmado y reflejado desde el servidor');
  await open(APP);
  await wait('Incidencias');
  check('plan Profesional muestra Incidencias');
  await open(PANEL);
  await wait(`Empresa ${code}`);
  await tap(`Empresa ${code}`);
  await tap('Suspender empresa');
  await tap('Confirmar');
  await wait('Estado: Suspendida');
  check('suspensión persistida y reflejada desde el servidor');

  await open(APP);
  await wait('La empresa está suspendida');
  check('app empresarial informa la suspensión sin bucle');

  await open(PANEL);
  await wait(`Empresa ${code}`);
  await tap(`Empresa ${code}`);
  await tap('Reactivar empresa');
  await tap('Confirmar');
  await wait('Estado: Activa');
  check('reactivación persistida');
  await command('Page.navigate', {url: PANEL}); await delay(1500);
  await tap('Salir');
  await wait('Panel de plataforma');
  await command('Page.reload'); await delay(1500);
  await wait('Ingresar');
  check('logout de plataforma no restaura sesión');
  assert.deepEqual(exceptions, []);
  check('sin excepciones JavaScript');
  await writeFile(path.join(output, 'edge-panel-report.json'), JSON.stringify({
    finished_at: new Date().toISOString(), browser: 'Edge headless, perfil temporal, sin extensiones', captures: 0, checks}, null, 2));
  console.log(JSON.stringify({passed: checks.length}));
} finally {
  socket.close(); browser.kill(); await delay(800);
  await rm(profile, {recursive: true, force: true, maxRetries: 5}).catch(() => {});
}
process.exit(0);
