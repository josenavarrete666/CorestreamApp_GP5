import 'dart:convert';

import 'package:dio/dio.dart';

import '../core/config.dart';
import '../models/api_models.dart';
import 'api_error.dart';
import 'http_platform.dart';
import 'http_platform_interface.dart';

class ApiClient {
  ApiClient(String origin, {Dio? dio, HttpPlatform? platform})
      : origin = Uri.parse(AppConfig.validateOrigin(origin)),
        dio = dio ?? Dio(), platform = platform ?? createHttpPlatform() {
    this.dio.options = BaseOptions(baseUrl: this.origin.origin,
        connectTimeout: const Duration(seconds: 10), receiveTimeout: const Duration(seconds: 20));
    this.platform.configure(this.dio);
  }
  final Uri origin;
  final Dio dio;
  final HttpPlatform platform;
  String? _access;
  String? _clientId;
  bool _contextKnown = false;
  int _generation = 0;
  bool _enabled = false;
  Future<ApiToken>? _refreshing;
  Future<ApiToken>? _loggingIn;
  void Function(ApiError)? onSessionLost;
  void Function()? onPasswordRequired;
  void Function()? onClientSuspended;
  void Function()? onFeatureDenied;
  Future<void> Function(ApiToken)? onRefresh;
  /// Funciones del plan; null en legacy, donde no se filtra nada.
  Set<String>? planFeatures;
  bool hasFeature(String feature) => planFeatures == null || planFeatures!.contains(feature);
  bool _passwordRequired = false;

  int get sessionGeneration => _generation;
  String? get clientId => _clientId;

  void beginSession() { _generation++; _access = null; _clientId = null; _contextKnown = false; _enabled = true; _passwordRequired = false; planFeatures = null; }
  void abandonSession() { _generation++; _access = null; _clientId = null; _contextKnown = false; _enabled = false; _passwordRequired = false; planFeatures = null; }

  Future<ApiToken> login(String email, String password) {
    return _beginLogin('/api/auth/login', {'email': email.trim().toLowerCase(), 'password': password});
  }

  Future<ApiToken> loginWithGoogle(String idToken) =>
      _beginLogin('/api/auth/google', {'id_token': idToken});

  Future<ApiToken> finishMfa(MfaChallenge challenge, String code) => _acceptLogin(
      '/api/auth/mfa/verify', {'challenge_id': challenge.id, 'code': code.trim()});

  Future<void> confirmMfaEnrollment(MfaChallenge challenge, String code) async {
    final generation = _generation;
    final response = await request('/api/auth/mfa/enroll/verify', method: 'POST',
        body: {'challenge_id': challenge.id, 'code': code.trim()});
    _check(generation);
    final token = ApiToken.fromJson(response);
    if (token.clientId != _clientId) _rejectContext();
    _access = token.access;
    await onRefresh?.call(token);
    _check(generation);
  }

  Future<ApiToken> _beginLogin(String path, Map<String, String> body) {
    if (_loggingIn != null) return _loggingIn!;
    beginSession();
    return _loggingIn = _acceptLogin(path, body).whenComplete(() => _loggingIn = null);
  }

  Future<ApiToken> _acceptLogin(String path, Map<String, String> body) async {
    final generation = _generation;
    final json = jsonObject(await _send(path, method: 'POST', body: body));
    _check(generation, protected: false);
    if (json.containsKey('challenge_id')) throw MfaChallenge.fromJson(json);
    final token = ApiToken.fromJson(json);
    _clientId = token.clientId;
    _contextKnown = true;
    _access = token.access;
    _passwordRequired = token.mustChangePassword;
    return token;
  }

  void _check(int generation, {bool protected = true}) {
    if (generation != _generation || (protected && !_enabled)) {
      throw const ApiError(ApiErrorKind.superseded, 'La sesión cambió.');
    }
  }

  void validateProfileContext(String? profileClientId, {required int generation}) {
    _check(generation);
    if (!_contextKnown || profileClientId != _clientId) _rejectContext();
  }

  Never _rejectContext() {
    const error = ApiError(ApiErrorKind.contract, 'El contexto empresarial de la sesión es incoherente. Inicia sesión nuevamente.');
    abandonSession();
    onSessionLost?.call(error);
    throw error;
  }

  Future<Object?> _send(String path, {String method = 'GET', Object? body,
      Map<String, dynamic>? query, String? bearer, String? csrf, bool bytes = false}) async {
    try {
      return (await dio.request<Object?>(path, data: body, queryParameters: query,
          options: Options(method: method, responseType: bytes ? ResponseType.bytes : null, headers: {
            if (bearer != null) 'Authorization': 'Bearer $bearer',
            if (csrf != null) 'X-CSRF-Token': csrf,
          }))).data;
    } on DioException catch (error) {
      // Con respuesta binaria, un error JSON llega como bytes: se decodifica para conservar su código.
      final response = error.response;
      if (bytes && response != null && response.data is List<int>) {
        try {
          response.data = jsonDecode(utf8.decode(response.data as List<int>));
        } on FormatException {
          response.data = null;
        }
      }
      throw ApiError.fromDio(error);
    }
  }

  /// Capacidades públicas (invitación): sin Bearer ni vínculo con la sesión.
  Future<Object?> publicRequest(String path, {String method = 'GET', Object? body}) =>
      _send(path, method: method, body: body);

  Future<ApiToken> refresh() {
    return _refreshing ??= _refresh().whenComplete(() => _refreshing = null);
  }

  Future<ApiToken> _refresh() async {
    final generation = _generation;
    final csrf = await platform.csrfToken(origin);
    if (csrf == null || csrf.isEmpty) {
      throw const ApiError(ApiErrorKind.session, 'Inicia sesión para continuar.', status: 401);
    }
    final token = ApiToken.fromJson(await _send('/api/auth/refresh', method: 'POST', csrf: csrf));
    _check(generation, protected: false);
    if (_contextKnown && token.clientId != _clientId) _rejectContext();
    _clientId = token.clientId;
    _contextKnown = true;
    _access = token.access;
    _passwordRequired = token.mustChangePassword;
    if (_passwordRequired) onPasswordRequired?.call();
    await onRefresh?.call(token);
    _check(generation, protected: false);
    return token;
  }

  /// Con [bytes], la respuesta llega como `List<int>` (archivos binarios, p. ej. Excel).
  Future<Object?> request(String path, {String method = 'GET', Object? body,
      Map<String, dynamic>? query, bool bytes = false}) async {
    final generation = _generation;
    _check(generation);
    if (_passwordRequired && !{'/api/auth/me', '/api/auth/change-password'}.contains(path)) {
      throw const ApiError(ApiErrorKind.session, 'Actualiza tu contraseña para continuar.');
    }
    final access = _access;
    try {
      final value = await _send(path, method: method, body: body, query: query, bearer: access, bytes: bytes);
      _check(generation);
      if (_passwordRequired && !{'/api/auth/me', '/api/auth/change-password'}.contains(path)) {
        throw const ApiError(ApiErrorKind.session, 'Actualiza tu contraseña para continuar.');
      }
      return value;
    } on ApiError catch (error) {
      _check(generation);
      if (error.code == 'CLIENT_SUSPENDED') onClientSuspended?.call();
      if (error.code == 'FEATURE_NOT_IN_PLAN') onFeatureDenied?.call();
      if (error.status != 401) rethrow;
      try {
        if (_access == access) await refresh();
      } on ApiError catch (failure) {
        _check(generation);
        if (failure.code == 'CLIENT_SUSPENDED') onClientSuspended?.call();
        if (failure.status == 401 || (failure.status == 403 && failure.code != 'CLIENT_SUSPENDED')) onSessionLost?.call(failure);
        rethrow;
      }
      _check(generation);
      if (_passwordRequired && !{'/api/auth/me', '/api/auth/change-password'}.contains(path)) {
        throw const ApiError(ApiErrorKind.session, 'Actualiza tu contraseña para continuar.');
      }
      try {
        final result = await _send(path, method: method, body: body, query: query, bearer: _access, bytes: bytes);
        _check(generation);
        if (_passwordRequired && !{'/api/auth/me', '/api/auth/change-password'}.contains(path)) {
          throw const ApiError(ApiErrorKind.session, 'Actualiza tu contraseña para continuar.');
        }
        return result;
      } on ApiError catch (failure) {
        _check(generation);
        if (failure.status == 401) onSessionLost?.call(failure);
        rethrow;
      }
    }
  }

  /// [deviceToken]: token push de este dispositivo, que deja de recibir
  /// notificaciones al cerrar sesión (APP-03). null = sin push registrado.
  Future<bool> logout({String? deviceToken}) async {
    _enabled = false;
    final body = deviceToken == null ? null : {'fcm_token': deviceToken};
    try {
      // Let in-flight cookie rotation settle before the final cookie deletion.
      if (_loggingIn != null) { try { await _loggingIn; } on ApiError { /* retry below */ } }
      if (_refreshing != null) { try { await _refreshing; } on ApiError { /* retry below */ } }
      try {
        await _send('/api/auth/logout', method: 'POST', body: body, bearer: _access);
      } on ApiError catch (error) {
        if (error.status != 401) rethrow;
        try { await refresh(); } on ApiError catch (refreshError) {
          if (refreshError.status == 401) return false;
          rethrow;
        }
        await _send('/api/auth/logout', method: 'POST', body: body, bearer: _access);
      }
      return true;
    } finally { abandonSession(); }
  }

  void dispose() { abandonSession(); dio.close(force: true); }
}
