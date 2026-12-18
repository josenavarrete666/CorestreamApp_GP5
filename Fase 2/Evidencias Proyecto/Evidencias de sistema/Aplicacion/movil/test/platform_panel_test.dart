import 'dart:async';

import 'package:corestream_mobile/data/api_error.dart';
import 'package:corestream_mobile/platform/platform_api.dart';
import 'package:corestream_mobile/platform/platform_app.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

const companyId = '52b670d3-f0e6-4554-95f5-5b476c80b175';
Map<String, Object?> company({String status = 'ACTIVE', String onboarding = 'pending', String name = 'Empresa uno', String plan = 'BASIC'}) => {
  'id': companyId, 'code': 'empresa-uno', 'name': name, 'status': status, 'onboarding_status': onboarding, 'plan': plan,
  'created_at': '2026-11-09T01:00:00Z', 'updated_at': '2026-11-09T01:00:00Z',
};
final operator = {'id': userId, 'email': 'op@example.com', 'full_name': 'Operador'};
Map<String, Object?> issued() => {'client': company(), 'invitation': {
  'token': 'secret-token', 'invite_path': '/#/invite/secret-token', 'expires_at': '2026-11-16T01:00:00Z', 'email_sent': false,
}};

PlatformApi api(FakeAdapter adapter, {String? csrf = 'platform-csrf'}) =>
    PlatformApi('http://localhost:8001', dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform(), csrf: (_) => csrf);

ResponseBody signedIn(RequestOptions r, {List<Map<String, Object?>>? items}) {
  if (r.path.endsWith('/refresh')) return response(token('restored'));
  if (r.path.endsWith('/login')) return response(token('fresh'));
  if (r.path.endsWith('/me')) return response(operator);
  if (r.path == '/api/platform/clients/' && r.method == 'GET') {
    final rows = items ?? [company()];
    return response({'items': rows, 'total': rows.length});
  }
  return response(company());
}

void main() {
  test('refresh usa CSRF propio y nunca la cookie ni cabecera empresarial', () async {
    final adapter = FakeAdapter((r) async => signedIn(r));
    final client = api(adapter);
    addTearDown(client.dispose);
    await client.restore();
    final refresh = adapter.requests.first;
    expect(refresh.path, '/api/platform/auth/refresh');
    expect(refresh.headers['X-Platform-CSRF-Token'], 'platform-csrf');
    expect(refresh.headers.containsKey('X-CSRF-Token'), false);
    expect(adapter.requests.last.headers['Authorization'], 'Bearer restored');
  });

  test('sin CSRF de plataforma no se intenta renovar', () async {
    final adapter = FakeAdapter((r) async => signedIn(r));
    final client = api(adapter, csrf: null);
    addTearDown(client.dispose);
    await expectLater(client.restore(), throwsA(isA<ApiError>().having((e) => e.status, 'status', 401)));
    expect(adapter.requests, isEmpty);
  });

  test('solo llama a rutas de plataforma', () async {
    final adapter = FakeAdapter((r) async => signedIn(r));
    final client = api(adapter);
    addTearDown(client.dispose);
    await client.login('OP@example.com', 'password-synthetic');
    await client.companies(status: 'ACTIVE');
    await client.company(companyId);
    await client.rename(companyId, 'Otra');
    await client.setSuspended(companyId, true);
    await client.setSuspended(companyId, false);
    expect(adapter.requests.every((r) => r.path.startsWith('/api/platform/')), true);
    expect(adapter.requests.first.data, {'email': 'op@example.com', 'password': 'password-synthetic'});
  });

  test('un 401 con refresh rechazado pierde la sesión sin bucle', () async {
    var lost = 0;
    final adapter = FakeAdapter((r) async {
      if (r.path.endsWith('/login')) return response(token('fresh'));
      if (r.path.endsWith('/me')) return response(operator);
      if (r.path.endsWith('/refresh')) return response({'detail': 'no'}, 401);
      return response({'detail': 'no'}, 401);
    });
    final client = api(adapter)..onSessionLost = () => lost++;
    addTearDown(client.dispose);
    await client.login('op@example.com', 'x');
    await expectLater(client.companies(), throwsA(isA<ApiError>()));
    expect(lost, 1);
    expect(adapter.requests.where((r) => r.path.endsWith('/refresh')).length, 1);
  });

  test('contrato estricto: estado desconocido no se acepta', () {
    expect(() => PlatformCompany.fromJson({...company(), 'status': 'OTHER'}), throwsA(isA<ApiError>()));
    expect(() => PlatformCompany.fromJson({...company(), 'onboarding_status': null}), throwsA(isA<ApiError>()));
    expect(() => PlatformCompany.fromJson({...company(), 'plan': 'ENTERPRISE'}), throwsA(isA<ApiError>()));
  });

  Future<void> pumpPanel(WidgetTester tester, FakeAdapter adapter, {
    String? csrf = 'platform-csrf',
    VoidCallback? openAppSignIn,
  }) async {
    tester.view.physicalSize = const Size(1280, 900);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    final client = api(adapter, csrf: csrf);
    addTearDown(client.dispose);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    await tester.pumpWidget(ProviderScope(overrides: [prefsProvider.overrideWithValue(prefs)],
        child: PlatformApp(api: client, appOrigin: 'http://localhost:7358', openAppSignIn: openAppSignIn)));
    await tester.pumpAndSettle();
  }

  testWidgets('sin sesión muestra login y un error de credenciales visible', (tester) async {
    final adapter = FakeAdapter((r) async => response({'detail': 'No se pudo validar la identidad'}, 401));
    await pumpPanel(tester, adapter, csrf: null);
    await tester.enterText(find.byKey(const Key('platform_email')), 'op@example.com');
    await tester.enterText(find.byKey(const Key('platform_password')), 'bad');
    await tester.tap(find.byKey(const Key('platform_login')));
    await tester.pumpAndSettle();
    expect(find.text('Credenciales de plataforma incorrectas.'), findsOneWidget);
  });

  testWidgets('acceso compartido vuelve al inicio tras confirmar el cierre del operador', (tester) async {
    final logout = Completer<ResponseBody>();
    var redirects = 0;
    final adapter = FakeAdapter((r) async {
      if (r.path == '/api/platform/auth/logout') return logout.future;
      return signedIn(r);
    });
    await pumpPanel(tester, adapter, openAppSignIn: () => redirects++);

    await tester.tap(find.byKey(const Key('platform_logout')));
    await tester.pump();
    expect(redirects, 0);

    logout.complete(response({'message': 'Sesión cerrada'}));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.path == '/api/platform/auth/logout'), hasLength(1));
    expect(redirects, 1);
    expect(find.byKey(const Key('platform_login')), findsNothing);
  });

  testWidgets('un enlace al panel sin sesión abre el acceso compartido', (tester) async {
    var redirects = 0;
    final adapter = FakeAdapter((r) async => signedIn(r));
    await pumpPanel(tester, adapter, csrf: null, openAppSignIn: () => redirects++);
    expect(redirects, 1);
    expect(find.byKey(const Key('platform_login')), findsNothing);
    expect(adapter.requests, isEmpty);
  });

  testWidgets('lista y estado vacío provienen de la API', (tester) async {
    await pumpPanel(tester, FakeAdapter((r) async => signedIn(r, items: [])));
    expect(find.byKey(const Key('company_empty')), findsOneWidget);
  });

  testWidgets('alta muestra el enlace una vez y no aparece en la lista', (tester) async {
    final adapter = FakeAdapter((r) async => r.method == 'POST' && r.path == '/api/platform/clients/' ? response(issued(), 201) : signedIn(r));
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_new')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('company_name')), 'Empresa uno');
    await tester.enterText(find.byKey(const Key('company_code')), 'empresa-uno');
    await tester.enterText(find.byKey(const Key('company_admin_email')), 'admin@example.com');
    await tester.tap(find.byKey(const Key('company_submit')));
    await tester.pumpAndSettle();
    expect(find.text('http://localhost:7358/#/invite/secret-token'), findsOneWidget);
    expect(find.textContaining('No se envió correo'), findsOneWidget);
    await tester.tap(find.byKey(const Key('invitation_close')));
    await tester.pumpAndSettle();
    expect(find.textContaining('secret-token'), findsNothing);
    expect(find.byKey(const Key('company_empresa-uno')), findsOneWidget);
  });

  testWidgets('resultado ambiguo reconsulta por código y no repite el POST', (tester) async {
    var posts = 0;
    final adapter = FakeAdapter((r) async {
      if (r.method == 'POST' && r.path == '/api/platform/clients/') { posts++; return response({'detail': 'fallo'}, 500); }
      return signedIn(r);
    });
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_new')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('company_name')), 'Empresa uno');
    await tester.enterText(find.byKey(const Key('company_code')), 'empresa-uno');
    await tester.enterText(find.byKey(const Key('company_admin_email')), 'admin@example.com');
    await tester.tap(find.byKey(const Key('company_submit')));
    await tester.pumpAndSettle();
    expect(posts, 1);
    expect(find.textContaining('ya existe'), findsOneWidget);
    expect(adapter.requests.last.queryParameters['code'], 'empresa-uno');
  });

  testWidgets('suspender pide confirmación y muestra el estado del servidor', (tester) async {
    var suspended = false;
    final adapter = FakeAdapter((r) async {
      if (r.path.endsWith('/suspend')) { suspended = true; return response(company(status: 'SUSPENDED')); }
      if (r.path == '/api/platform/clients/$companyId') return response(company(status: suspended ? 'SUSPENDED' : 'ACTIVE'));
      return signedIn(r);
    });
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_empresa-uno')));
    await tester.pumpAndSettle();
    expect(find.text('Estado: Activa'), findsOneWidget);
    await tester.tap(find.byKey(const Key('detail_toggle')));
    await tester.pumpAndSettle();
    expect(suspended, false);
    await tester.tap(find.byKey(const Key('company_confirm')));
    await tester.pumpAndSettle();
    expect(find.text('Estado: Suspendida'), findsOneWidget);
    expect(find.byKey(const Key('detail_reissue')), findsNothing);
  });

  testWidgets('el alta envía el plan elegido', (tester) async {
    final adapter = FakeAdapter((r) async => r.method == 'POST' && r.path == '/api/platform/clients/' ? response(issued(), 201) : signedIn(r));
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_new')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('company_name')), 'Empresa uno');
    await tester.enterText(find.byKey(const Key('company_code')), 'empresa-uno');
    await tester.enterText(find.byKey(const Key('company_admin_email')), 'admin@example.com');
    await tester.tap(find.byKey(const Key('company_plan_PROFESSIONAL')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('company_submit')));
    await tester.pumpAndSettle();
    final post = adapter.requests.firstWhere((r) => r.method == 'POST' && r.path == '/api/platform/clients/');
    expect((post.data as Map)['plan'], 'PROFESSIONAL');
  });

  testWidgets('cambiar de plan pide confirmación y muestra el plan del servidor', (tester) async {
    var plan = 'PROFESSIONAL';
    var posts = 0;
    final adapter = FakeAdapter((r) async {
      if (r.path.endsWith('/plan')) { posts++; plan = (r.data as Map)['plan'] as String; return response(company(plan: plan)); }
      if (r.path == '/api/platform/clients/$companyId') return response(company(plan: plan));
      return signedIn(r, items: [company(plan: plan)]);
    });
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_empresa-uno')));
    await tester.pumpAndSettle();
    expect(find.text('Plan: Profesional'), findsOneWidget);
    await tester.tap(find.byKey(const Key('detail_plan_change')));
    await tester.pumpAndSettle();
    expect(posts, 0);
    expect(find.textContaining('Sus datos se conservan'), findsOneWidget);
    await tester.tap(find.byKey(const Key('company_plan_confirm')));
    await tester.pumpAndSettle();
    expect(posts, 1);
    expect(plan, 'BASIC');
    expect(find.text('Plan: Básico'), findsOneWidget);
  });

  testWidgets('alta completada no ofrece reemitir', (tester) async {
    final adapter = FakeAdapter((r) async => r.path == '/api/platform/clients/$companyId'
        ? response(company(onboarding: 'ready')) : signedIn(r, items: [company(onboarding: 'ready')]));
    await pumpPanel(tester, adapter);
    await tester.tap(find.byKey(const Key('company_empresa-uno')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('detail_reissue')), findsNothing);
    expect(find.text('Alta completada'), findsOneWidget);
  });

  test('suggestCompanyCode forma un código válido desde el nombre', () {
    final valid = RegExp(r'^[a-z0-9][a-z0-9-]{2,62}$');
    expect(suggestCompanyCode('Alloxentric'), 'alloxentric');
    expect(suggestCompanyCode('  Constructora Ñandú & Hijos S.A.  '), 'constructora-nandu-hijos-s-a');
    expect(suggestCompanyCode('Café   Océano'), 'cafe-oceano');
    expect(suggestCompanyCode('AB'), '');
    expect(suggestCompanyCode('---'), '');
    expect(suggestCompanyCode('x' * 100).length, 63);
    for (final name in ['Alloxentric', 'Acme Chile', 'Banco 24 Horas', 'ñ' * 70]) {
      expect(valid.hasMatch(suggestCompanyCode(name)), true, reason: name);
    }
  });

  testWidgets('el código sigue al nombre hasta que se edita a mano', (tester) async {
    await pumpPanel(tester, FakeAdapter((r) async => signedIn(r)));
    await tester.tap(find.byKey(const Key('company_new')));
    await tester.pumpAndSettle();
    String code() => tester.widget<TextField>(find.byKey(const Key('company_code'))).controller!.text;
    await tester.enterText(find.byKey(const Key('company_name')), 'Acme Chile');
    expect(code(), 'acme-chile');
    await tester.enterText(find.byKey(const Key('company_name')), 'Acme Chile SpA');
    expect(code(), 'acme-chile-spa');
    await tester.enterText(find.byKey(const Key('company_code')), 'acme');
    await tester.enterText(find.byKey(const Key('company_name')), 'Acme Perú');
    expect(code(), 'acme');
  });
}
