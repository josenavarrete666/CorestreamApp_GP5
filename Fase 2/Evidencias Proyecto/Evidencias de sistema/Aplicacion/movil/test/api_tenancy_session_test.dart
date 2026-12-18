import 'dart:async';

import 'package:corestream_mobile/data/api_client.dart';
import 'package:corestream_mobile/data/api_error.dart';
import 'package:corestream_mobile/models/api_models.dart';
import 'package:corestream_mobile/services/api_auth_service.dart';
import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';

import 'api_test_support.dart';

const companyA = '52b670d3-f0e6-4554-95f5-5b476c80b175';
const companyB = '1a30e9c6-7e9e-4213-b2a8-c521cb3e3fc3';

Map<String, Object?> companyToken(String company, [String access = 'company-access']) => {
  ...token(access), 'client_id': company,
};
Map<String, Object?> companyProfile(String company) => {
  ...profile(), 'id': company == companyA ? userId : 'a040ea70-9468-4789-9345-808386f26891',
  'client_id': company, 'client': {'id': company, 'code': 'company-test', 'name': 'Synthetic company'},
};

ApiClient transport(FakeAdapter adapter) => ApiClient('http://localhost:8001',
    dio: Dio()..httpClientAdapter = adapter, platform: FakePlatform());

void main() {
  test('login, perfil y refresh conservan empresa en memoria sin seleccionarla en solicitudes', () async {
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login') || r.path.endsWith('/refresh')) return response(companyToken(companyA));
      return response(companyProfile(companyA));
    });
    final client = transport(adapter);
    addTearDown(client.dispose);
    final profile = await ApiAuthService(client).login('developer@example.com', 'password');
    expect(profile.clientId, companyA);
    expect(profile.client?.id, companyA);
    expect(client.clientId, companyA);
    await client.refresh();
    expect(client.clientId, companyA);
    expect(adapter.requests.any((r) => r.headers.keys.any((key) => key.toLowerCase().contains('client-id'))), false);
    expect(adapter.requests.first.data, {'email': 'developer@example.com', 'password': 'password'});
  });

  test('perfil de otra empresa se rechaza y no deja una sesión utilizable', () async {
    final adapter = FakeAdapter((r) => r.path.endsWith('/login')
        ? response(companyToken(companyA)) : response(companyProfile(companyB)));
    final client = transport(adapter);
    addTearDown(client.dispose);
    ApiError? lost;
    client.onSessionLost = (error) => lost = error;
    await expectLater(ApiAuthService(client).login('developer@example.com', 'password'),
        throwsA(isA<ApiError>().having((e) => e.kind, 'kind', ApiErrorKind.contract)));
    expect(lost?.kind, ApiErrorKind.contract);
    expect(client.clientId, null);
    await expectLater(client.request('/api/applications/'), throwsA(isA<ApiError>()));
    expect(adapter.requests.length, 2);
  });

  for (final next in [companyB, null]) {
    test('refresh no puede cambiar ni perder el contexto empresarial ($next)', () async {
      final adapter = FakeAdapter((r) => r.path.endsWith('/login')
          ? response(companyToken(companyA, 'old-a'))
          : response(next == null ? token('unbound') : companyToken(next, 'other-company')));
      final client = transport(adapter);
      addTearDown(client.dispose);
      await client.login('developer@example.com', 'password');
      await expectLater(client.refresh(), throwsA(isA<ApiError>().having((e) => e.kind, 'kind', ApiErrorKind.contract)));
      expect(client.clientId, null);
      await expectLater(client.request('/api/applications/'), throwsA(isA<ApiError>()));
      expect(adapter.requests.length, 2);
    });
  }

  test('metadatos empresariales parciales, nulos o incoherentes no caen a legacy', () {
    for (final value in [null, 'bad-uuid', '00000000-0000-0000-0000-000000000000']) {
      expect(() => ApiToken.fromJson({...token(), 'client_id': value}), throwsA(isA<ApiError>()));
    }
    expect(() => ApiProfile.fromJson({...profile(), 'client_id': companyA}), throwsA(isA<ApiError>()));
    expect(() => ApiProfile.fromJson({...companyProfile(companyA), 'client_id': companyB}), throwsA(isA<ApiError>()));
    expect(() => ApiProfile.fromJson({...profile(), 'client': null}), throwsA(isA<ApiError>()));
  });

  test('restore establece la empresa desde refresh y contrasta el perfil', () async {
    final client = transport(FakeAdapter((r) => r.path.endsWith('/refresh')
        ? response(companyToken(companyB)) : response(companyProfile(companyB))));
    addTearDown(client.dispose);
    expect((await ApiAuthService(client).restore()).clientId, companyB);
    expect(client.clientId, companyB);
    client.abandonSession();
    expect(client.clientId, null);
  });

  test('refresh tardío de A no sustituye ni invalida una sesión nueva B', () async {
    final started = Completer<void>();
    final release = Completer<void>();
    var logins = 0;
    final client = transport(FakeAdapter((r) async {
      if (r.path.endsWith('/login')) return response(companyToken(++logins == 1 ? companyA : companyB));
      if (r.path.endsWith('/refresh')) { started.complete(); await release.future; return response(companyToken(companyA)); }
      return response(companyProfile(companyB));
    }));
    addTearDown(client.dispose);
    var lost = false;
    client.onSessionLost = (_) => lost = true;
    await client.login('a@example.com', 'password');
    final old = client.refresh();
    final assertion = expectLater(old, throwsA(isA<ApiError>().having((e) => e.kind, 'kind', ApiErrorKind.superseded)));
    await started.future;
    await client.login('b@example.com', 'password');
    release.complete();
    await assertion;
    expect(client.clientId, companyB);
    expect((await ApiAuthService(client).profile()).clientId, companyB);
    expect(lost, false);
  });

  test('perfil tardío A no invalida ni contamina una sesión B', () async {
    final started = Completer<void>();
    final release = Completer<void>();
    var logins = 0;
    final client = transport(FakeAdapter((r) async {
      if (r.path.endsWith('/login')) return response(companyToken(++logins == 1 ? companyA : companyB));
      started.complete(); await release.future;
      return response(companyProfile(companyA));
    }));
    addTearDown(client.dispose);
    var lost = false;
    client.onSessionLost = (_) => lost = true;
    final old = ApiAuthService(client).login('a@example.com', 'password');
    final assertion = expectLater(old, throwsA(isA<ApiError>().having((e) => e.kind, 'kind', ApiErrorKind.superseded)));
    await started.future;
    await client.login('b@example.com', 'password');
    release.complete();
    await assertion;
    expect(client.clientId, companyB);
    expect(lost, false);
  });

  test('CLIENT_SUSPENDED en refresh conserva el bloqueo de negocio y no se trata como CSRF', () async {
    final adapter = FakeAdapter((r) {
      if (r.path.endsWith('/login')) return response(companyToken(companyA));
      if (r.path.endsWith('/refresh')) return response({'detail': 'La empresa está suspendida', 'code': 'CLIENT_SUSPENDED'}, 403);
      return response({'detail': 'Expired'}, 401);
    });
    final client = transport(adapter);
    addTearDown(client.dispose);
    var lost = false;
    client.onSessionLost = (_) => lost = true;
    await client.login('developer@example.com', 'password');
    await expectLater(client.request('/api/applications/'),
        throwsA(isA<ApiError>().having((e) => e.code, 'code', 'CLIENT_SUSPENDED')));
    expect(lost, false);
    expect(client.clientId, companyA);
    expect(adapter.requests.where((r) => r.path == '/api/applications/').length, 1);
    expect(adapter.requests.where((r) => r.path.endsWith('/refresh')).length, 1);
  });
}
