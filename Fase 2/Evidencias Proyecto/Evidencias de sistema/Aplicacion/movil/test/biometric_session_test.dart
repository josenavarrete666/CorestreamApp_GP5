import 'dart:async';
import 'dart:convert';

import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/http_platform_native.dart';
import 'package:corestream_mobile/main.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/services/biometric_session_lock.dart';
import 'package:corestream_mobile/services/push_service.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_secure_storage/flutter_secure_storage.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

class TestBiometrics extends DeviceBiometrics {
  TestBiometrics({this.enrolled = true});
  final bool enrolled;
  @override
  bool get supported => true;
  @override
  Future<bool> get available async => enrolled;
  FutureOr<BiometricResult> result = BiometricResult.verified;
  int calls = 0;

  @override
  Future<BiometricResult> confirm(String reason) async {
    calls++;
    return result;
  }
}

const _origin = 'http://localhost:8001';
const _marker = 'biometric_session_saved:$_origin';
const _storeKey = 'corestream.session:$_origin';
const _unlock = Key('biometric_unlock');
const _password = Key('biometric_password');
const _login = Key('login_password');

class AppServer {
  AppServer({this.mfa = false, this.company, this.role = 'DEVELOPER'});
  final bool mfa;
  final String? company;
  final String role;
  int _issued = 0;
  int refreshes = 0;
  bool revoked = false;
  bool offline = false;

  ResponseBody _issue() {
    _issued++;
    return response(
        {
          ...token('session-$_issued'),
          if (company != null) 'client_id': company,
        },
        200,
        {
          'set-cookie': [
            'refresh_token=refresh-$_issued; HttpOnly; Max-Age=604800; Path=/api/auth; SameSite=Strict',
            'csrf_token=csrf-$_issued; Max-Age=604800; Path=/; SameSite=Strict',
          ],
        });
  }

  ResponseBody handle(RequestOptions request) {
    switch (request.path) {
      case '/api/auth/login':
        return mfa
            ? response({'challenge_id': 'synthetic-challenge'}, 202)
            : _issue();
      case '/api/auth/mfa/verify':
        return _issue();
      case '/api/auth/me':
        return revoked
            ? response({'detail': 'Revocada'}, 401)
            : response({
                ...profile(role: role),
                if (company != null) ...{
                  'client_id': company,
                  'client': {
                    'id': company,
                    'code': 'test-a',
                    'name': 'Empresa A'
                  },
                },
              });
      case '/api/auth/refresh':
        refreshes++;
        if (offline) {
          return response({'detail': 'Temporalmente no disponible'}, 503);
        }
        final cookie = request.headers['cookie'] as String? ?? '';
        final csrf = request.headers['X-CSRF-Token'];
        if (revoked ||
            !cookie.contains('refresh_token=refresh-$_issued') ||
            csrf != 'csrf-$_issued') {
          return response({'detail': 'Revocada'}, 401);
        }
        return _issue();
      case '/api/auth/logout':
        revoked = true;
        return response({'message': 'Sesión cerrada'});
      case '/api/notifications/unread-count':
        return response({'unread_count': 0, 'user_id': userId});
      default:
        return response([]);
    }
  }
}

Future<FakeAdapter> _mount(
  WidgetTester tester,
  TestBiometrics device,
  AppServer server,
) async {
  // Cada montaje usa un contenedor y un cookie jar nuevos, como al reabrir Android.
  await tester.pumpWidget(const SizedBox.shrink());
  await tester.pump();
  final prefs = await SharedPreferences.getInstance();
  final adapter = FakeAdapter(server.handle);
  final client = ApiClient(_origin,
      dio: Dio()..httpClientAdapter = adapter, platform: NativeHttpPlatform());
  addTearDown(client.dispose);
  await tester.pumpWidget(ProviderScope(
    overrides: [
      prefsProvider.overrideWithValue(prefs),
      apiModeProvider.overrideWithValue(true),
      apiClientProvider.overrideWithValue(client),
      apiWebsocketProvider.overrideWithValue(null),
      deviceBiometricsProvider.overrideWithValue(device),
      pushServiceProvider.overrideWithValue(NoopPushService()),
    ],
    child: const CoreStreamApp(),
  ));
  await tester.pumpAndSettle();
  return adapter;
}

Future<void> _signIn(WidgetTester tester) async {
  await tester.enterText(
      find.byKey(const Key('login_email')), 'developer@example.com');
  await tester.enterText(find.byKey(_login), 'synthetic-password');
  await tester.tap(find.byKey(const Key('login_submit')));
  await tester.pumpAndSettle();
}

Future<void> _verifyMfa(WidgetTester tester) async {
  await tester.enterText(find.byKey(const Key('mfa_code')), '123456');
  await tester.tap(find.byKey(const Key('mfa_submit')));
  await tester.pumpAndSettle();
}

Future<void> _tap(WidgetTester tester, Key key) async {
  await tester.tap(find.byKey(key));
  await tester.pumpAndSettle();
}

Future<void> _returnFromBackground(WidgetTester tester) async {
  for (final state in [
    AppLifecycleState.inactive,
    AppLifecycleState.hidden,
    AppLifecycleState.paused,
    AppLifecycleState.hidden,
    AppLifecycleState.inactive,
    AppLifecycleState.resumed,
  ]) {
    tester.binding.handleAppLifecycleStateChanged(state);
  }
  await tester.pumpAndSettle();
}

void main() {
  setUp(() {
    SharedPreferences.setMockInitialValues({});
    FlutterSecureStorage.setMockInitialValues({});
  });

  testWidgets(
      'Ofrece guardar luego de 2FA y reabre una sesión con las cookies rotadas',
      (tester) async {
    final device = TestBiometrics();
    const company = '52b670d3-f0e6-4554-95f5-5b476c80b175';
    final server = AppServer(mfa: true, company: company, role: 'TEAM_LEADER');
    await _mount(tester, device, server);
    await _signIn(tester);
    expect(find.byKey(_unlock), findsNothing);
    await _verifyMfa(tester);
    expect(find.text('Guardar sesión y usar biometría'), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    await _tap(tester, _unlock);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(device.calls, 1);
    expect((await SharedPreferences.getInstance()).getKeys(), {_marker});

    final reopened = await _mount(tester, device, server);
    expect(find.text('Entrar con biometría'), findsOneWidget);
    expect(reopened.requests, isEmpty);
    await _tap(tester, _unlock);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(reopened.requests.where((r) => r.path == '/api/auth/refresh'),
        hasLength(1));
    expect(
        reopened.requests.where((r) => r.path == '/api/auth/login'), isEmpty);
    final rotated = await const FlutterSecureStorage().read(key: _storeKey);
    expect(rotated, contains('refresh-2'));
    expect(rotated, contains('csrf-2'));

    await _mount(tester, device, server);
    await _tap(tester, _unlock);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(server.refreshes, 2);
    final state = ProviderScope.containerOf(
      tester.element(find.byType(NavigationBar)),
    ).read(authControllerProvider);
    expect(state.profile?.clientId, company);
    expect(state.profile?.id, userId);
    expect(state.profile?.role, 'TEAM_LEADER');
  });

  testWidgets(
      'Cancelar el sensor al iniciar conserva la opción de contraseña y 2FA',
      (tester) async {
    final server = AppServer(mfa: true);
    final device = TestBiometrics();
    await _mount(tester, device, server);
    await _signIn(tester);
    await _verifyMfa(tester);
    await _tap(tester, _unlock);

    device.result = BiometricResult.rejected;
    final reopened = await _mount(tester, device, server);
    await _tap(tester, _unlock);
    expect(find.textContaining('No se completó'), findsOneWidget);
    expect(reopened.requests, isEmpty);
    await _tap(tester, _password);
    expect(find.byKey(_login), findsOneWidget);
    await _signIn(tester);
    expect(find.byKey(const Key('mfa_code')), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets(
      'Aunque el sensor apruebe, una sesión revocada obliga a iniciar de nuevo',
      (tester) async {
    final server = AppServer();
    final device = TestBiometrics();
    await _mount(tester, device, server);
    await _signIn(tester);
    await _tap(tester, _unlock);
    server.revoked = true;

    await _mount(tester, device, server);
    await _tap(tester, _unlock);
    expect(find.byKey(_login), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    expect(await const FlutterSecureStorage().read(key: _storeKey), isNull);
    expect(
        (await SharedPreferences.getInstance()).containsKey(_marker), isFalse);
  });

  testWidgets(
      'El retorno del segundo plano bloquea las rutas privadas y verifica el perfil',
      (tester) async {
    final server = AppServer();
    final device = TestBiometrics();
    final adapter = await _mount(tester, device, server);
    await _signIn(tester);
    await _tap(tester, _unlock);

    final context = tester.element(find.byType(NavigationBar));
    unawaited(Navigator.of(context).push(MaterialPageRoute<void>(
      builder: (_) => const Scaffold(body: Text('Detalle privado')),
    )));
    await tester.pumpAndSettle();
    await _returnFromBackground(tester);
    expect(find.text('Detalle privado', skipOffstage: false), findsNothing);

    final pending = Completer<BiometricResult>();
    device.result = pending.future;
    await tester.tap(find.byKey(_unlock));
    await tester.pump();
    await _returnFromBackground(tester);
    final before =
        adapter.requests.where((r) => r.path == '/api/auth/me').length;
    pending.complete(BiometricResult.verified);
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsNothing);
    expect(adapter.requests.where((r) => r.path == '/api/auth/me'),
        hasLength(before));

    device.result = BiometricResult.verified;
    await _tap(tester, _unlock);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(adapter.requests.where((r) => r.path == '/api/auth/me'),
        hasLength(before + 1));
  });

  testWidgets(
      'Cerrar sesión quita el acceso guardado y Ahora no permite continuar',
      (tester) async {
    final server = AppServer();
    final device = TestBiometrics();
    await _mount(tester, device, server);
    await _signIn(tester);
    await _tap(tester, _unlock);
    await tester.tap(find.byTooltip('Ajustes'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Cerrar sesión'));
    await tester.pumpAndSettle();
    expect(await const FlutterSecureStorage().read(key: _storeKey), isNull);

    server.revoked = false;
    await _mount(tester, device, server);
    expect(find.byKey(_login), findsOneWidget);
    await _signIn(tester);
    await _tap(tester, _password);
    expect(find.byType(NavigationBar), findsOneWidget);
    await _returnFromBackground(tester);
    expect(find.byKey(_unlock), findsNothing);
    expect(await const FlutterSecureStorage().read(key: _storeKey), isNull);
  });

  testWidgets('Android sin biometría registrada conserva el acceso habitual',
      (tester) async {
    final device = TestBiometrics(enrolled: false);
    await _mount(tester, device, AppServer());
    await _signIn(tester);
    expect(find.byKey(_unlock), findsNothing);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(device.calls, 0);
  });

  testWidgets('Una cookie vencida vuelve a contraseña sin enviarla al servidor',
      (tester) async {
    SharedPreferences.setMockInitialValues({_marker: true});
    const expires = 'Expires=Mon, 01 Jan 2024 00:00:00 GMT';
    FlutterSecureStorage.setMockInitialValues({
      _storeKey: jsonEncode({
        'refresh_token':
            'refresh_token=expired; $expires; Path=/api/auth; HttpOnly',
        'csrf_token': 'csrf_token=expired; $expires; Path=/',
      }),
    });
    final adapter = await _mount(tester, TestBiometrics(), AppServer());
    await _tap(tester, _unlock);
    expect(find.byKey(_login), findsOneWidget);
    expect(find.textContaining('sesión guardada dejó de estar disponible'),
        findsOneWidget);
    expect(adapter.requests, isEmpty);
    expect(await const FlutterSecureStorage().read(key: _storeKey), isNull);
  });

  testWidgets('Una caída temporal permite reintentar o usar contraseña',
      (tester) async {
    final server = AppServer();
    final device = TestBiometrics();
    await _mount(tester, device, server);
    await _signIn(tester);
    await _tap(tester, _unlock);

    server.offline = true;
    await _mount(tester, device, server);
    await _tap(tester, _unlock);
    expect(find.byKey(_password), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    server.offline = false;
    await _tap(tester, _unlock);
    expect(find.byType(NavigationBar), findsOneWidget);
  });
}
