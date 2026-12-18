// Apoyo a la aceptación Android TRV-01: acciones del servidor y lectura del dispositivo por adb.
// Solo usa los fixtures sintéticos de .verification/trv01. No imprime contraseñas ni tokens.
//   node scripts/verification/trv01-android.mjs <acción> [argumentos]
//   login <a|b>, logout, screen, tap <texto>, assign <a|b> [título], notifications,
//   devices, suspend-b, reactivate-b, plan <a|b> <BASIC|PROFESSIONAL>, foreground, background
// Evitar `screen` con la barra de notificaciones abierta: mostraría avisos de otras apps.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {randomUUID} from 'node:crypto';
import {readFileSync, writeFileSync} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const output = path.join(root, '.verification/trv01');
const fixtures = JSON.parse(readFileSync(path.join(output, 'acceptance-fixtures.json'), 'utf8'));
const config = JSON.parse(readFileSync(path.join(output, 'rehearsal.json'), 'utf8'));
const API = 'http://localhost:8091';
const PACKAGE = 'com.alloxentric.corestream';
const adbPath = path.join(process.env.LOCALAPPDATA, 'Android/Sdk/platform-tools/adb.exe');
const adb = (...args) => execFileSync(adbPath, args, {encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore'], timeout: 30000});
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms));
const company = label => (label === 'a' ? fixtures.company_a : fixtures.company_b);

function psql(sql) {
  return execFileSync('wsl', ['-d', 'Ubuntu-24.04', '-u', 'root', '--cd', root, '--exec', '/bin/bash',
    'scripts/verification/trv01-rehearsal.sh', 'psql', sql], {encoding: 'utf8', stdio: ['ignore', 'pipe', 'ignore']}).trim();
}
async function call(method, url, {token, body} = {}) {
  const response = await fetch(API + url, {method, headers: {
    ...(body ? {'Content-Type': 'application/json'} : {}), ...(token ? {Authorization: `Bearer ${token}`} : {}),
  }, body: body ? JSON.stringify(body) : undefined});
  const text = await response.text();
  let json; try { json = JSON.parse(text); } catch { json = undefined; }
  return {status: response.status, json, text};
}
async function access(base, email, password) {
  const r = await call('POST', `${base}/login`, {body: {email, password}});
  assert.equal(r.status, 200, r.text);
  return r.json.access_token;
}
function nodes() {
  // uiautomator puede morir si el sistema reinicia su servicio: un reintento basta.
  for (let attempt = 0; ; attempt++) {
    try { adb('shell', 'uiautomator', 'dump', '/sdcard/cs-trv01-ui.xml'); break; } catch (error) { if (attempt >= 3) throw error; }
  }
  const xml = adb('exec-out', 'cat', '/sdcard/cs-trv01-ui.xml');
  adb('shell', 'rm', '-f', '/sdcard/cs-trv01-ui.xml');
  return [...xml.matchAll(/<node [^>]*>/g)].map(([node]) => {
    const attribute = name => node.match(new RegExp(`${name}="([^"]*)"`))?.[1] ?? '';
    const box = attribute('bounds').match(/\[(\d+),(\d+)\]\[(\d+),(\d+)\]/)?.slice(1).map(Number) ?? [0, 0, 0, 0];
    return {text: attribute('text'), desc: attribute('content-desc'), cls: attribute('class').split('.').pop(), pkg: attribute('package'),
      clickable: attribute('clickable') === 'true', x: (box[0] + box[2]) / 2, y: (box[1] + box[3]) / 2, area: (box[2] - box[0]) * (box[3] - box[1])};
  });
}
const label = node => `${node.text} ${node.desc}`.replace(/&#10;/g, ' ').trim();
async function find(text, tries = 40) {
  for (let i = 0; i < tries; i++) {
    const found = nodes().filter(node => label(node).includes(text)).sort((a, b) => a.area - b.area);
    if (found.length) return found[0];
    await sleep(500);
  }
  throw Error(`En pantalla no aparece: ${text}\n${screen()}`);
}
const screen = () => [...new Set(nodes().map(label).filter(Boolean))].join(' | ');
const tapNode = node => adb('shell', 'input', 'tap', String(Math.round(node.x)), String(Math.round(node.y)));
const typeText = value => adb('shell', 'input', 'text', `'${value.replace(/ /g, '%s')}'`);
function fields() {
  return nodes().filter(node => node.cls === 'EditText').sort((a, b) => a.y - b.y);
}
function postedNotifications() {
  const dump = adb('shell', 'dumpsys', 'notification', '--noredact');
  return dump.split(/\n(?=\s+NotificationRecord\()/).filter(block => block.split('\n')[0].includes(`pkg=${PACKAGE}`))
    .map(block => ({title: block.match(/android\.title=String \((.*?)\)/)?.[1] ?? null, text: block.match(/android\.text=String \((.*?)\)/)?.[1] ?? null}));
}

const [action, ...args] = process.argv.slice(2);
switch (action) {
  case 'force-stop': adb('shell', 'am', 'force-stop', PACKAGE); break;
  case 'try-assign': {
    const owner = company(args[0]);
    const r = await call('POST', '/api/auth/login', {body: {email: owner.admin.email, password: owner.admin.password}});
    console.log(JSON.stringify({login_status: r.status, code: r.json?.code ?? null}));
    break;
  }
  case 'foreground': adb('shell', 'monkey', '-p', PACKAGE, '-c', 'android.intent.category.LAUNCHER', '1'); break;
  case 'background': adb('shell', 'input', 'keyevent', 'KEYCODE_HOME'); break;
  case 'screen': console.log(screen()); break;
  case 'tap': tapNode(await find(args.join(' '))); await sleep(800); console.log(screen()); break;
  case 'login': {
    const account = company(args[0]).developer;
    await find('Ingresar');
    const [email, password] = fields();
    assert.ok(email && password, 'Campos de login ausentes');
    tapNode(email); await sleep(500); typeText(account.email); await sleep(500);
    adb('shell', 'input', 'keyevent', 'KEYCODE_ESCAPE'); await sleep(300);
    tapNode(fields()[1]); await sleep(500); typeText(account.password); await sleep(500);
    adb('shell', 'input', 'keyevent', 'KEYCODE_BACK'); await sleep(800);
    tapNode(await find('Ingresar')); await sleep(3000);
    console.log(screen());
    break;
  }
  case 'assign': {
    const owner = company(args[0]);
    const token = await access('/api/auth', owner.admin.email, owner.admin.password);
    const title = args[1] ?? `Aceptacion ${args[0].toUpperCase()} ${randomUUID().slice(0, 6)}`;
    const r = await call('POST', '/api/tickets/', {token, body: {title, epic_id: owner.epic, assignee_id: owner.developer.id}});
    assert.equal(r.status, 201, r.text);
    console.log(JSON.stringify({ticket: r.json.id, title}));
    break;
  }
  case 'notifications': console.log(JSON.stringify(postedNotifications(), null, 1)); break;
  case 'devices':
    console.log(psql("SELECT c.code || ' user=' || left(d.user_id::text,8) || ' activo=' || d.is_active || ' tok=' || left(md5(d.token),8) FROM user_devices d JOIN clients c ON c.id=d.client_id ORDER BY d.updated_at"));
    break;
  case 'plan': {
    const token = await access('/api/platform/auth', config.operator_email, config.operator_password);
    // La empresa A es la inicial del ensayo y su id vive en rehearsal.json.
    const id = args[0] === 'a' ? config.initial_client_id : fixtures.company_b.id;
    const r = await call('POST', `/api/platform/clients/${id}/plan`, {token, body: {plan: args[1]}});
    assert.equal(r.status, 200, r.text);
    console.log(r.json.plan);
    break;
  }
  case 'suspend-b': case 'reactivate-b': {
    const token = await access('/api/platform/auth', config.operator_email, config.operator_password);
    const r = await call('POST', `/api/platform/clients/${fixtures.company_b.id}/${action === 'suspend-b' ? 'suspend' : 'reactivate'}`, {token});
    assert.equal(r.status, 200, r.text);
    console.log(r.json.status);
    break;
  }
  default: throw Error('Acción desconocida');
}
writeFileSync(path.join(output, 'android-last-action.txt'), `${new Date().toISOString()} ${action}\n`, {flag: 'a'});
