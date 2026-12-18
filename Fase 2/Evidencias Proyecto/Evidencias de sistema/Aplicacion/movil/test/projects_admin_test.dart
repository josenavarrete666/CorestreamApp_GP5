import 'package:corestream_mobile/core/i18n.dart';
import 'package:corestream_mobile/core/theme.dart';
import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/api_repository.dart';
import 'package:corestream_mobile/models/api_models.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/ui/projects_screens.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

const _appA = '00000000-0000-0000-0000-0000000000a1';
const _appB = '00000000-0000-0000-0000-0000000000b2';
const _epic1 = '00000000-0000-0000-0000-0000000000e1';

Map<String, Object?> _app(String id, String name) => {
  'id': id, 'name': name, 'is_active': true, 'created_at': '2026-11-20T10:00:00Z',
  'epic_count': 0, 'pending_count': 0, 'delayed_count': 0, 'color': '#2A62D6',
};

Map<String, Object?> _epic(String id, String appId, String title) => {
  'id': id, 'application_id': appId, 'title': title, 'order_index': 0,
  'created_at': '2026-11-20T10:00:00Z', 'tickets': <Object?>[],
};

/// Servidor simulado con estado: un alta o una baja cambia lo que devuelven las listas.
class _Backend {
  final apps = <Map<String, Object?>>[];
  final epics = <String, List<Map<String, Object?>>>{};
  final missing = <String>{}; // proyectos que responden 404 al pedir sus épicas
  int? createStatus;
  int? deleteStatus;
}

void main() {
  List<RequestOptions> calls(FakeAdapter adapter) => adapter.requests.where((r) => !r.path.endsWith('/login')).toList();

  Future<FakeAdapter> mount(WidgetTester tester, _Backend backend, {String role = 'ADMIN'}) async {
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) return response(token());
      if (r.path == '/api/applications/' && r.method == 'GET') return response(backend.apps);
      if (r.path == '/api/applications/' && r.method == 'POST') {
        if (backend.createStatus != null) return response({'detail': 'Ya existe una aplicación con el nombre \'X\''}, backend.createStatus!);
        final data = r.data as Map;
        final created = _app('00000000-0000-0000-0000-0000000000c3', data['name'] as String);
        backend.apps.insert(0, created);
        return response(created, 201);
      }
      if (r.path.startsWith('/api/applications/') && r.method == 'DELETE') {
        if (backend.deleteStatus != null) return response({'detail': 'No se pudo eliminar'}, backend.deleteStatus!);
        final id = r.path.split('/').last;
        backend.apps.removeWhere((a) => a['id'] == id);
        return response(null, 204);
      }
      if (r.path.startsWith('/api/epics/by-app/')) {
        final id = r.path.split('/').last;
        if (backend.missing.contains(id)) return response({'detail': 'Recurso no encontrado'}, 404);
        return response(backend.epics[id] ?? <Object?>[]);
      }
      if (r.path == '/api/epics/' && r.method == 'POST') {
        final data = r.data as Map;
        final created = _epic('00000000-0000-0000-0000-0000000000d4', data['application_id'] as String, data['title'] as String);
        backend.epics.putIfAbsent(data['application_id'] as String, () => []).add(created);
        return response(created, 201);
      }
      if (r.path.startsWith('/api/epics/') && r.method == 'DELETE') {
        final id = r.path.split('/').last;
        for (final items in backend.epics.values) {
          items.removeWhere((item) => item['id'] == id);
        }
        return response(null, 204);
      }
      throw StateError('Ruta inesperada ${r.method} ${r.path}');
    });
    tester.view.physicalSize = const Size(900, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final client = ApiClient('http://localhost:8001', dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform());
    final repo = ApiRepository(client);
    final user = ApiProfile.fromJson(profile(role: role)).user;
    await tester.runAsync(() => client.login('admin@example.com', 'password'));
    repo.setSession(user);
    addTearDown(() async { await tester.pumpWidget(const SizedBox()); repo.dispose(); client.dispose(); });
    await tester.pumpWidget(ProviderScope(
      overrides: [
        apiModeProvider.overrideWithValue(true), repositoryProvider.overrideWithValue(repo),
        apiClientProvider.overrideWithValue(client), authProvider.overrideWithValue(user),
        stringsProvider.overrideWithValue(S.byCode('es')), prefsProvider.overrideWithValue(prefs),
      ],
      child: MaterialApp(theme: buildTheme(Brightness.light), home: const Scaffold(body: ProjectsScreen())),
    ));
    await tester.pumpAndSettle();
    return adapter;
  }

  testWidgets('con la empresa vacía, el ADMIN ve la acción y el motivo; el desarrollador no la ve', (tester) async {
    await mount(tester, _Backend());
    expect(find.byKey(const Key('project_new')), findsOneWidget);
    expect(find.byKey(const Key('projects_empty')), findsOneWidget);
    await tester.pumpWidget(const SizedBox());
    await mount(tester, _Backend(), role: 'DEVELOPER');
    expect(find.byKey(const Key('project_new')), findsNothing);
    expect(find.text('No hay aplicaciones disponibles.'), findsOneWidget);
  });

  testWidgets('el líder de equipo también puede crear proyectos', (tester) async {
    await mount(tester, _Backend(), role: 'TEAM_LEADER');
    expect(find.byKey(const Key('project_new')), findsOneWidget);
  });

  testWidgets('el administrador elimina solo la épica desde su menú contextual', (tester) async {
    final backend = _Backend()
      ..apps.add(_app(_appA, 'Portal QA'))
      ..epics[_appA] = [_epic(_epic1, _appA, 'Épica QA')];
    final adapter = await mount(tester, backend);
    await tester.tap(find.text('Portal QA'));
    await tester.pumpAndSettle();
    expect(find.text('Eliminar épica'), findsNothing);
    await tester.tap(find.byTooltip('Acciones de la épica'));
    await tester.pumpAndSettle();
    await tester.tap(find.text('Eliminar épica'));
    await tester.pumpAndSettle();
    expect(find.byType(AlertDialog), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'DELETE'), isEmpty);
    await tester.tap(find.text('Eliminar', findRichText: true));
    await tester.pumpAndSettle();
    expect(calls(adapter).singleWhere((r) => r.method == 'DELETE').path, '/api/epics/$_epic1');
    expect(find.text('Épica QA'), findsNothing);
    expect(find.text('Portal QA'), findsOneWidget);
  });

  testWidgets('crear un proyecto envía nombre y color sin empresa y refresca la lista', (tester) async {
    final backend = _Backend();
    final adapter = await mount(tester, backend);
    await tester.tap(find.byKey(const Key('project_new')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('project_create')));
    await tester.pumpAndSettle();
    expect(find.text('Campo obligatorio.'), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'POST'), isEmpty);

    await tester.enterText(find.byKey(const Key('project_name')), '  Portal Clientes ');
    await tester.tap(find.byKey(const Key('project_color_#1E9E5C')));
    await tester.pump();
    await tester.tap(find.byKey(const Key('project_create')));
    await tester.pumpAndSettle();
    final post = calls(adapter).singleWhere((r) => r.method == 'POST');
    expect(post.path, '/api/applications/');
    expect(post.data, {'name': 'Portal Clientes', 'color': '#1E9E5C'});
    expect(find.text('Proyecto creado.'), findsOneWidget);
    expect(find.text('Portal Clientes'), findsOneWidget);
    expect(find.byKey(const Key('projects_empty')), findsNothing);
  });

  testWidgets('un nombre repetido (409) se muestra en la hoja y no se reintenta', (tester) async {
    final backend = _Backend()..createStatus = 409;
    final adapter = await mount(tester, backend);
    await tester.tap(find.byKey(const Key('project_new')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('project_name')), 'Repetido');
    await tester.tap(find.byKey(const Key('project_create')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('project_error')), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'POST'), hasLength(1));
    expect(find.byKey(const Key('project_name')), findsOneWidget);
  });

  testWidgets('un proyecto borrado desde otra sesión no rompe la carga de la lista', (tester) async {
    final backend = _Backend()
      ..apps.addAll([_app(_appA, 'Sigue aquí'), _app(_appB, 'Ya no existe')])
      ..missing.add(_appB);
    await mount(tester, backend);
    expect(find.text('Sigue aquí'), findsOneWidget);
    expect(find.text('Ya no existe'), findsNothing);
  });

  testWidgets('en el tablero, el ADMIN crea una épica sin empresa y la ve en la lista', (tester) async {
    final backend = _Backend()..apps.add(_app(_appA, 'Portal'));
    final adapter = await mount(tester, backend);
    await tester.tap(find.text('Portal'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('epics_empty')), findsOneWidget);
    await tester.tap(find.byKey(const Key('epic_new')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('epic_title')), 'Autenticación');
    await tester.tap(find.byKey(const Key('epic_create')));
    await tester.pumpAndSettle();
    final post = calls(adapter).singleWhere((r) => r.method == 'POST');
    expect(post.path, '/api/epics/');
    expect(post.data, {'application_id': _appA, 'title': 'Autenticación'});
    expect(find.text('Autenticación'), findsOneWidget);
  });

  testWidgets('el líder crea épicas pero no ve eliminar proyecto', (tester) async {
    final backend = _Backend()..apps.add(_app(_appA, 'Portal'));
    await mount(tester, backend, role: 'TEAM_LEADER');
    await tester.tap(find.text('Portal'));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('epic_new')), findsOneWidget);
    expect(find.byKey(const Key('board_menu')), findsNothing);
  });

  testWidgets('eliminar exige escribir el nombre, avisa el alcance y cierra el tablero', (tester) async {
    final backend = _Backend()
      ..apps.add(_app(_appA, 'Portal'))
      ..epics[_appA] = [_epic(_epic1, _appA, 'Autenticación')];
    final adapter = await mount(tester, backend);
    await tester.tap(find.text('Portal'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('board_menu')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('board_delete')));
    await tester.pumpAndSettle();
    expect(find.textContaining('Épicas: 1. Tickets: 0 (0 pendientes)'), findsOneWidget);

    FilledButton button() => tester.widget<FilledButton>(find.descendant(
        of: find.byKey(const Key('delete_confirm')), matching: find.byType(FilledButton)).first);
    expect(button().onPressed, isNull);
    await tester.enterText(find.byKey(const Key('delete_confirm_name')), 'Portl');
    await tester.pump();
    expect(button().onPressed, isNull);
    await tester.enterText(find.byKey(const Key('delete_confirm_name')), 'Portal');
    await tester.pump();
    expect(button().onPressed, isNotNull);
    await tester.tap(find.byKey(const Key('delete_confirm')));
    await tester.pumpAndSettle();

    final deleted = calls(adapter).singleWhere((r) => r.method == 'DELETE');
    expect(deleted.path, '/api/applications/$_appA');
    expect(find.byKey(const Key('board_menu')), findsNothing);
    expect(find.text('Portal'), findsNothing);
    expect(find.byKey(const Key('project_new')), findsOneWidget);
  });

  testWidgets('si el borrado falla, el error queda en la hoja y el proyecto sigue', (tester) async {
    final backend = _Backend()
      ..apps.add(_app(_appA, 'Portal'))
      ..deleteStatus = 403;
    final adapter = await mount(tester, backend);
    await tester.tap(find.text('Portal'));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('board_menu')));
    await tester.pumpAndSettle();
    await tester.tap(find.byKey(const Key('board_delete')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('delete_confirm_name')), 'Portal');
    await tester.pump();
    await tester.tap(find.byKey(const Key('delete_confirm')));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('delete_error')), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'DELETE'), hasLength(1));
    expect(backend.apps, isNotEmpty);
  });
}
