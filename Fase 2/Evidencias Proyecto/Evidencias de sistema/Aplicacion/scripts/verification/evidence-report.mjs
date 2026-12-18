// Arma la evidencia de una ronda de pruebas (docs/plan-pruebas.md): matriz de casos con su resultado real,
// suites automatizadas (JUnit y Flutter), rendimiento, observaciones y un reporte HTML para capturas.
// Solo lee resultados ya generados; la única consulta extra es de lectura al motor de auditoría.
// Uso: node scripts/verification/evidence-report.mjs --out "<carpeta de evidencias>"
import {copyFileSync, existsSync, mkdirSync, readdirSync, readFileSync, statSync, writeFileSync} from 'node:fs';
import {basename, join} from 'node:path';

import {arg} from './qa-common.mjs';
import {projectRoot} from './paths.mjs';

const OUT = arg('out', null);
if (!OUT) { console.error('Indicar --out <carpeta>'); process.exit(2); }
const V = join(projectRoot, '.verification');
const reportsDir = join(OUT, 'reportes');
mkdirSync(reportsDir, {recursive: true});
const copied = [];

function latest(prefix, filter = () => true, count = 1) {
  const files = readdirSync(V).filter(f => f.startsWith(prefix) && f.endsWith('.json'))
    .map(f => ({f, t: statSync(join(V, f)).mtimeMs})).sort((a, b) => b.t - a.t)
    .map(x => x.f).filter(f => filter(JSON.parse(readFileSync(join(V, f), 'utf8'))));
  return files.slice(0, count).map(f => { copyFileSync(join(V, f), join(reportsDir, f)); copied.push(f); return {file: f, data: JSON.parse(readFileSync(join(V, f), 'utf8'))}; });
}

// ---------------------------------------------------------------- resultados en vivo
const smoke = latest('smoke-')[0];
const api = latest('api-checks-')[0];
const destructive = latest('destructive-')[0];
const load = {};
for (const s of ['repeat', 'sessions', 'logout', 'burst', 'read', 'ws']) load[s] = latest(`load-${s}-`)[0];
// Solo las corridas completas de 10 intentos (las de preparación de capturas usan menos).
load.repeatWrong = latest('load-repeat-', d => d.statuses?.['401'] > 0 && d.samples?.length >= 10)[0];
load.repeatRight = latest('load-repeat-', d => d.statuses?.['200'] > 0 && d.samples?.length >= 10)[0];
const capacityRuns = latest('load-capacity-', () => true, 2);
const capacity50 = capacityRuns.find(r => r.data.expectation?.startsWith('50'));
const capacity20 = capacityRuns.find(r => r.data.expectation?.startsWith('20'));

// ---------------------------------------------------------------- suites automatizadas
const junitFiles = {
  unitarias: join(projectRoot, 'backend/.local/qa/junit-unitarias.xml'),
  integracion: join(projectRoot, 'backend/.local/qa/junit-integracion.xml'),
  multiempresa: join(V, 'trv01/junit-multiempresa.xml'),
  migraciones: join(V, 'trv01/junit-migraciones.xml'),
};
const testIndex = new Map();
// El atributo debe empezar en un borde: `name="` también aparece dentro de `classname="`.
const attr = (tag, name) => (tag.match(new RegExp(`(?:^|\\s)${name}="([^"]*)"`)) ?? [])[1];
function parseJunit(label, path) {
  if (!existsSync(path)) return null;
  copyFileSync(path, join(reportsDir, `junit-${label}.xml`)); copied.push(`junit-${label}.xml`);
  const xml = readFileSync(path, 'utf8');
  const suite = xml.match(/<testsuite [^>]*>/)[0];
  for (const m of xml.matchAll(/<testcase ([^>]*?)(\/>|>([\s\S]*?)<\/testcase>)/g)) {
    const name = attr(m[1], 'name');
    const body = m[3] ?? '';
    const status = /<(failure|error)/.test(body) ? 'Fallida' : /<skipped[^>]*message="xfail/.test(body) ? 'xfail' : /<skipped/.test(body) ? 'Omitida' : 'Aprobada';
    testIndex.set(`${label}::${name}`, status);
  }
  const tests = +attr(suite, 'tests'), failures = +attr(suite, 'failures'), errors = +attr(suite, 'errors'), skipped = +attr(suite, 'skipped');
  return {tests, passed: tests - failures - errors - skipped, failed: failures + errors, skipped, seconds: Math.round(+attr(suite, 'time'))};
}
const suites = Object.fromEntries(Object.entries(junitFiles).map(([k, p]) => [k, parseJunit(k, p)]));

const flutterPath = join(V, 'flutter-tests.json');
let flutter = null;
if (existsSync(flutterPath)) {
  copyFileSync(flutterPath, join(reportsDir, 'flutter-tests.json')); copied.push('flutter-tests.json');
  const names = new Map();
  let passed = 0, failed = 0, skipped = 0, end = 0;
  for (const line of readFileSync(flutterPath, 'utf8').split('\n')) {
    if (!line.trim()) continue;
    const e = JSON.parse(line);
    if (e.type === 'testStart') names.set(e.test.id, e.test.name);
    if (e.type === 'testDone' && !e.hidden) {
      const status = e.skipped ? 'Omitida' : e.result === 'success' ? 'Aprobada' : 'Fallida';
      if (status === 'Aprobada') passed++; else if (status === 'Fallida') failed++; else skipped++;
      testIndex.set(`flutter::${names.get(e.testID)}`, status);
    }
    if (e.type === 'done') end = e.time;
  }
  flutter = {tests: passed + failed + skipped, passed, failed, skipped, seconds: Math.round(end / 1000)};
}

const salidas = join(OUT, 'salidas');
const exitOf = file => {
  const path = join(salidas, file);
  if (!existsSync(path)) return null;
  const m = readFileSync(path, 'utf8').match(/c[oó]digo de salida: (\d+)/);
  return m ? +m[1] : null;
};

function findTests(names) {
  return names.map(name => {
    const hit = [...testIndex.entries()].filter(([k]) => k.split('::')[1] === name || k.split('::')[1]?.startsWith(`${name}[`));
    const statuses = hit.map(([, s]) => s);
    return {name, found: hit.length > 0, ok: hit.length > 0 && statuses.every(s => s === 'Aprobada')};
  });
}

// ---------------------------------------------------------------- matriz de casos
const byId = (report, id) => report?.data?.checks?.find(c => c.id === id) ?? report?.data?.results?.find(c => c.id === id);
const live = (report, ids, evidence) => () => {
  const items = ids.map(id => byId(report, id));
  if (items.some(i => !i)) return {estado: 'No ejecutada', obtenido: 'sin resultado en el reporte', evidencia: evidence};
  return {estado: items.every(i => i.ok) ? 'Aprobada' : 'Fallida', obtenido: items.map(i => `${i.id}: ${i.observed ?? i.detail}`).join(' | '), evidencia: evidence};
};
const loadCase = (run, describe, evidence) => () => run
  ? {estado: run.data.ok ? 'Aprobada' : 'Fallida', obtenido: describe(run.data), evidencia: `${evidence}; reportes/${run.file}`}
  : {estado: 'No ejecutada', obtenido: 'sin reporte', evidencia: evidence};
const junitCase = (names, evidence) => () => {
  const found = findTests(names);
  const missing = found.filter(f => !f.found).map(f => f.name);
  const estado = missing.length ? 'No ejecutada' : found.every(f => f.ok) ? 'Aprobada' : 'Fallida';
  return {estado, obtenido: `Pruebas automatizadas ${estado === 'Aprobada' ? 'aprobadas' : 'con problemas'}: ${names.join(', ')}${missing.length ? `. No encontradas: ${missing.join(', ')}` : ''}`, evidencia: evidence};
};
const lat = d => `p50 ${d.latency?.p50} ms, p95 ${d.latency?.p95} ms, máx. ${d.latency?.max} ms`;
const st = d => Object.entries(d.statuses ?? {}).map(([k, v]) => `${v}×HTTP ${k === '0' ? 'sin respuesta' : k}`).join(', ');
const suiteCase = (key, label, file) => () => {
  const s = key === 'flutter' ? flutter : suites[key];
  if (!s) return {estado: 'No ejecutada', obtenido: 'sin resultados', evidencia: file};
  return {estado: s.failed === 0 ? 'Aprobada' : 'Fallida', obtenido: `${s.passed} aprobadas, ${s.failed} fallidas, ${s.skipped} omitidas (${s.seconds} s)`, evidencia: `salidas/${file}; reportes/${key === 'flutter' ? 'flutter-tests.json' : `junit-${key}.xml`}; capturas/09-reporte-suites.jpg`};
};

const C = (id, tipo, caso, requisito, origen, ambiente, pasos, esperado, resolve) => ({id, tipo, caso, requisito, origen, ambiente, pasos, esperado, resolve});
const SPEC = 'Especificación API móvil', REQ = 'Requerimientos Equipo 1', STD = 'Estándares transversales', USR = 'Alcance indicado por el usuario';
const cases = [
  C('H-01', 'Humo', 'Salud de la API', 'Disponibilidad', STD, 'A', 'GET /api/health', '200 con database, redis y audit en ok', live(smoke, ['H-01'], 'salidas/01-humo.txt; capturas/05-reporte-humo.jpg')),
  C('H-02', 'Humo', 'App web y panel de plataforma', 'Disponibilidad', STD, 'A', 'GET 7358 y 7359', '200 en ambos', live(smoke, ['H-02a', 'H-02b'], 'salidas/01-humo.txt')),
  C('H-03', 'Humo', 'Ingreso y perfil', 'APP-03 / TRV-01', REQ, 'B', 'Login de usuario de prueba y GET /api/auth/me', '200; perfil con rol, empresa y plan', live(smoke, ['H-03'], 'salidas/01-humo.txt')),
  C('H-04', 'Humo', 'Consultas con sesión', 'Especificación §5', SPEC, 'B', 'GET proyectos y no leídas', '200', live(smoke, ['H-04'], 'salidas/01-humo.txt')),
  C('H-05', 'Humo', 'Tiempo real', 'Especificación §7.1', SPEC, 'B', 'Ticket WS y conexión', 'Mensaje connected', live(smoke, ['H-05'], 'salidas/01-humo.txt')),
  C('H-06', 'Humo', 'Ruta protegida sin token', 'Especificación §8', SPEC, 'A', 'GET de negocio sin Authorization', '401', live(smoke, ['H-06'], 'salidas/01-humo.txt')),
  C('H-07', 'Humo', 'Buzón de correo de pruebas', 'Invitaciones', USR, 'A', 'GET Mailpit 8025', '200', live(smoke, ['H-07'], 'salidas/01-humo.txt; capturas/02-mailpit-bandeja.jpg; capturas/03-mailpit-invitacion.jpg; OBS-06')),
  C('H-08', 'Humo', 'Kibana y auditoría de punta a punta', 'TRV-07', STD, 'A', 'Login de Kibana y check-audit.mjs', '200 y verificador con código 0', live(smoke, ['H-08a', 'H-08b'], 'salidas/01-humo.txt')),
  C('T-01', 'Automatizada', 'Unitarias del backend', 'Calidad del backend', STD, 'Contenedor', 'pytest tests/ (sin integración)', '0 fallidas', suiteCase('unitarias', 'Unitarias', '13-unitarias-backend.txt')),
  C('T-02', 'Automatizada', 'Integración del backend', 'Calidad del backend', STD, 'Contenedor (base de prueba)', 'pytest tests/integration', '0 fallidas (8 xfail heredados)', suiteCase('integracion', 'Integración', '16-integracion-backend.txt')),
  C('T-03', 'Automatizada', 'Multiempresa', 'TRV-01/02/07/08, NEW-08', STD, 'C', 'pytest tests/tenancy en entorno efímero', '0 fallidas', suiteCase('multiempresa', 'Multiempresa', '17-multiempresa.txt')),
  C('T-04', 'Automatizada', 'Migraciones', 'TRV-01', STD, 'C', 'pytest tests/migrations en proceso aparte', '0 fallidas', suiteCase('migraciones', 'Migraciones', '18-migraciones.txt')),
  C('T-05', 'Automatizada', 'App Flutter', 'App móvil', SPEC, 'Equipo local', 'flutter test', '0 fallidas', suiteCase('flutter', 'Flutter', '20-flutter-test.txt')),
  C('T-06', 'Automatizada', 'Análisis estático', 'Calidad', STD, 'Contenedor y equipo', 'ruff, mypy, flutter analyze', 'Sin observaciones', () => {
    const codes = [exitOf('14-ruff.txt'), exitOf('15-mypy.txt'), exitOf('19-flutter-analyze.txt')];
    return {estado: codes.includes(null) ? 'No ejecutada' : codes.every(c => c === 0) ? 'Aprobada' : 'Fallida', obtenido: `códigos de salida ruff ${codes[0]}, mypy ${codes[1]}, flutter analyze ${codes[2]}`, evidencia: 'salidas/14-ruff.txt; salidas/15-mypy.txt; salidas/19-flutter-analyze.txt'};
  }),
  C('F-01', 'Funcional', 'Logout revoca la sesión', 'APP-03', REQ, 'B', 'Login, logout y reutilizar token y cookie', '401 y 401', live(api, ['F-01'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('F-02', 'Funcional', 'Logout desactiva el dispositivo push', 'APP-03 / APP-06', REQ, 'Contenedor', 'Logout con token FCM', 'Dispositivo inactivo; no recibe push', junitCase(['test_logout_revoca_la_sesion_y_desactiva_el_dispositivo', 'test_tras_el_logout_el_dispositivo_ya_no_recibe_push'], 'salidas/16-integracion-backend.txt; salidas/13-unitarias-backend.txt')),
  C('F-03', 'Funcional', 'Registro de dispositivo idempotente', 'APP-06 §4.1', SPEC, 'B', 'POST /api/devices/ dos veces', '201 y 200, mismo id', live(api, ['F-03'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('F-04', 'Funcional', 'Borrar dispositivo ajeno', 'APP-06 §4.3', SPEC, 'B', 'DELETE de otro usuario', '403 o 404 sin efecto', live(api, ['F-04'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('F-05', 'Funcional', 'Preferencias push inválidas', 'APP-06 §4.5', SPEC, 'B', 'PUT preferencias con tipo inexistente', '422; válidas 200', live(api, ['F-05'], 'salidas/02a-api-en-vivo-primera-ejecucion.txt; salidas/02b-api-en-vivo.txt; OBS-01')),
  C('F-06', 'Funcional', 'Ticket de tiempo real reutilizado', 'Especificación §7.1', SPEC, 'B', 'Usar el mismo ticket dos veces', 'Primero conecta, segundo rechazado', live(api, ['F-06'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('F-07', 'Funcional', 'Asignación de ticket', 'Especificación §6.1', SPEC, 'Contenedor', 'Asignar y reasignar', 'Asignación correcta; 403 DEVELOPER; 409 DONE', () => {
    const r = junitCase(['test_asignar_y_desasignar'], 'salidas/16-integracion-backend.txt; OBS-04')();
    return {...r, estado: r.estado === 'Aprobada' ? 'Con observación' : r.estado, obtenido: `${r.obtenido}. Casos 403 y 409 sin prueba propia (OBS-04)`};
  }),
  C('F-08', 'Funcional', 'Funciones según plan', 'TRV-02', STD, 'B y C', 'Profesional pide incidencias; Básico recibe 402', '200 y 402', () => {
    const a = live(api, ['F-08'], '')(), j = junitCase(['test_basic_plan_receives_402', 'test_professional_allows_and_basic_denies'], '')();
    return {estado: a.estado === 'Aprobada' && j.estado === 'Aprobada' ? 'Aprobada' : 'Fallida', obtenido: `${a.obtenido} | ${j.obtenido}`, evidencia: 'salidas/02b-api-en-vivo.txt; salidas/17-multiempresa.txt'};
  }),
  C('F-09', 'Funcional', 'Evento de auditoría completo y firmado', 'TRV-07', STD, 'A', 'Sonda y búsqueda por request_id', 'Quién, qué, cuándo, IP, resultado; firma válida', live(smoke, ['H-08b'], 'salidas/01-humo.txt; capturas/10-reporte-auditoria.jpg')),
  C('F-10', 'Funcional', 'Exportación de auditoría', 'TRV-08', STD, 'C', 'Exportar como ADMIN Profesional y otros roles', 'NDJSON firmado; 402; 403', junitCase(['test_export_is_filtered_by_token_company_and_keeps_signatures', 'test_only_admin_exports'], 'salidas/13-unitarias-backend.txt; salidas/17-multiempresa.txt')),
  C('F-11', 'Funcional', '2FA exigido por la empresa', 'NEW-08', REQ, 'C', 'Política, enrolamiento y códigos', 'Sin código no hay sesión; reutilizar se rechaza', junitCase(['test_new08_security_policy_and_federated_login', 'test_new08_totp_rfc_vector'], 'salidas/17-multiempresa.txt')),
  C('F-12', 'Funcional', 'Google sin vínculo', 'NEW-08', REQ, 'C', 'Ingresar con cuenta no vinculada y luego vinculada', '401; con vínculo conserva rol y empresa', junitCase(['test_new08_security_policy_and_federated_login'], 'salidas/17-multiempresa.txt')),
  C('F-13', 'Funcional', 'Invitaciones', 'Alta de cuentas', USR, 'Contenedor', 'ADMIN invita; otros roles; aceptar dos veces; clave débil', '201; 403; 410; 422', junitCase(['test_admin_puede_invitar_con_cualquier_rol', 'test_leader_y_developer_no_pueden_invitar', 'test_aceptar_crea_la_cuenta_una_sola_vez', 'test_aceptar_rechaza_contrasena_debil'], 'salidas/16-integracion-backend.txt; capturas/02-mailpit-bandeja.jpg; capturas/03-mailpit-invitacion.jpg')),
  C('F-14', 'Funcional', 'Proyectos y épicas por rol', 'Proyectos', USR, 'Contenedor', 'Crear por rol y borrar', '201; 403; 403', junitCase(['test_admin_y_lider_crean_aplicacion_y_developer_no', 'test_solo_admin_borra_aplicacion_y_epica'], 'salidas/16-integracion-backend.txt')),
  C('S-01', 'Seguridad', 'Token alterado', 'Especificación §8', SPEC, 'B', 'Modificar la firma del token', '401', live(api, ['S-01'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-02', 'Seguridad', 'Token vencido', 'Especificación §8', SPEC, 'Equipo local', 'Respuesta 401 en la app', 'Renueva una vez con la cookie', junitCase(['401 concurrentes comparten refresh y reintentan una vez'], 'salidas/20-flutter-test.txt')),
  C('S-03', 'Seguridad', 'Rol insuficiente', 'Roles', SPEC, 'B', 'DEVELOPER crea proyecto e invita', '403 sin cerrar sesión', live(api, ['S-03'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-04', 'Seguridad', 'Recurso de otra empresa', 'TRV-01', STD, 'B', 'Leer y borrar UUID ajeno', '404', live(api, ['S-04'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-05', 'Seguridad', 'Renovar sin CSRF', 'APP-03', REQ, 'B', 'Refresh sin cabecera CSRF', '403; con cabecera 200', live(api, ['S-05'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-06', 'Seguridad', 'client_id inyectado en el cuerpo', 'TRV-01', STD, 'B', 'PUT /me con client_id', '422', live(api, ['S-06'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-07', 'Seguridad', 'HTML en datos del correo', 'Invitaciones', USR, 'Contenedor', 'Empresa con < > y enlace con &', 'Texto escapado en el correo', junitCase(['test_invitacion_nombra_la_empresa_el_rol_y_escapa_html'], 'salidas/13-unitarias-backend.txt')),
  C('S-08', 'Seguridad', 'Campo sobre el límite', 'Especificación §8', SPEC, 'B', 'Nombre de 300 caracteres', '422, nunca 500', live(api, ['S-08'], 'salidas/02b-api-en-vivo.txt; capturas/06-reporte-api.jpg')),
  C('S-09', 'Seguridad', 'Lector de auditoría no escribe ni borra', 'TRV-07', STD, 'A', 'Sobrescribir y borrar con audit_reader; anónimo', '403; 401', live(smoke, ['H-08b'], 'salidas/01-humo.txt')),
  C('D-01', 'Destructiva', 'Eliminar proyecto con contenido', 'Proyectos', USR, 'Contenedor y C', 'Borrar app con épica y ticket', '204; nada accesible; auditoría con conteo', junitCase(['test_borrar_aplicacion_arrastra_epicas_y_tickets_y_audita_el_alcance', 'test_basic_creates_and_deletes_projects_and_other_company_cannot_touch_them'], 'salidas/16-integracion-backend.txt; salidas/17-multiempresa.txt')),
  C('D-02', 'Destructiva', 'Suspender empresa con usuarios conectados', 'TRV-01', STD, 'C', 'Suspender y reactivar', '403 CLIENT_SUSPENDED; WS 4403; reactivación sin revivir tokens', junitCase(['test_suspension_blocks_login_refresh_access_and_reactivation_does_not_revive_tokens', 'test_ws_closes_on_suspension_without_redis_notice', 'test_suspend_reactivate_cycle_only_affects_target'], 'salidas/17-multiempresa.txt')),
  C('D-03', 'Destructiva', 'Bajar de plan', 'TRV-02 / TRV-08', STD, 'C', 'Profesional a Básico', '402 sin borrar datos; gracia de retención', junitCase(['test_platform_changes_plan_without_closing_sessions_and_is_idempotent', 'test_downgrade_records_grace_and_upgrade_clears_it'], 'salidas/17-multiempresa.txt; salidas/13-unitarias-backend.txt')),
  C('D-04', 'Destructiva', 'Caída de Elasticsearch', 'TRV-07', STD, 'A', 'Detener el motor, operar y reanudar', 'API responde; eventos completos sin duplicados', live(destructive, ['D-04'], 'salidas/12-destructivas.txt; capturas/08-reporte-destructivas.jpg')),
  C('D-05', 'Destructiva', 'Aceptación simultánea de una invitación', 'Alta de cuentas', USR, 'C', 'Dos aceptaciones a la vez', 'Un 201 y un 410', junitCase(['test_public_invitation_is_scoped_single_use_and_not_a_business_session'], 'salidas/17-multiempresa.txt')),
  C('D-06', 'Destructiva', 'Caída de Redis', 'APP-03', REQ, 'A', 'Detener y reanudar Redis', 'Salud 503; vuelve sola a 200', () => {
    const r = live(destructive, ['D-06'], 'salidas/12-destructivas.txt; OBS-03')();
    return {...r, estado: r.estado === 'Aprobada' ? 'Con observación' : r.estado};
  }),
  C('D-07', 'Destructiva', 'Reinicio del backend en operación', 'Disponibilidad', STD, 'A', 'Reiniciar con sondeo continuo', 'Sin pérdida de datos; vuelve sola', live(destructive, ['D-07'], 'salidas/12-destructivas.txt; capturas/08-reporte-destructivas.jpg')),
  C('V-01', 'Volumen', 'Un usuario ingresa muchas veces', 'Especificación §8 (429)', SPEC, 'B', '10 ingresos seguidos, correctos e incorrectos', '1-8 según la clave; desde el 9.º 429', () => {
    const a = load.repeatRight?.data, b = load.repeatWrong?.data;
    if (!a || !b) return {estado: 'No ejecutada', obtenido: 'sin reporte', evidencia: ''};
    return {estado: a.ok && b.ok ? 'Aprobada' : 'Fallida', obtenido: `clave correcta: ${st(a)}, bloqueo en el intento ${a.firstBlockedAttempt}, Retry-After ${a.retryAfterSeconds} s | clave incorrecta: ${st(b)}, bloqueo en el intento ${b.firstBlockedAttempt}`,
      evidencia: `salidas/03-volumen-repeat.txt; salidas/04-volumen-repeat-wrong.txt; capturas/01-app-bloqueo-intentos.jpg; reportes/${load.repeatRight.file}`};
  }),
  C('V-02', 'Volumen', 'Fuerza bruta sobre el 2FA', 'NEW-08', REQ, 'B', '10 códigos erróneos', '8 errores y luego 429', () => ({estado: 'No ejecutada', obtenido: 'Requiere una cuenta con 2FA enrolado; el límite existe en el código (rate_limit_mfa, 8 por usuario cada 5 min) pero no se ejecutó en esta ronda', evidencia: 'OBS-05'})),
  C('V-03', 'Volumen', 'Sesiones simultáneas del mismo usuario', 'APP-03', REQ, 'B', '3 ingresos y cerrar uno', 'Las otras 2 siguen válidas', loadCase(load.sessions, d => `antes ${d.before?.join('/')}; logout ${d.logout}; después ${d.after?.join('/')}`, 'salidas/05-volumen-sessions.txt')),
  C('V-04', 'Volumen', 'Logout masivo', 'APP-03', REQ, 'B', '20 sesiones cierran a la vez', '20 cierres; ningún token válido', loadCase(load.logout, d => `cierres: ${Object.entries(d.logout?.statuses ?? {}).map(([k, v]) => `${v}×HTTP ${k}`).join(', ')}; después: ${Object.entries(d.afterLogout ?? {}).map(([k, v]) => `${v}×HTTP ${k}`).join(', ')}; ${lat(d.logout ?? {})}`, 'salidas/06-volumen-logout-users-20.txt')),
  C('V-05', 'Volumen', 'Muchos usuarios ingresando desde un equipo', 'Especificación §8 (429)', SPEC, 'B', '30 ingresos simultáneos', 'Máx. 20 por IP; resto 429', loadCase(load.burst, d => `${d.granted} ingresos y ${d.blocked} bloqueos; ${lat(d)}`, 'salidas/07-volumen-burst-users-30.txt; capturas/07-reporte-volumen.jpg')),
  C('V-06', 'Volumen', 'Capacidad de ingresos simultáneos', 'Escalabilidad', STD, 'B con IP simulada', '20 y 50 ingresos simultáneos', 'Sin errores 5xx', () => {
    const a = capacity20?.data, b = capacity50?.data;
    if (!a || !b) return {estado: 'No ejecutada', obtenido: 'sin reporte', evidencia: ''};
    return {estado: 'Con observación', obtenido: `20 simultáneos: ${st(a)}, ${lat(a)} | 50 simultáneos: ${st(b)}, ${lat(b)}`,
      evidencia: `salidas/11-volumen-capacity-users-20.txt; salidas/10-volumen-capacity-users-50.txt; capturas/07-reporte-volumen.jpg; OBS-02`};
  }),
  C('V-07', 'Volumen', 'Lectura concurrente', 'Escalabilidad', STD, 'B', '50 usuarios virtuales por 60 s', 'Sin errores 5xx', loadCase(load.read, d => `${d.requests} peticiones (${d.requestsPerSecond}/s), ${d.errors5xx} errores 5xx; ${lat(d)}`, 'salidas/08-volumen-read.txt; capturas/07-reporte-volumen.jpg')),
  C('V-08', 'Volumen', 'Tiempo real concurrente', 'Especificación §7.1', SPEC, 'B', '50 conexiones WebSocket por 120 s', 'Todas conectan; sin cortes', loadCase(load.ws, d => `${d.connected}/50 conectadas, ${d.dropped} cortes, ${d.pingsReceived} latidos recibidos`, 'salidas/09-volumen-ws.txt; capturas/07-reporte-volumen.jpg')),
  C('M-01', 'Manual', 'Push real en el teléfono', 'APP-06', REQ, 'Android (S20)', 'Asignar ticket en primer y segundo plano', 'Llega y abre el ticket; tras logout no llega', () => ({estado: 'No ejecutada', obtenido: 'Requiere el teléfono; aceptado en rondas anteriores (ver docs/estado-actual.md), no repetido en esta ronda', evidencia: 'OBS-05'})),
  C('M-02', 'Manual', 'Biometría para reabrir la sesión', 'NEW-10', REQ, 'Android (S20)', 'Reabrir con huella y fallar', 'Solo desbloquea sesión iniciada; respaldo con contraseña', () => ({estado: 'No ejecutada', obtenido: 'Requiere el teléfono; cubierta por pruebas automatizadas de Flutter (biometric_session_test)', evidencia: 'OBS-05; salidas/20-flutter-test.txt'})),
];
const ranAt = smoke?.data?.ranAt?.slice(0, 10) ?? new Date().toISOString().slice(0, 10);
// Cada salida de consola tiene su vista en el reporte; la captura de esa vista se cita junto a la salida.
const vistas = [[/^salidas\/01-humo\.txt$/, 'capturas/05-reporte-humo.jpg'], [/^salidas\/02b-api-en-vivo\.txt$/, 'capturas/06-reporte-api.jpg'],
  [/^salidas\/(0[3-9]|1[01])-volumen/, 'capturas/07-reporte-volumen.jpg'], [/^salidas\/12-destructivas\.txt$/, 'capturas/08-reporte-destructivas.jpg']];
const conVistas = evidencia => {
  const partes = String(evidencia ?? '').split(/;\s*/).filter(Boolean);
  for (const [patron, captura] of vistas) if (partes.some(p => patron.test(p)) && !partes.includes(captura)) partes.push(captura);
  return partes.join('; ');
};
const matrix = cases.map(({resolve, ...c}) => { const r = resolve(); return {...c, ...r, evidencia: conVistas(r.evidencia), fecha: ranAt}; });

const observaciones = [
  {id: 'OBS-01', severidad: 'Baja', tipo: 'Brecha con la especificación', descripcion: 'El horario de silencio de las preferencias push (especificación §4.4-4.5) no está implementado; el contrato vigente es {enabled, muted_types} y lo documenta docs/contratos-api.md. El primer diseño de F-05 lo detectó: el servidor ignora quiet_hours_* y responde 200.', evidencia: 'salidas/02a-api-en-vivo-primera-ejecucion.txt', recomendacion: 'Decidir con Alloxentric si se implementa o si se acepta la brecha', estado: 'Abierta'},
  {id: 'OBS-02', severidad: 'Media', tipo: 'Rendimiento', descripcion: 'La verificación de contraseña (bcrypt, ~0,3 s) se ejecuta de forma bloqueante en el servidor (tenant_auth_service.py:204) y el entorno de desarrollo usa un solo proceso. 20 ingresos simultáneos tardan hasta 6,6 s; con 50, 21 superan el tiempo de espera de 15 s del cliente.', evidencia: 'salidas/10-volumen-capacity-users-50.txt; salidas/11-volumen-capacity-users-20.txt', recomendacion: 'Ejecutar la verificación en un hilo aparte (asyncio.to_thread) y desplegar con varios procesos sin --reload; repetir V-06', estado: 'Abierta'},
  {id: 'OBS-03', severidad: 'Baja', tipo: 'Manejo de errores', descripcion: 'Con Redis detenido, el ingreso responde 500 en vez de un 503 controlado con mensaje. La salud informa 503 correctamente y todo se recupera solo al volver Redis.', evidencia: 'salidas/12-destructivas.txt', recomendacion: 'Traducir la caída del almacén de sesiones a 503 «Estado de sesión no disponible», como ya hace ws-ticket', estado: 'Abierta'},
  {id: 'OBS-04', severidad: 'Baja', tipo: 'Cobertura y brecha', descripcion: 'La asignación de tickets se implementó con PUT /api/tickets/{id} y no con POST /tickets/{id}/assign (especificación §6.1); los casos 403 (DEVELOPER) y 409 (ticket DONE) no tienen prueba automatizada propia.', evidencia: 'salidas/16-integracion-backend.txt', recomendacion: 'Agregar pruebas de los casos negativos y documentar la diferencia de ruta', estado: 'Abierta'},
  {id: 'OBS-06', severidad: 'Baja', tipo: 'Contenido del correo', descripcion: 'La invitación del primer ADMIN creada desde el panel de plataforma no nombra la empresa: el asunto es «Invitación a CoreStream» y el texto previo dice «CoreStream te invitó a CoreStream». Las invitaciones que envía el ADMIN de una empresa sí la nombran.', evidencia: 'capturas/02-mailpit-bandeja.jpg; capturas/03-mailpit-invitacion.jpg', recomendacion: 'Pasar el nombre de la empresa al correo en platform_clients_service (función _send)', estado: 'Abierta'},
  {id: 'OBS-05', severidad: 'Informativa', tipo: 'Alcance de la ronda', descripcion: 'No se ejecutaron en esta ronda: V-02 (fuerza bruta sobre 2FA, requiere cuenta enrolada), M-01 (push en el teléfono) y M-02 (biometría en el teléfono).', evidencia: '-', recomendacion: 'Ejecutarlas con el teléfono y una cuenta con 2FA antes de la presentación', estado: 'Pendiente'},
];
observaciones.sort((a, b) => a.id.localeCompare(b.id));

const rendimiento = [
  ['V-01', 'Mismo usuario, clave correcta', '1 usuario, 10 intentos seguidos', load.repeatRight],
  ['V-01', 'Mismo usuario, clave incorrecta', '1 usuario, 10 intentos seguidos', load.repeatWrong],
  ['V-04', 'Logout masivo', '20 sesiones', load.logout ? {...load.logout, data: {...load.logout.data, latency: load.logout.data.logout?.latency, statuses: load.logout.data.logout?.statuses}} : null],
  ['V-05', 'Ingresos simultáneos desde un equipo', '30 usuarios', load.burst],
  ['V-06', 'Capacidad (IP simulada)', '20 usuarios', capacity20],
  ['V-06', 'Capacidad (IP simulada)', '50 usuarios', capacity50],
  ['V-07', 'Lectura concurrente', '50 usuarios virtuales, 60 s', load.read],
].filter(r => r[3]).map(([id, escenario, carga, run]) => ({id, escenario, carga, peticiones: run.data.requests ?? Object.values(run.data.statuses ?? {}).reduce((a, b) => a + b, 0),
  porSegundo: run.data.requestsPerSecond ?? null, estados: st(run.data), p50: run.data.latency?.p50 ?? null, p95: run.data.latency?.p95 ?? null, max: run.data.latency?.max ?? null,
  resultado: run.data.ok ? 'Cumple' : 'No cumple', reporte: `reportes/${run.file}`}));
if (load.ws) rendimiento.push({id: 'V-08', escenario: 'Tiempo real concurrente', carga: '50 conexiones, 120 s', peticiones: load.ws.data.connected, porSegundo: null,
  estados: `${load.ws.data.connected} conectadas, ${load.ws.data.dropped} cortes, ${load.ws.data.pingsReceived} latidos`, p50: null, p95: null, max: null, resultado: load.ws.data.ok ? 'Cumple' : 'No cumple', reporte: `reportes/${load.ws.file}`});

const suitesTable = [
  ['T-01', 'Unitarias del backend', 'pytest tests/ --ignore=tests/integration --ignore=tests/tenancy --ignore=tests/migrations', suites.unitarias, 'salidas/13-unitarias-backend.txt', 'reportes/junit-unitarias.xml'],
  ['T-02', 'Integración del backend', 'pytest tests/integration', suites.integracion, 'salidas/16-integracion-backend.txt', 'reportes/junit-integracion.xml'],
  ['T-03', 'Multiempresa', 'trv01-env.sh test pytest tests/tenancy', suites.multiempresa, 'salidas/17-multiempresa.txt', 'reportes/junit-multiempresa.xml'],
  ['T-04', 'Migraciones', 'trv01-env.sh test pytest tests/migrations', suites.migraciones, 'salidas/18-migraciones.txt', 'reportes/junit-migraciones.xml'],
  ['T-05', 'App Flutter', 'flutter test --no-pub', flutter, 'salidas/20-flutter-test.txt', 'reportes/flutter-tests.json'],
].map(([id, suite, comando, s, salida, reporte]) => ({id, suite, comando, total: s?.tests ?? null, aprobadas: s?.passed ?? null, fallidas: s?.failed ?? null, omitidas: s?.skipped ?? null, segundos: s?.seconds ?? null, salida, reporte}));

// ---------------------------------------------------------------- eventos de auditoría (solo lectura)
let auditoria = [];
try {
  const password = readFileSync(join(projectRoot, '.local/audit/reader-password'), 'utf8').trim();
  const query = {size: 12, sort: [{occurred_at: 'desc'}], _source: ['occurred_at', 'action', 'outcome', 'http.status', 'actor.role', 'request_id'],
    query: {bool: {filter: [{term: {'http.status': 429}}, {range: {occurred_at: {gte: 'now-1d'}}}]}}};
  const response = await fetch('http://localhost:9201/corestream-audit-v1/_search', {method: 'POST', body: JSON.stringify(query),
    headers: {'Content-Type': 'application/json', Authorization: `Basic ${Buffer.from(`audit_reader:${password}`).toString('base64')}`}, signal: AbortSignal.timeout(10000)});
  const data = await response.json();
  auditoria = (data.hits?.hits ?? []).map(h => h._source).map(s => ({fecha: s.occurred_at, accion: s.action, resultado: s.outcome, http: s.http?.status, rol: s.actor?.role ?? '(anónimo)', request_id: s.request_id}));
  const total = await fetch('http://localhost:9201/corestream-audit-v1/_count', {method: 'POST', body: JSON.stringify({query: query.query}),
    headers: {'Content-Type': 'application/json', Authorization: `Basic ${Buffer.from(`audit_reader:${password}`).toString('base64')}`}, signal: AbortSignal.timeout(10000)}).then(r => r.json());
  auditoria = {total429: total.count, ultimos: auditoria};
} catch (error) {
  auditoria = {error: error.message, ultimos: []};
}

// ---------------------------------------------------------------- salida
const count = s => matrix.filter(m => m.estado === s).length;
const resumen = {fecha: ranAt, total: matrix.length, aprobadas: count('Aprobada'), observacion: count('Con observación'), fallidas: count('Fallida'), noEjecutadas: count('No ejecutada')};
const capturas = [
  ['capturas/01-app-bloqueo-intentos.jpg', 'Aplicación', 'App web: superado el límite de ingresos, el servidor responde 429 y la app muestra «Demasiados intentos» con la cuenta regresiva para reintentar', 'V-01'],
  ['capturas/02-mailpit-bandeja.jpg', 'Aplicación', 'Mailpit: la invitación del primer ADMIN llega al buzón de pruebas; el asunto no nombra la empresa', 'H-07, F-13, OBS-06'],
  ['capturas/03-mailpit-invitacion.jpg', 'Aplicación', 'Mailpit: correo de invitación con rol, vigencia de 7 días y botón para crear la cuenta', 'H-07, F-13, OBS-06'],
  ['capturas/04-reporte-resumen.jpg', 'Vista del reporte', `Resumen de la ronda: ${resumen.total} casos por estado`, 'Todos'],
  ['capturas/05-reporte-humo.jpg', 'Vista del reporte', 'Pruebas de humo con la salida de consola', 'H-01 a H-08, F-09, S-09'],
  ['capturas/06-reporte-api.jpg', 'Vista del reporte', 'Casos funcionales y de seguridad ejecutados contra la API en vivo', 'F-01, F-03 a F-06, F-08, S-01, S-03 a S-06, S-08'],
  ['capturas/07-reporte-volumen.jpg', 'Vista del reporte', 'Volumen, sesiones repetidas y capacidad, con percentiles de tiempo', 'V-01, V-04 a V-08'],
  ['capturas/08-reporte-destructivas.jpg', 'Vista del reporte', 'Caídas controladas de Elasticsearch, Redis y del backend', 'D-04, D-06, D-07'],
  ['capturas/09-reporte-suites.jpg', 'Vista del reporte', 'Totales de las suites automatizadas', 'T-01 a T-05'],
  ['capturas/10-reporte-auditoria.jpg', 'Vista del reporte', 'Ingresos bloqueados (429) registrados en Elasticsearch', 'F-09, V-01, V-05'],
  ['capturas/11-reporte-observaciones.jpg', 'Vista del reporte', 'Observaciones con su recomendación', 'OBS-01 a OBS-06'],
].map(([archivo, origen, descripcion, casos]) => ({archivo, origen, descripcion, casos, existe: existsSync(join(OUT, archivo))}));
const trazGrupos = [
  [SPEC + ' §4.6 / ' + REQ, 'APP-03 Cierre de sesión con revocación', ['F-01', 'F-02', 'S-05', 'V-03', 'V-04']],
  [SPEC + ' §4.1-4.5 / ' + REQ, 'APP-06 Dispositivos y push FCM', ['F-02', 'F-03', 'F-04', 'F-05', 'M-01']],
  [SPEC + ' §7.1', 'WebSocket autenticado por token', ['H-05', 'F-06', 'D-02', 'V-08']],
  [SPEC + ' §6.1', 'Asignar o reasignar ticket', ['F-07']],
  [SPEC + ' §8', 'Códigos de error transversales', ['H-06', 'S-01', 'S-02', 'S-03', 'S-04', 'S-05', 'S-06', 'S-08', 'V-01', 'V-05']],
  [STD + ' §1', 'TRV-01 Multiempresa y aislamiento', ['H-03', 'S-04', 'S-06', 'D-02', 'T-03', 'T-04']],
  [STD + ' §2', 'TRV-02 Funciones según plan', ['F-08', 'D-03']],
  [STD + ' §6', 'TRV-07 Auditoría y no repudio', ['H-08', 'F-09', 'S-09', 'D-04']],
  [STD + ' §6', 'TRV-08 Retención por plan y exportación', ['F-10', 'D-03']],
  [REQ, 'NEW-08 2FA y acceso con Google', ['F-11', 'F-12', 'V-02']],
  [REQ, 'NEW-10 Biometría para reabrir la sesión', ['M-02']],
  [USR, 'Invitaciones por correo y Mailpit', ['H-07', 'F-13', 'S-07', 'D-05']],
  [USR, 'Proyectos y épicas desde la app', ['F-14', 'D-01']],
  [STD + ' §5', 'Disponibilidad y escalabilidad', ['H-01', 'H-02', 'H-04', 'D-06', 'D-07', 'V-06', 'V-07']],
  [STD, 'Calidad del código', ['T-01', 'T-02', 'T-05', 'T-06']],
].map(([documento, requisito, ids]) => ({documento, requisito, ids}));
const trazabilidad = trazGrupos.flatMap(({documento, requisito, ids}) => ids.map(caso => ({documento, requisito, caso})));
// Controles de completitud: toda evidencia citada existe y todo caso responde a algún requisito.
const faltantes = [...new Set(matrix.flatMap(m => String(m.evidencia ?? '').split(/;\s*/)).filter(p => p.includes('/') && !existsSync(join(OUT, p))))];
const sinTrazabilidad = matrix.map(m => m.id).filter(id => !trazabilidad.some(t => t.caso === id));
// Descripción de cada salida de consola y reporte de máquina para el índice de evidencias del libro Excel.
const describir = [
  [/^salidas\/01-/, 'H-01 a H-08: smoke.mjs --with-audit'],
  [/^salidas\/02a-/, 'Casos F y S en vivo, primera ejecución: F-05 detectó la brecha OBS-01'],
  [/^salidas\/02b-/, 'Casos F y S en vivo: api-checks.mjs'],
  [/^salidas\/03-/, 'V-01: un usuario, 10 ingresos seguidos con la clave correcta'],
  [/^salidas\/04-/, 'V-01: un usuario, 10 ingresos seguidos con clave incorrecta'],
  [/^salidas\/05-/, 'V-03: tres sesiones del mismo usuario; se cierra una'],
  [/^salidas\/06-/, 'V-04: 20 sesiones cierran a la vez'],
  [/^salidas\/07-/, 'V-05: 30 ingresos simultáneos desde un equipo'],
  [/^salidas\/08-/, 'V-07: lectura concurrente, 50 usuarios virtuales por 60 s'],
  [/^salidas\/09-/, 'V-08: 50 conexiones de tiempo real por 120 s'],
  [/^salidas\/10-/, 'V-06: 50 ingresos simultáneos con IP simulada'],
  [/^salidas\/11-/, 'V-06: 20 ingresos simultáneos con IP simulada'],
  [/^salidas\/12-/, 'D-04, D-06 y D-07: destructive.mjs --confirm'],
  [/^salidas\/13-/, 'T-01: unitarias del backend'],
  [/^salidas\/14-/, 'T-06: ruff'],
  [/^salidas\/15-/, 'T-06: mypy'],
  [/^salidas\/16-/, 'T-02: integración del backend'],
  [/^salidas\/17-/, 'T-03: suite multiempresa en entorno efímero'],
  [/^salidas\/18-/, 'T-04: migraciones'],
  [/^salidas\/19-/, 'T-06: flutter analyze'],
  [/^salidas\/20-/, 'T-05: flutter test'],
  [/^reportes\/smoke-/, 'JSON de humo (H-01 a H-08)'],
  [/^reportes\/api-checks-/, 'JSON de los casos F y S en vivo'],
  [/^reportes\/load-repeat-/, 'JSON de V-01'],
  [/^reportes\/load-sessions-/, 'JSON de V-03'],
  [/^reportes\/load-logout-/, 'JSON de V-04'],
  [/^reportes\/load-burst-/, 'JSON de V-05'],
  [/^reportes\/load-capacity-/, 'JSON de V-06'],
  [/^reportes\/load-read-/, 'JSON de V-07'],
  [/^reportes\/load-ws-/, 'JSON de V-08'],
  [/^reportes\/destructive-/, 'JSON de D-04, D-06 y D-07'],
  [/^reportes\/junit-unitarias/, 'JUnit de T-01'],
  [/^reportes\/junit-integracion/, 'JUnit de T-02'],
  [/^reportes\/junit-multiempresa/, 'JUnit de T-03'],
  [/^reportes\/junit-migraciones/, 'JUnit de T-04'],
  [/^reportes\/flutter-tests/, 'Eventos JSON de flutter test (T-05)'],
];
const archivos = ['salidas', 'reportes'].flatMap(dir => existsSync(join(OUT, dir)) ? readdirSync(join(OUT, dir)).sort().map(f => `${dir}/${f}`) : [])
  .map(archivo => ({archivo, descripcion: describir.find(([patron]) => patron.test(archivo))?.[1] ?? ''}));
const sinDescripcion = archivos.filter(a => !a.descripcion).map(a => a.archivo);
const data = {proyecto: 'CoreStream App', equipo: 'Grupo 5, sección 010V (Duoc UC)', resumen, matrix, suites: suitesTable, rendimiento, observaciones, trazabilidad, auditoria, capturas, archivos, reportesCopiados: copied};
writeFileSync(join(OUT, 'evidencia-datos.json'), JSON.stringify(data, null, 2));

const esc = v => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const badge = s => `<span class="b ${{'Aprobada': 'ok', 'Cumple': 'ok', 'Fallida': 'ko', 'No cumple': 'ko', 'Con observación': 'warn', 'No ejecutada': 'na'}[s] ?? 'na'}">${esc(s)}</span>`;
// Las rutas de evidencia son relativas a la carpeta del reporte; las observaciones apuntan a su sección.
const evLinks = v => String(v ?? '').split(/;\s*/).filter(Boolean).map(p => p.includes('/') ? `<a href="${esc(p)}">${esc(p)}</a>` : /^OBS-\d+$/.test(p) ? `<a href="#observaciones">${esc(p)}</a>` : esc(p)).join('<br>');
const table = (cols, rows) => `<div class="tw"><table><thead><tr>${cols.map(c => `<th>${esc(c[0])}</th>`).join('')}</tr></thead><tbody>${rows.map(r => `<tr>${cols.map(c => {
  // c[3] marca columnas con rutas, JSON o identificadores largos: solo ellas pueden cortarse en cualquier punto.
  const cls = [typeof r[c[1]] === 'number' && 'n', c[3] && 'w'].filter(Boolean).join(' ');
  return `<td${cls ? ` class="${cls}"` : ''}>${c[2] ? c[2](r[c[1]], r) : esc(r[c[1]])}</td>`;
}).join('')}</tr>`).join('')}</tbody></table></div>`;
const salida = file => existsSync(join(salidas, file)) ? `<pre>${esc(readFileSync(join(salidas, file), 'utf8').trim())}</pre>` : '';
const section = (id, title, body) => `<section id="${id}"><h2>${esc(title)}</h2>${body}</section>`;
const estadoDe = id => matrix.find(m => m.id === id)?.estado ?? 'Sin caso';
const indice = [['resumen', 'Resumen'], ['humo', 'Humo'], ['api', 'API en vivo'], ['volumen', 'Volumen'], ['destructivas', 'Destructivas'], ['suites', 'Suites'], ['auditoria', 'Auditoría'], ['casos', 'Matriz de casos'], ['trazabilidad', 'Trazabilidad'], ['observaciones', 'Observaciones'], ['capturas', 'Capturas']];
const generado = new Date().toLocaleString('es-CL', {timeZone: 'America/Santiago', dateStyle: 'long', timeStyle: 'short'});
const clientCode = api?.data?.clientCode ?? '';
const html = `<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Evidencia de pruebas CoreStream ${esc(ranAt)}</title>
<style>
:root{--ink:#17202F;--mut:#5D6980;--line:#DFE5F0;--bg:#F2F5FA;--ok:#1E7A4A;--okbg:#E3F4EA;--ko:#B3261E;--kobg:#FBE4E2;--warn:#8A5300;--warnbg:#FDF0D8;--na:#4A5568;--nabg:#E9EDF3;--acc:#2A62D6}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Segoe UI",Arial,sans-serif}
header{background:#fff;border-bottom:1px solid var(--line);padding:20px 32px}h1{margin:0;font-size:22px}header p{margin:4px 0 0;color:var(--mut)}
nav{display:flex;flex-wrap:wrap;gap:4px 16px;background:#fff;border-bottom:1px solid var(--line);padding:8px 32px;font-size:13px}
a{color:var(--acc);text-decoration:none}a:hover{text-decoration:underline}
main{padding:8px 32px 40px;max-width:1280px}section{background:#fff;border:1px solid var(--line);border-radius:10px;padding:18px 22px;margin:18px 0}
h2{margin:0 0 12px;font-size:17px}.tw{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}th{background:#EEF2F8;text-align:left;font-weight:600}
th,td{border:1px solid var(--line);padding:6px 8px;vertical-align:top}td{overflow-wrap:break-word}.w{overflow-wrap:anywhere}td:first-child,.b,.tc,.n{white-space:nowrap}.n{font-variant-numeric:tabular-nums}
pre{background:#0F1724;color:#E4E9F2;border-radius:8px;padding:12px 14px;font:12px/1.45 Consolas,monospace;white-space:pre-wrap;overflow-wrap:anywhere;margin:10px 0 0}
.kpis{display:flex;gap:12px;flex-wrap:wrap}.kpi{flex:1;min-width:150px;border:1px solid var(--line);border-radius:8px;padding:10px 14px}.kpi b{display:block;font-size:24px}.kpi span{color:var(--mut);font-size:12px}
.b{display:inline-block;border-radius:6px;padding:1px 8px;font-weight:600;font-size:12px}.ok{background:var(--okbg);color:var(--ok)}.ko{background:var(--kobg);color:var(--ko)}.warn{background:var(--warnbg);color:var(--warn)}.na{background:var(--nabg);color:var(--na)}
.note{color:var(--mut);font-size:12px;margin-top:8px}.tc{display:inline-block;margin:0 12px 4px 0}
.gal{display:grid;grid-template-columns:repeat(auto-fill,minmax(280px,1fr));gap:14px}figure{margin:0;border:1px solid var(--line);border-radius:8px;overflow:hidden}
figure img{display:block;width:100%;height:auto;border-bottom:1px solid var(--line)}figcaption{padding:8px 10px;font-size:12.5px}
footer{color:var(--mut);font-size:12px;padding:0 32px 32px}
@media (max-width:640px){header,nav,main,footer{padding-left:16px;padding-right:16px}section{padding:14px}}
@page{size:A4 landscape;margin:12mm}
@media print{body{background:#fff;font-size:11px}nav{display:none}header{padding:0 0 8px}main{padding:0;max-width:none}section{border:0;padding:0;margin:0 0 16px}
h2{break-after:avoid}thead{display:table-header-group}tr,figure{break-inside:avoid}.tw{overflow:visible}
pre{background:#F4F6FA;color:var(--ink);border:1px solid var(--line)}.b,th{-webkit-print-color-adjust:exact;print-color-adjust:exact}}
</style></head><body>
<header><h1>Evidencia de ejecución de pruebas: CoreStream App</h1><p>${esc(data.equipo)} · Ronda del ${esc(ranAt)} · Ambiente local (Docker Desktop, servidor de desarrollo de un proceso) · Empresa de pruebas ${esc(clientCode)}</p></header>
<nav aria-label="Secciones del reporte">${indice.map(([id, t]) => `<a href="#${id}">${esc(t)}</a>`).join('')}</nav>
<main>
${section('resumen', 'Resumen de la ronda', `<div class="kpis"><div class="kpi"><b>${resumen.total}</b><span>casos</span></div><div class="kpi"><b>${resumen.aprobadas}</b><span>aprobados</span></div><div class="kpi"><b>${resumen.observacion}</b><span>con observación</span></div><div class="kpi"><b>${resumen.fallidas}</b><span>fallidos</span></div><div class="kpi"><b>${resumen.noEjecutadas}</b><span>no ejecutados</span></div></div>
<p class="note"><b>Estados.</b> Aprobada: cumple lo esperado. Con observación: cumple, con un hallazgo registrado en Observaciones. Fallida: no cumple. No ejecutada: queda fuera de esta ronda, con su motivo.</p>
<p class="note"><b>Ambientes.</b> A: instalación local de demostración, solo recorridos no destructivos. B: empresa de pruebas ${esc(clientCode)} con usuarios sintéticos y limpieza por manifiesto. C: entorno efímero con PostgreSQL y Redis propios, retirado al terminar. Contenedor: suites dentro del contenedor del backend contra la base de prueba.</p>`)}
${section('humo', 'Pruebas de humo (H-01 a H-08)', table([['ID', 'id'], ['Comprobación', 'name'], ['Resultado', 'ok', v => badge(v === null ? 'No ejecutada' : v ? 'Aprobada' : 'Fallida')], ['Detalle', 'detail'], ['ms', 'ms']], smoke?.data?.checks ?? []) + salida('01-humo.txt'))}
${section('api', 'Funcionales y de seguridad en vivo', table([['ID', 'id'], ['Caso', 'name'], ['Esperado', 'expected'], ['Obtenido', 'observed', null, true], ['Resultado', 'ok', v => badge(v ? 'Aprobada' : 'Fallida')]], api?.data?.results ?? []) + salida('02b-api-en-vivo.txt'))}
${section('volumen', 'Volumen, sesiones repetidas y capacidad', table([['ID', 'id'], ['Escenario', 'escenario'], ['Carga', 'carga'], ['Peticiones', 'peticiones'], ['Por segundo', 'porSegundo'], ['Estados HTTP', 'estados'], ['p50 ms', 'p50'], ['p95 ms', 'p95'], ['Máx. ms', 'max'], ['Resultado', 'resultado', badge]], rendimiento) + '<p class="note">Límites del servidor: 8 ingresos por correo y 20 por IP cada 5 minutos. La capacidad se mide con IP simulada solo durante la prueba. Ambiente de desarrollo con un proceso: los tiempos son línea base, no capacidad de producción.</p>' + salida('03-volumen-repeat.txt'))}
${section('destructivas', 'Pruebas destructivas controladas', table([['ID', 'id'], ['Caso', 'name'], ['Esperado', 'expected'], ['Obtenido', 'observed', null, true], ['Duración s', 'seconds'], ['Resultado', 'ok', v => badge(v ? 'Aprobada' : 'Fallida')]], destructive?.data?.results ?? []) + salida('12-destructivas.txt'))}
${section('suites', 'Suites automatizadas', table([['ID', 'id'], ['Suite', 'suite'], ['Total', 'total'], ['Aprobadas', 'aprobadas'], ['Fallidas', 'fallidas'], ['Omitidas', 'omitidas'], ['Segundos', 'segundos'], ['Evidencia', 'reporte', (v, r) => evLinks(`${r.salida}; ${v}`), true]], suitesTable))}
${section('auditoria', 'Auditoría: intentos bloqueados (HTTP 429) registrados en Elasticsearch', `<p>Eventos 429 de las últimas 24 horas: <b>${esc(auditoria.total429 ?? '-')}</b>. Últimos registrados:</p>` + table([['Fecha (UTC)', 'fecha'], ['Acción', 'accion'], ['Resultado', 'resultado'], ['HTTP', 'http'], ['Rol', 'rol'], ['request_id', 'request_id', null, true]], auditoria.ultimos ?? []) + '<p class="note">Consulta de solo lectura con el usuario audit_reader al índice corestream-audit-v1.</p>')}
${section('casos', 'Matriz de casos', table([['ID', 'id'], ['Tipo', 'tipo'], ['Caso', 'caso'], ['Requisito', 'requisito'], ['Esperado', 'esperado'], ['Obtenido', 'obtenido', null, true], ['Estado', 'estado', badge], ['Evidencia', 'evidencia', evLinks, true]], matrix))}
${section('trazabilidad', 'Trazabilidad: requisito y casos que lo prueban', table([['Documento de origen', 'documento'], ['Requisito', 'requisito'], ['Casos y estado', 'ids', ids => ids.map(id => `<span class="tc">${esc(id)} ${badge(estadoDe(id))}</span>`).join('')]], trazGrupos))}
${section('observaciones', 'Observaciones', table([['ID', 'id'], ['Severidad', 'severidad'], ['Tipo', 'tipo'], ['Descripción', 'descripcion', null, true], ['Recomendación', 'recomendacion', null, true], ['Estado', 'estado']], observaciones))}
${section('capturas', 'Capturas de pantalla', `<p class="note">Las capturas de la aplicación muestran la pantalla real durante la prueba. Las vistas del reporte muestran esta misma página, cuyos datos se leen de reportes/ y salidas/.</p>
<div class="gal">${capturas.filter(c => c.existe).map(c => `<figure><a href="${esc(c.archivo)}"><img src="${esc(c.archivo)}" alt="${esc(c.descripcion)}" loading="lazy"></a><figcaption><b>${esc(c.archivo.split('/').pop())}</b> · ${esc(c.origen)}<br>${esc(c.descripcion)}<br><span class="note">Casos: ${esc(c.casos)}</span></figcaption></figure>`).join('')}</div>`)}
</main>
<footer>Generado el ${esc(generado)} con scripts/verification/evidence-report.mjs a partir de reportes/ (JSON y JUnit) y salidas/ (consola). Cada caso de la matriz cita su evidencia.</footer>
</body></html>`;
writeFileSync(join(OUT, 'reporte-evidencia.html'), html);
console.log(JSON.stringify({resumen, suites: suitesTable.map(s => `${s.id} ${s.aprobadas}/${s.total} (${s.fallidas} fallidas)`), auditoria429: auditoria.total429,
  capturas: `${capturas.filter(c => c.existe).length}/${capturas.length}`, evidenciaFaltante: faltantes, casosSinTrazabilidad: sinTrazabilidad, archivosSinDescripcion: sinDescripcion,
  archivos: ['evidencia-datos.json', 'reporte-evidencia.html', ...copied.map(f => `reportes/${f}`)].length}, null, 2));
