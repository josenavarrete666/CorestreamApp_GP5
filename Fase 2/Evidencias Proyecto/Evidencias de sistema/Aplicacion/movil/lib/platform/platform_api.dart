import 'package:dio/dio.dart';

import '../core/config.dart';
import '../data/api_error.dart';
import '../data/http_platform.dart';
import '../data/http_platform_interface.dart';
import 'platform_cookie_stub.dart' if (dart.library.js_interop) 'platform_cookie_web.dart' as cookie;

class PlatformProfile {
  PlatformProfile.fromJson(Map<String, dynamic> json)
      : id = _text(json, 'id'), email = _text(json, 'email'), fullName = _text(json, 'full_name');
  final String id, email, fullName;
}

class PlatformCompany {
  PlatformCompany.fromJson(Map<String, dynamic> json)
      : id = _text(json, 'id'), code = _text(json, 'code'), name = _text(json, 'name'),
        status = _oneOf(json, 'status', const {'ACTIVE', 'SUSPENDED'}),
        plan = _oneOf(json, 'plan', const {'BASIC', 'PROFESSIONAL'}),
        onboarding = _oneOf(json, 'onboarding_status', const {'pending', 'ready'});
  final String id, code, name, status, plan, onboarding;
  bool get active => status == 'ACTIVE';
  bool get pending => onboarding == 'pending';
}

class PlatformCompanyPage {
  PlatformCompanyPage(this.items, this.total);
  final List<PlatformCompany> items;
  final int total;
}

/// El enlace solo existe en esta respuesta; no se conserva ni se vuelve a consultar.
class IssuedInvitation {
  IssuedInvitation.fromJson(Map<String, dynamic> json)
      : company = PlatformCompany.fromJson(_map(json, 'client')),
        invitePath = _text(_map(json, 'invitation'), 'invite_path'),
        expiresAt = _text(_map(json, 'invitation'), 'expires_at'),
        emailSent = _map(json, 'invitation')['email_sent'] == true;
  final PlatformCompany company;
  final String invitePath, expiresAt;
  final bool emailSent;
}

Never _invalid(String field) => throw ApiError(ApiErrorKind.contract, 'Respuesta inválida del servidor ($field).');
String _text(Map<String, dynamic> json, String key) {
  final value = json[key];
  return value is String && value.isNotEmpty ? value : _invalid(key);
}
String _oneOf(Map<String, dynamic> json, String key, Set<String> allowed) {
  final value = _text(json, key);
  return allowed.contains(value) ? value : _invalid(key);
}
Map<String, dynamic> _map(Map<String, dynamic> json, String key) {
  final value = json[key];
  return value is Map<String, dynamic> ? value : _invalid(key);
}

/// Sesión de plataforma: access en memoria, cookie y CSRF propios, sin empresa.
class PlatformApi {
  PlatformApi(String origin, {Dio? dio, HttpPlatform? platform, String? Function(Uri)? csrf})
      : origin = Uri.parse(AppConfig.validateOrigin(origin)), dio = dio ?? Dio(),
        _csrf = csrf ?? cookie.readPlatformCsrf {
    this.dio.options = BaseOptions(baseUrl: this.origin.origin,
        connectTimeout: const Duration(seconds: 10), receiveTimeout: const Duration(seconds: 20));
    (platform ?? createHttpPlatform()).configure(this.dio);
  }
  final Uri origin;
  final Dio dio;
  final String? Function(Uri) _csrf;
  String? _access;
  int _generation = 0;
  Future<void>? _refreshing;
  void Function()? onSessionLost;

  Future<Map<String, dynamic>> _send(String path, {String method = 'GET', Object? body,
      Map<String, dynamic>? query, Map<String, String>? headers}) async {
    try {
      final data = (await dio.request<Object?>(path, data: body, queryParameters: query,
          options: Options(method: method, headers: headers))).data;
      return data is Map<String, dynamic> ? data : _invalid(path);
    } on DioException catch (error) { throw ApiError.fromDio(error); }
  }

  void _adopt(Map<String, dynamic> json) => _access = _text(json, 'access_token');

  Future<PlatformProfile> login(String email, String password) async {
    final generation = ++_generation;
    final token = await _send('/api/platform/auth/login', method: 'POST',
        body: {'email': email.trim().toLowerCase(), 'password': password});
    if (generation != _generation) throw const ApiError(ApiErrorKind.superseded, 'La sesión cambió.');
    _adopt(token);
    return me();
  }

  Future<void> refresh() => _refreshing ??= _refresh().whenComplete(() => _refreshing = null);

  Future<void> _refresh() async {
    final generation = _generation;
    final csrf = _csrf(origin);
    if (csrf == null || csrf.isEmpty) {
      throw const ApiError(ApiErrorKind.session, 'Inicia sesión para continuar.', status: 401);
    }
    final token = await _send('/api/platform/auth/refresh', method: 'POST', headers: {'X-Platform-CSRF-Token': csrf});
    if (generation != _generation) throw const ApiError(ApiErrorKind.superseded, 'La sesión cambió.');
    _adopt(token);
  }

  Future<PlatformProfile> restore() async { await refresh(); return me(); }

  Future<Map<String, dynamic>> _call(String path, {String method = 'GET', Object? body, Map<String, dynamic>? query}) async {
    final generation = _generation;
    Map<String, String> auth() => {if (_access != null) 'Authorization': 'Bearer $_access'};
    try {
      return await _send(path, method: method, body: body, query: query, headers: auth());
    } on ApiError catch (error) {
      if (error.status != 401 || generation != _generation) rethrow;
      try {
        await refresh();
        // Solo tras un 401: el servidor no aplicó la mutación, repetirla es seguro.
        return await _send(path, method: method, body: body, query: query, headers: auth());
      } on ApiError catch (failure) {
        if (failure.status == 401 || failure.status == 403) { abandon(); onSessionLost?.call(); }
        rethrow;
      }
    }
  }

  void abandon() { _generation++; _access = null; }

  Future<PlatformProfile> me() async => PlatformProfile.fromJson(await _call('/api/platform/auth/me'));

  Future<void> logout() async {
    final headers = {if (_access != null) 'Authorization': 'Bearer $_access'};
    try { await _send('/api/platform/auth/logout', method: 'POST', headers: headers); } finally { abandon(); }
  }

  Future<PlatformCompanyPage> companies({int skip = 0, int limit = 50, String? status, String? code, String? search}) async {
    final json = await _call('/api/platform/clients/', query: {
      'skip': skip, 'limit': limit, if (status != null) 'status': status, if (code != null) 'code': code,
      if (search != null && search.isNotEmpty) 'search': search,
    });
    final items = json['items'];
    final total = json['total'];
    if (items is! List || total is! int) _invalid('items');
    return PlatformCompanyPage(items.map((e) => PlatformCompany.fromJson(e as Map<String, dynamic>)).toList(), total);
  }

  Future<PlatformCompany> company(String id) async => PlatformCompany.fromJson(await _call('/api/platform/clients/$id'));

  Future<IssuedInvitation> create(String name, String code, String adminEmail, String plan) async => IssuedInvitation.fromJson(await _call(
      '/api/platform/clients/', method: 'POST', body: {'name': name, 'code': code, 'admin_email': adminEmail, 'plan': plan}));

  Future<PlatformCompany> setPlan(String id, String plan) async =>
      PlatformCompany.fromJson(await _call('/api/platform/clients/$id/plan', method: 'POST', body: {'plan': plan}));

  Future<PlatformCompany> rename(String id, String name) async =>
      PlatformCompany.fromJson(await _call('/api/platform/clients/$id', method: 'PATCH', body: {'name': name}));

  Future<PlatformCompany> setSuspended(String id, bool suspended) async => PlatformCompany.fromJson(
      await _call('/api/platform/clients/$id/${suspended ? 'suspend' : 'reactivate'}', method: 'POST'));

  Future<IssuedInvitation> reissue(String id) async => IssuedInvitation.fromJson(
      await _call('/api/platform/clients/$id/initial-admin-invitation', method: 'POST'));

  void dispose() { abandon(); dio.close(force: true); }
}
