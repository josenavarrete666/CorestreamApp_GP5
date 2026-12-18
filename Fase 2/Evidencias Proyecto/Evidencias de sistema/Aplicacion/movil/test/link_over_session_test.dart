import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/main.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

/// Un enlace de invitación o de nueva contraseña manda sobre la sesión abierta del navegador.
void main() {
  Future<(ProviderContainer, FakeAdapter)> mountSignedIn(WidgetTester tester) async {
    tester.view.physicalSize = const Size(900, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final platform = FakePlatform(csrf: null);
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) {
        platform.csrf = 'csrf';
        return response(token());
      }
      if (r.path.endsWith('/me')) return response(profile(role: 'ADMIN'));
      if (r.path.endsWith('/unread-count')) return response({'unread_count': 0, 'user_id': userId});
      if (r.path.endsWith('/logout')) return response({'message': 'Sesión cerrada'});
      if (r.path.endsWith('/accept') || r.path.endsWith('/confirm')) return response({'message': 'ok'}, 201);
      if (r.path.startsWith('/api/invitations/')) {
        return response({'email': 'nueva@example.com', 'role': 'DEVELOPER', 'company_name': 'Acme', 'expires_at': '2026-12-01T10:00:00Z', 'is_expired': false, 'is_used': false});
      }
      return response([]);
    });
    final client = ApiClient('http://localhost:8001', dio: Dio()..httpClientAdapter = adapter, platform: platform);
    addTearDown(client.dispose);
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs), apiModeProvider.overrideWithValue(true),
      apiClientProvider.overrideWithValue(client), apiWebsocketProvider.overrideWithValue(null),
    ]);
    addTearDown(container.dispose);
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('login_email')), 'developer@example.com');
    await tester.enterText(find.byKey(const Key('login_password')), 'password');
    await tester.tap(find.byKey(const Key('login_submit')));
    await tester.pumpAndSettle();
    expect(find.byType(NavigationBar), findsOneWidget);
    return (container, adapter);
  }

  testWidgets('con sesión abierta, la invitación se queda y avisa de la sesión', (tester) async {
    final (container, _) = await mountSignedIn(tester);
    container.read(inviteTokenProvider.notifier).state = 'tok';
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('invite_accept')), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
    expect(find.byKey(const Key('open_session_notice')), findsOneWidget);
    expect(find.textContaining('Developer real'), findsOneWidget);
    expect(find.text('Te invitaron a Acme como Desarrollador.'), findsOneWidget);
  });

  testWidgets('volver a mi sesión limpia el enlace y no cierra la sesión', (tester) async {
    final (container, adapter) = await mountSignedIn(tester);
    container.read(inviteTokenProvider.notifier).state = 'tok';
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('back_to_session')));
    await tester.pumpAndSettle();
    expect(container.read(inviteTokenProvider), null);
    expect(find.byType(NavigationBar), findsOneWidget);
    expect(adapter.requests.where((r) => r.path.endsWith('/logout')), isEmpty);
  });

  testWidgets('crear la cuenta y pulsar Ir a iniciar sesión cierra la sesión abierta', (tester) async {
    final (container, adapter) = await mountSignedIn(tester);
    container.read(inviteTokenProvider.notifier).state = 'tok';
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('invite_name')), 'Nueva Persona');
    await tester.enterText(find.byKey(const Key('invite_password')), 'ClaveNueva123!');
    await tester.enterText(find.byKey(const Key('invite_confirm')), 'ClaveNueva123!');
    await tester.tap(find.byKey(const Key('invite_accept')));
    await tester.pumpAndSettle();
    final accept = adapter.requests.singleWhere((r) => r.path.endsWith('/accept'));
    expect(accept.headers.containsKey('Authorization'), false);
    expect(find.byKey(const Key('open_session_notice')), findsNothing);
    await tester.tap(find.byKey(const Key('invite_to_login')));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.path.endsWith('/logout')), hasLength(1));
    expect(container.read(inviteTokenProvider), null);
    expect(find.byKey(const Key('login_email')), findsOneWidget);
    expect(find.byType(NavigationBar), findsNothing);
  });

  testWidgets('la nueva contraseña por enlace también manda sobre la sesión', (tester) async {
    final (container, adapter) = await mountSignedIn(tester);
    container.read(resetTokenProvider.notifier).state = 'tok-reset';
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('reset_submit')), findsOneWidget);
    expect(find.byKey(const Key('open_session_notice')), findsOneWidget);
    await tester.enterText(find.byKey(const Key('reset_password')), 'NuevaClave123!');
    await tester.enterText(find.byKey(const Key('reset_confirm')), 'NuevaClave123!');
    await tester.tap(find.byKey(const Key('reset_submit')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('reset_to_login')));
    await tester.pumpAndSettle();
    expect(adapter.requests.where((r) => r.path.endsWith('/logout')), hasLength(1));
    expect(container.read(resetTokenProvider), null);
    expect(find.byKey(const Key('login_email')), findsOneWidget);
  });
}
