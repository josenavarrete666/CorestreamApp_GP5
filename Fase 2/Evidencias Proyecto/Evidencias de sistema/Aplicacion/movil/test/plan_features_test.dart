import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/api_error.dart';
import 'package:corestream_mobile/data/api_repository.dart';
import 'package:corestream_mobile/data/demo_repository.dart';
import 'package:corestream_mobile/main.dart';
import 'package:corestream_mobile/models/api_models.dart';
import 'package:corestream_mobile/models/session_state.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/services/api_auth_service.dart';
import 'package:corestream_mobile/services/auth_notifier.dart';
import 'package:corestream_mobile/services/file_download.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

const company = '52b670d3-f0e6-4554-95f5-5b476c80b175';
Map<String, Object?> planned(List<String> features, [String code = 'BASIC']) => {
  ...profile(), 'client_id': company, 'client': {'id': company, 'code': 'demo', 'name': 'Demo'},
  'plan': {'code': code, 'features': features},
};
ApiPlan plan(String code, List<String> features) => ApiPlan.fromJson({'code': code, 'features': features});

void main() {
  ApiClient transport(FakeAdapter adapter) => ApiClient('http://localhost:8001',
      dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform());

  test('perfil legacy no filtra; plan presente debe ser válido', () {
    expect(ApiProfile.fromJson(profile()).plan, isNull);
    final parsed = ApiProfile.fromJson(planned(['projects']));
    expect(parsed.plan!.features, {'projects'});
    expect(() => ApiProfile.fromJson({...planned([]), 'plan': null}), throwsA(isA<ApiError>()));
    expect(() => ApiProfile.fromJson({...planned([]), 'plan': {'code': 'OTRO', 'features': <String>[]}}), throwsA(isA<ApiError>()));
    expect(() => ApiProfile.fromJson({...planned([]), 'plan': {'code': 'BASIC', 'features': 'x'}}), throwsA(isA<ApiError>()));
  });

  test('sin la función, no se piden incidencias para componer pantallas', () async {
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) return response({...token(), 'client_id': company});
      if (r.path.endsWith('/me')) return response(planned(['projects']));
      return response(<Object>[]);
    });
    final client = transport(adapter);
    final repo = ApiRepository(client);
    addTearDown(() { repo.dispose(); client.dispose(); });
    final profile = await ApiAuthService(client).login('developer@example.com', 'password');
    repo.setSession(profile.user);
    expect(await repo.fetchIncidents(), isEmpty);
    expect(adapter.requests.any((r) => r.path.contains('/api/incidents')), false);
  });

  test('un 402 relee el plan una vez, sin renovar ni perder la sesión', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    var features = ['projects', 'incidents'];
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) return response({...token(), 'client_id': company});
      if (r.path.endsWith('/me')) return response(planned(features));
      if (r.path.endsWith('/refresh')) return response({'detail': 'sin sesión'}, 401);
      return response({'detail': 'no incluido', 'code': 'FEATURE_NOT_IN_PLAN', 'feature': 'incidents'}, 402);
    });
    final client = transport(adapter);
    final repo = ApiRepository(client);
    final auth = AuthNotifier(repo, prefs, api: ApiAuthService(client));
    addTearDown(() { auth.dispose(); repo.dispose(); client.dispose(); });
    while (auth.state.phase == SessionPhase.restoring) { await Future<void>.delayed(const Duration(milliseconds: 5)); }
    await auth.login('developer@example.com', 'password');
    expect(auth.state.profile!.plan!.features, contains('incidents'));
    features = ['projects'];
    adapter.requests.clear();
    await expectLater(client.request('/api/incidents/'), throwsA(isA<ApiError>()
        .having((e) => e.status, 'status', 402).having((e) => e.code, 'code', 'FEATURE_NOT_IN_PLAN').having((e) => e.message, 'message', 'no incluido')));
    await Future<void>.delayed(const Duration(milliseconds: 50));
    expect(auth.state.phase, SessionPhase.authenticated);
    expect(auth.state.profile!.plan!.features, {'projects'});
    expect(client.hasFeature('incidents'), false);
    expect(adapter.requests.where((r) => r.path.endsWith('/refresh')), isEmpty);
    expect(adapter.requests.where((r) => r.path.endsWith('/me')).length, 1);
  });

  test('una descarga binaria (Excel) devuelve bytes y conserva el código de un 402', () async {
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    var allowed = true;
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) return response({...token(), 'client_id': company});
      if (r.path.endsWith('/me')) return response(planned(['projects', 'audit_export']));
      if (r.path.endsWith('/refresh')) return response({'detail': 'sin sesión'}, 401);
      if (!allowed) return response({'detail': 'no incluido', 'code': 'FEATURE_NOT_IN_PLAN', 'feature': 'audit_export'}, 402);
      return ResponseBody.fromBytes([0x50, 0x4b, 3, 4], 200, headers: {Headers.contentTypeHeader: [
        'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet']});
    });
    final client = transport(adapter);
    final repo = ApiRepository(client);
    final auth = AuthNotifier(repo, prefs, api: ApiAuthService(client));
    addTearDown(() { auth.dispose(); repo.dispose(); client.dispose(); });
    while (auth.state.phase == SessionPhase.restoring) { await Future<void>.delayed(const Duration(milliseconds: 5)); }
    await auth.login('admin@example.com', 'password');
    expect(await client.request('/api/audit/export?format=xlsx', bytes: true), [0x50, 0x4b, 3, 4]);
    allowed = false;
    await expectLater(client.request('/api/audit/export?format=xlsx', bytes: true), throwsA(isA<ApiError>()
        .having((e) => e.status, 'status', 402).having((e) => e.code, 'code', 'FEATURE_NOT_IN_PLAN')));
  });

  testWidgets('la pestaña sigue al plan aunque cambie con la app abierta', (tester) async {
    tester.view.physicalSize = const Size(1000, 1400);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final current = StateProvider<ApiPlan?>((_) => plan('BASIC', ['projects', 'team', 'notifications']));
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs),
      planProvider.overrideWith((ref) => ref.watch(current)),
    ]);
    addTearDown(container.dispose);
    (container.read(repositoryProvider) as DemoRepository).simulationEnabled = false;
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ana Torres'));
    await tester.pumpAndSettle();
    final tabs = find.descendant(of: find.byType(NavigationBar), matching: find.text('Incidencias'));
    expect(tabs, findsNothing);

    container.read(current.notifier).state = plan('PROFESSIONAL', ['projects', 'team', 'notifications', 'incidents']);
    await tester.pumpAndSettle();
    expect(tabs, findsOneWidget);
    await tester.tap(tabs);
    await tester.pumpAndSettle();
    expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 2);

    container.read(current.notifier).state = plan('BASIC', ['projects', 'team', 'notifications']);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    expect(tabs, findsNothing);
    expect(tester.widget<NavigationBar>(find.byType(NavigationBar)).selectedIndex, 0);

    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('settings_plan')), findsOneWidget);
    expect(find.text('Básico'), findsOneWidget);
    await container.read(authControllerProvider.notifier).logout();
    await tester.pumpAndSettle();
  });

  testWidgets('la empresa de la sesión se ve en el encabezado y en Ajustes', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final company = StateProvider<String?>((_) => 'Acme');
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs),
      companyNameProvider.overrideWith((ref) => ref.watch(company)),
    ]);
    addTearDown(container.dispose);
    (container.read(repositoryProvider) as DemoRepository).simulationEnabled = false;
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ana Torres'));
    await tester.pumpAndSettle();
    final header = find.byKey(const Key('header_company'));
    expect(find.descendant(of: header, matching: find.text('Acme')), findsOneWidget);
    expect(tester.takeException(), isNull);

    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pumpAndSettle();
    expect(find.text('Empresa: Acme'), findsOneWidget);
    Navigator.of(tester.element(find.byKey(const Key('settings_company')))).pop();
    await tester.pumpAndSettle();

    // Sin empresa (demo o legacy) no se muestra nada.
    container.read(company.notifier).state = null;
    await tester.pumpAndSettle();
    expect(header, findsNothing);
    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('settings_company')), findsNothing);
  });

  test('TRV-08: el plazo de retención es opcional y, si viene, válido', () {
    expect(plan('BASIC', ['projects']).auditRetentionDays, isNull);
    expect(ApiPlan.fromJson({'code': 'PROFESSIONAL', 'features': <String>[], 'audit_retention_days': 365}).auditRetentionDays, 365);
    for (final bad in [0, -1, '30', 1.5]) {
      expect(() => ApiPlan.fromJson({'code': 'BASIC', 'features': <String>[], 'audit_retention_days': bad}),
          throwsA(isA<ApiError>()));
    }
  });

  testWidgets('TRV-08: ADMIN ve la retención y la exportación solo con la función del plan', (tester) async {
    tester.view.physicalSize = const Size(1280, 1800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    ApiPlan withDays(String code, List<String> features, int days) =>
        ApiPlan.fromJson({'code': code, 'features': features, 'audit_retention_days': days});
    final current = StateProvider<ApiPlan?>((_) => withDays('BASIC', ['projects', 'team', 'notifications'], 30));
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs),
      planProvider.overrideWith((ref) => ref.watch(current)),
    ]);
    addTearDown(container.dispose);
    (container.read(repositoryProvider) as DemoRepository).simulationEnabled = false;
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ana Torres'));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('settings_audit_retention')), findsOneWidget);
    expect(find.text('30 días'), findsOneWidget);
    expect(find.byKey(const Key('settings_audit_export')), findsNothing);

    container.read(current.notifier).state =
        withDays('PROFESSIONAL', ['projects', 'team', 'notifications', 'audit_export'], 365);
    await tester.pumpAndSettle();
    expect(find.text('365 días'), findsOneWidget);
    expect(find.byKey(const Key('settings_audit_export')), findsOneWidget);
    // Fuera de la web no hay destino de descarga: se informa en vez de mostrar el botón.
    expect(find.byKey(const Key('settings_audit_export_button')), findsNothing);
    expect(find.byKey(const Key('settings_audit_export_csv_button')), findsNothing);
    expect(find.byKey(const Key('settings_audit_export_xlsx_button')), findsNothing);
    expect(find.text('La exportación se descarga desde la versión web.'), findsOneWidget);
  });

  testWidgets('TRV-08: en web el botón de exportar no comprime el título en un teléfono', (tester) async {
    tester.view.physicalSize = const Size(360, 800);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs),
      planProvider.overrideWithValue(ApiPlan.fromJson({'code': 'PROFESSIONAL',
          'features': ['projects', 'team', 'notifications', 'audit_export'], 'audit_retention_days': 365})),
      fileDownloadSupportedProvider.overrideWithValue(true),
    ]);
    addTearDown(container.dispose);
    (container.read(repositoryProvider) as DemoRepository).simulationEnabled = false;
    await tester.pumpWidget(UncontrolledProviderScope(container: container, child: const CoreStreamApp()));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Ana Torres'));
    await tester.pumpAndSettle();
    await tester.tap(find.byIcon(Icons.settings_outlined));
    await tester.pumpAndSettle();
    final button = find.byKey(const Key('settings_audit_export_button'));
    await tester.scrollUntilVisible(button, 200, scrollable: find.byType(Scrollable).last);
    await tester.pumpAndSettle();
    expect(tester.takeException(), isNull);
    final title = find.descendant(of: find.byKey(const Key('settings_audit_export')), matching: find.text('Exportar auditoría'));
    // Una sola línea: antes la fila le dejaba unos pocos píxeles y salía letra por letra.
    expect(tester.getSize(title).height, lessThan(24));
    expect(tester.getTopLeft(button).dy, greaterThan(tester.getBottomLeft(title).dy));
    expect(find.text('Descargar NDJSON'), findsNothing);
    await tester.tap(button);
    await tester.pumpAndSettle();
    expect(find.text('Descargar NDJSON'), findsOneWidget);
    expect(find.text('Descargar CSV'), findsOneWidget);
    expect(find.text('Descargar Excel'), findsOneWidget);
    expect(tester.takeException(), isNull);
  });
}
