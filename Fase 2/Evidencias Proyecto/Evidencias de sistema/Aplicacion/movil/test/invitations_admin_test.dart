import 'package:corestream_mobile/core/theme.dart';
import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/api_error.dart';
import 'package:corestream_mobile/data/repository.dart';
import 'package:corestream_mobile/models/invitation_models.dart';
import 'package:corestream_mobile/models/models.dart';
import 'package:corestream_mobile/providers.dart';
import 'package:corestream_mobile/ui/team_screen.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'api_test_support.dart';

const _admin = User(id: 'u-admin', fullName: 'Ana Admin', role: UserRole.admin);
const _leader = User(id: 'u-lead', fullName: 'Luis Líder', role: UserRole.groupLeader);
const _member = MemberLoad(
  user: User(id: 'u-test', fullName: 'Cuenta de prueba', email: 'prueba@example.com', role: UserRole.developer),
  activeTickets: 0, inProgress: 0, blocked: 0, doneLast7d: 0, openIncidents: 0,
);

Map<String, Object?> _pending({String id = 'inv-1', String email = 'pendiente@example.com', bool expired = false}) => {
  'id': id, 'email': email, 'role': 'DEVELOPER', 'created_at': '2026-11-20T10:00:00Z',
  'expires_at': '2026-11-27T10:00:00Z', 'is_expired': expired,
};

Map<String, Object?> _issued({bool emailSent = true, String email = 'nuevo@example.com'}) => {
  'id': 'inv-2', 'email': email, 'role': 'DEVELOPER', 'token': 'tok-secreto', 'expires_at': '2026-11-27T10:00:00Z',
  'email_sent': emailSent, 'invite_url': 'http://localhost:7358/#/invite/tok-secreto',
};

typedef _Handler = ResponseBody Function(RequestOptions);

void main() {
  List<RequestOptions> calls(FakeAdapter adapter) => adapter.requests.where((r) => !r.path.endsWith('/login')).toList();

  /// Sirve el login y delega el resto; `calls` excluye el login.
  Future<FakeAdapter> pumpTeam(WidgetTester tester, User user, _Handler handler, {
    List<MemberLoad> members = const [],
  }) async {
    final adapter = FakeAdapter((r) => r.path.endsWith('/login') ? response(token()) : handler(r));
    tester.view.physicalSize = const Size(900, 1600);
    tester.view.devicePixelRatio = 1;
    addTearDown(tester.view.reset);
    SharedPreferences.setMockInitialValues({});
    final prefs = await SharedPreferences.getInstance();
    final client = ApiClient('http://localhost:8001', dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform());
    addTearDown(client.dispose);
    await tester.runAsync(() => client.login('admin@example.com', 'password'));
    final container = ProviderContainer(overrides: [
      prefsProvider.overrideWithValue(prefs),
      apiClientProvider.overrideWithValue(client),
      apiModeProvider.overrideWithValue(true),
      authProvider.overrideWithValue(user),
      teamWorkloadProvider.overrideWith((ref) async => members),
    ]);
    addTearDown(container.dispose);
    container.read(apiRepositoryProvider).setSession(user);
    await tester.pumpWidget(UncontrolledProviderScope(
      container: container,
      child: MaterialApp(theme: buildTheme(Brightness.light), home: const Scaffold(body: TeamScreen())),
    ));
    await tester.pumpAndSettle();
    return adapter;
  }

  Future<void> openAndFill(WidgetTester tester, String email) async {
    await tester.tap(find.byKey(const Key('invite_open')));
    await tester.pumpAndSettle();
    await tester.enterText(find.byKey(const Key('invite_email')), email);
    await tester.tap(find.byKey(const Key('invite_send')));
    await tester.pumpAndSettle();
  }

  testWidgets('el ADMIN ve el botón y las invitaciones pendientes con su vencimiento', (tester) async {
    final adapter = await pumpTeam(tester, _admin,
        (r) => response([_pending(), _pending(id: 'inv-9', email: 'vieja@example.com', expired: true)]));
    expect(find.byKey(const Key('invite_open')), findsOneWidget);
    expect(find.text('pendiente@example.com'), findsOneWidget);
    expect(find.textContaining('Caducada'), findsOneWidget);
    expect(calls(adapter).single.path, '/api/invitations/pending');
  });

  testWidgets('el líder de equipo no ve invitar ni consulta pendientes', (tester) async {
    final adapter = await pumpTeam(tester, _leader, (r) => response([]), members: [_member]);
    expect(find.byKey(const Key('invite_open')), findsNothing);
    expect(find.text('Invitaciones pendientes'), findsNothing);
    expect(find.byTooltip('Acciones de la cuenta'), findsNothing);
    expect(calls(adapter), isEmpty);
  });

  testWidgets('la baja requiere confirmación y ofrece una nueva invitación con el mismo correo', (tester) async {
    final adapter = await pumpTeam(tester, _admin, (request) => request.method == 'DELETE'
        ? response(null, 204) : response([]), members: [_member]);
    Future<void> openConfirmation() async {
      await tester.tap(find.byTooltip('Acciones de la cuenta'));
      await tester.pumpAndSettle();
      await tester.tap(find.text('Eliminar cuenta'));
      await tester.pumpAndSettle();
    }

    await openConfirmation();
    expect(find.textContaining('prueba@example.com'), findsOneWidget);
    await tester.tap(find.text('Cancelar'));
    await tester.pumpAndSettle();
    expect(calls(adapter).where((r) => r.method == 'DELETE'), isEmpty);

    await openConfirmation();
    await tester.tap(find.widgetWithText(FilledButton, 'Eliminar cuenta'));
    await tester.pumpAndSettle();
    final request = calls(adapter).singleWhere((r) => r.method == 'DELETE');
    expect(request.path, '/api/users/u-test');
    expect(request.queryParameters, {'release_email': true});
    expect(find.text('Cuenta eliminada.'), findsOneWidget);
    await tester.tap(find.text('Volver a invitar'));
    await tester.pumpAndSettle();
    final email = tester.widget<TextFormField>(find.byKey(const Key('invite_email')));
    expect(email.controller!.text, 'prueba@example.com');
    expect(calls(adapter).where((r) => r.method == 'POST'), isEmpty);
  });

  testWidgets('cancelar una invitación pide confirmación y actualiza pendientes', (tester) async {
    var pending = true;
    final adapter = await pumpTeam(tester, _admin, (request) {
      if (request.method == 'DELETE') {
        pending = false;
        return response(null, 204);
      }
      return response(pending ? [_pending()] : []);
    });

    final cancel = find.byKey(const Key('invite_cancel_inv-1'));
    await tester.tap(cancel);
    await tester.pumpAndSettle();
    expect(find.textContaining('El enlace de pendiente@example.com'), findsOneWidget);
    await tester.tap(find.text('Volver'));
    await tester.pumpAndSettle();
    expect(calls(adapter).where((r) => r.method == 'DELETE'), isEmpty);
    expect(cancel, findsOneWidget);

    await tester.tap(cancel);
    await tester.pumpAndSettle();
    await tester.tap(find.widgetWithText(FilledButton, 'Cancelar invitación'));
    await tester.pumpAndSettle();
    expect(calls(adapter).singleWhere((r) => r.method == 'DELETE').path, '/api/invitations/inv-1');
    expect(find.text('Invitación cancelada.'), findsOneWidget);
    expect(find.byKey(const Key('invites_empty')), findsOneWidget);
  });

  testWidgets('sin invitaciones muestra el estado vacío con su causa', (tester) async {
    await pumpTeam(tester, _admin, (r) => response([]));
    expect(find.byKey(const Key('invites_empty')), findsOneWidget);
  });

  testWidgets('invitar valida el correo y envía solo correo y rol, sin empresa', (tester) async {
    final adapter = await pumpTeam(tester, _admin, (r) => r.method == 'POST' ? response(_issued(), 201) : response([]));
    await openAndFill(tester, 'no-es-correo');
    expect(find.text('Introduce un correo válido.'), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'POST'), isEmpty);

    await tester.enterText(find.byKey(const Key('invite_email')), '  Nuevo@Example.com ');
    await tester.tap(find.byKey(const Key('invite_send')));
    await tester.pumpAndSettle();
    final post = calls(adapter).singleWhere((r) => r.method == 'POST');
    expect(post.path, '/api/invitations/');
    expect(post.data, {'email': 'nuevo@example.com', 'role': 'DEVELOPER'});
    expect(find.textContaining('Invitación enviada a nuevo@example.com'), findsOneWidget);
    expect(find.byKey(const Key('invitation_link')), findsNothing);
  });

  testWidgets('si el correo no salió muestra el enlace una sola vez, con aviso honesto', (tester) async {
    await pumpTeam(tester, _admin, (r) => r.method == 'POST' ? response(_issued(emailSent: false), 201) : response([]));
    await openAndFill(tester, 'nuevo@example.com');
    expect(find.textContaining('el correo no pudo enviarse'), findsOneWidget);
    expect(find.text('http://localhost:7358/#/invite/tok-secreto'), findsOneWidget);
    await tester.tap(find.byKey(const Key('invite_close')));
    await tester.pumpAndSettle();
    expect(find.text('http://localhost:7358/#/invite/tok-secreto'), findsNothing);
  });

  testWidgets('un 409 se muestra en la hoja y no se reintenta', (tester) async {
    final adapter = await pumpTeam(tester, _admin, (r) => r.method == 'POST'
        ? response({'detail': 'Ya existe una cuenta con ese correo'}, 409)
        : response([]));
    await openAndFill(tester, 'existe@example.com');
    expect(find.text('Ya existe una cuenta con ese correo'), findsOneWidget);
    expect(calls(adapter).where((r) => r.method == 'POST'), hasLength(1));
  });

  testWidgets('reenviar pide un enlace nuevo y avisa del correo', (tester) async {
    final adapter = await pumpTeam(tester, _admin,
        (r) => r.method == 'POST' ? response(_issued(email: 'pendiente@example.com'), 200) : response([_pending()]));
    await tester.tap(find.byKey(const Key('invite_resend_inv-1')));
    await tester.pumpAndSettle();
    final post = calls(adapter).singleWhere((r) => r.method == 'POST');
    expect(post.path, '/api/invitations/inv-1/resend');
    expect(find.textContaining('Invitación reenviada a pendiente@example.com'), findsOneWidget);
  });

  test('el modelo rechaza una respuesta sin invite_url', () {
    final bad = {..._issued()}..remove('invite_url');
    expect(() => IssuedInvitation.fromJson(bad), throwsA(isA<ApiError>()));
    expect(IssuedInvitation.fromJson(_issued()).inviteUrl, 'http://localhost:7358/#/invite/tok-secreto');
  });
}
