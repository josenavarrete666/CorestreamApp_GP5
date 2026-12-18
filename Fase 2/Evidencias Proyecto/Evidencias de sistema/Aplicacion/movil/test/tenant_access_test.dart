import 'package:corestream_mobile/core/config.dart';
import 'package:corestream_mobile/core/theme.dart';
import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/api_error.dart';
import 'package:corestream_mobile/data/demo_repository.dart';
import 'package:corestream_mobile/main.dart';
import 'package:corestream_mobile/models/session_state.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/ui/forgot_password_sheet.dart';
import 'package:corestream_mobile/ui/tenant_access_screens.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

const company = '52b670d3-f0e6-4554-95f5-5b476c80b175';

void main() {
  ApiClient transport(FakeAdapter adapter) => ApiClient('http://localhost:8001',
      dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform());

  test('CLIENT_SUSPENDED avisa una vez, no renueva ni pierde la sesión como CSRF', () async {
    final adapter = FakeAdapter((r) => r.path.endsWith('/login')
        ? response({...token(), 'client_id': company})
        : response({'detail': 'La empresa está suspendida', 'code': 'CLIENT_SUSPENDED'}, 403));
    final client = transport(adapter);
    addTearDown(client.dispose);
    var suspended = 0, lost = 0;
    client.onClientSuspended = () => suspended++;
    client.onSessionLost = (_) => lost++;
    await client.login('developer@example.com', 'password');
    await expectLater(client.request('/api/tickets/'), throwsA(isA<ApiError>()));
    expect(suspended, 1);
    expect(lost, 0);
    expect(adapter.requests.where((r) => r.path.endsWith('/refresh')), isEmpty);
  });

  Future<ProviderContainer> pumpWith(WidgetTester tester, Widget widget, FakeAdapter adapter) async {
    tester.view.physicalSize = const Size(1000, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final client = transport(adapter);
    addTearDown(client.dispose);
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs), apiClientProvider.overrideWithValue(client),
      apiModeProvider.overrideWithValue(true), inviteTokenProvider.overrideWith((ref) => 'tok'),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: MaterialApp(theme: buildTheme(Brightness.light), home: widget)));
    await tester.pumpAndSettle();
    return container;
  }

  testWidgets('invitación válida crea la cuenta sin enviar empresa y vuelve al login', (tester) async {
    final adapter = FakeAdapter((r) => r.path.endsWith('/accept')
        ? response({'message': 'ok'}, 201)
        : response({'email': 'admin@example.com', 'role': 'ADMIN', 'expires_at': '2026-11-16T01:00:00Z', 'is_expired': false, 'is_used': false, 'company_name': 'Acme Chile'}));
    final container = await pumpWith(tester, const InviteAcceptScreen(token: 'tok'), adapter);
    expect(find.text('Te invitaron a Acme Chile como Administrador.'), findsOneWidget);
    expect(find.text('admin@example.com'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('invite_name')), 'Primer Admin');
    await tester.enterText(find.byKey(const Key('invite_password')), 'SyntheticPass123!');
    await tester.enterText(find.byKey(const Key('invite_confirm')), 'SyntheticPass123!');
    await tester.tap(find.byKey(const Key('invite_accept')));
    await tester.pumpAndSettle();
    final accept = adapter.requests.last;
    expect(accept.data, {'full_name': 'Primer Admin', 'password': 'SyntheticPass123!'});
    expect(accept.headers.containsKey('Authorization'), false);
    await tester.tap(find.byKey(const Key('invite_to_login')));
    await tester.pumpAndSettle();
    expect(container.read(inviteTokenProvider), null);
  });

  testWidgets('invitación usada o inexistente no ofrece formulario', (tester) async {
    final adapter = FakeAdapter((r) => response({'detail': 'Recurso no encontrado'}, 404));
    await pumpWith(tester, const InviteAcceptScreen(token: 'tok'), adapter);
    expect(find.text('Recurso no encontrado'), findsOneWidget);
    expect(find.byKey(const Key('invite_accept')), findsNothing);
  });

  testWidgets('fallo al aceptar queda visible y no se repite solo', (tester) async {
    final adapter = FakeAdapter((r) => r.path.endsWith('/accept')
        ? response({'detail': 'Error interno del servidor'}, 500)
        : response({'email': 'admin@example.com', 'role': 'ADMIN', 'expires_at': '2026-11-16T01:00:00Z', 'is_expired': false, 'is_used': false}));
    await pumpWith(tester, const InviteAcceptScreen(token: 'tok'), adapter);
    await tester.enterText(find.byKey(const Key('invite_name')), 'Primer Admin');
    await tester.enterText(find.byKey(const Key('invite_password')), 'SyntheticPass123!');
    await tester.enterText(find.byKey(const Key('invite_confirm')), 'SyntheticPass123!');
    await tester.tap(find.byKey(const Key('invite_accept')));
    await tester.pumpAndSettle();
    expect(find.text('Error interno del servidor'), findsOneWidget);
    expect(adapter.requests.where((r) => r.path.endsWith('/accept')).length, 1);
  });

  testWidgets('conflicto de vinculación push se muestra y se puede descartar', (tester) async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [prefsProvider.overrideWithValue(prefs)]);
    addTearDown(container.dispose);
    (container.read(repositoryProvider) as DemoRepository).simulationEnabled = false;
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ana Torres'));
    await tester.pumpAndSettle();
    container.read(pushBindingIssueProvider.notifier).state = 'El dispositivo sigue vinculado a otra sesión';
    await tester.pump();
    expect(tester.takeException(), isNull);
    expect(find.textContaining('Notificaciones no disponibles'), findsOneWidget);
    expect(find.textContaining('vinculado a otra sesión'), findsOneWidget);
    await tester.tap(find.byKey(const Key('push_binding_dismiss')));
    await tester.pump();
    expect(find.textContaining('Notificaciones no disponibles'), findsNothing);
    await container.read(authControllerProvider.notifier).logout();
    await tester.pumpAndSettle();
  });

  testWidgets('aceptar exige contraseña fuerte y confirmación antes de llamar al servidor', (tester) async {
    final adapter = FakeAdapter((r) => response({'email': 'admin@example.com', 'role': 'DEVELOPER', 'expires_at': '2026-11-16T01:00:00Z', 'is_expired': false, 'is_used': false}));
    await pumpWith(tester, const InviteAcceptScreen(token: 'tok'), adapter);
    expect(find.text('Te invitaron a CoreStream como Desarrollador.'), findsOneWidget);
    await tester.enterText(find.byKey(const Key('invite_name')), 'Nuevo Usuario');
    await tester.enterText(find.byKey(const Key('invite_password')), 'sinmayuscula1!');
    await tester.enterText(find.byKey(const Key('invite_confirm')), 'otra');
    await tester.tap(find.byKey(const Key('invite_accept')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Incluye mayúscula'), findsOneWidget);
    expect(find.text('Las contraseñas no coinciden.'), findsOneWidget);
    expect(adapter.requests.where((r) => r.path.endsWith('/accept')), isEmpty);
  });

  testWidgets('invitación caducada muestra el motivo y permite volver', (tester) async {
    final adapter = FakeAdapter((r) => response({'email': 'a@example.com', 'role': 'ADMIN', 'expires_at': '2026-11-01T01:00:00Z', 'is_expired': true, 'is_used': false}));
    await pumpWith(tester, const InviteAcceptScreen(token: 'tok'), adapter);
    expect(find.text('Esta invitación ya no está disponible.'), findsOneWidget);
    expect(find.byKey(const Key('invite_accept')), findsNothing);
  });

  testWidgets('restablecer contraseña envía token y contraseña nueva, sin sesión', (tester) async {
    final adapter = FakeAdapter((r) => response({'message': 'ok'}));
    final container = await pumpWith(tester, const PasswordResetScreen(token: 'tok-reset'), adapter);
    container.read(resetTokenProvider.notifier).state = 'tok-reset';
    await tester.enterText(find.byKey(const Key('reset_password')), 'NuevaClave123!');
    await tester.enterText(find.byKey(const Key('reset_confirm')), 'NuevaClave123!');
    await tester.tap(find.byKey(const Key('reset_submit')));
    await tester.pumpAndSettle();
    final call = adapter.requests.singleWhere((r) => r.path.contains('password-reset'));
    expect(call.path, '/api/auth/password-reset/confirm');
    expect(call.data, {'token': 'tok-reset', 'new_password': 'NuevaClave123!'});
    expect(call.headers.containsKey('Authorization'), false);
    await tester.tap(find.byKey(const Key('reset_to_login')));
    await tester.pumpAndSettle();
    expect(container.read(resetTokenProvider), null);
  });

  testWidgets('restablecer muestra el error del servidor y no se repite solo', (tester) async {
    final adapter = FakeAdapter((r) => response({'detail': 'El enlace de restablecimiento no es válido o expiró'}, 400));
    await pumpWith(tester, const PasswordResetScreen(token: 'tok-viejo'), adapter);
    await tester.enterText(find.byKey(const Key('reset_password')), 'NuevaClave123!');
    await tester.enterText(find.byKey(const Key('reset_confirm')), 'NuevaClave123!');
    await tester.tap(find.byKey(const Key('reset_submit')));
    await tester.pumpAndSettle();
    expect(find.text('El enlace de restablecimiento no es válido o expiró'), findsOneWidget);
    expect(adapter.requests.where((r) => r.path.contains('password-reset')), hasLength(1));
  });

  testWidgets('olvidé mi contraseña pide el enlace con el correo y no revela si existe', (tester) async {
    final adapter = FakeAdapter((r) => response({'message': 'ok'}));
    await pumpWith(tester, Scaffold(body: Builder(builder: (context) =>
        TextButton(onPressed: () => showForgotPasswordSheet(context), child: const Text('abrir')))), adapter);
    await tester.tap(find.text('abrir'));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('forgot_email')), 'Usuario@Example.com');
    await tester.tap(find.byKey(const Key('forgot_send')));
    await tester.pumpAndSettle();
    final call = adapter.requests.single;
    expect(call.path, '/api/auth/password-reset/request');
    expect(call.data, {'email': 'usuario@example.com'});
    expect(find.byKey(const Key('forgot_done')), findsOneWidget);
  });

  test('linkToken lee el token del fragmento solo con el prefijo exacto', () {
    expect(linkToken('/invite/abc', '/invite/'), 'abc');
    expect(linkToken('/reset-password/xyz', '/reset-password/'), 'xyz');
    expect(linkToken('/invite/', '/invite/'), null);
    expect(linkToken('/otra/abc', '/invite/'), null);
    expect(linkToken('', '/invite/'), null);
  });

  test('fase de suspensión no es busy: permite salir', () {
    expect(const SessionState(SessionPhase.clientSuspended).busy, false);
    expect(AppConfig.validateOrigin('http://localhost:8001'), 'http://localhost:8001');
  });
}
