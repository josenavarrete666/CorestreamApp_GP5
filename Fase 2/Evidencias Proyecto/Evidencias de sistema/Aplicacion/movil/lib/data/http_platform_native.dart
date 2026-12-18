import 'dart:convert';

import 'package:cookie_jar/cookie_jar.dart';
import 'package:dio/dio.dart';
import 'package:dio_cookie_manager/dio_cookie_manager.dart';

import 'http_platform_interface.dart';

HttpPlatform createHttpPlatform() => NativeHttpPlatform();

class NativeHttpPlatform implements HttpPlatform, SessionCookies {
  NativeHttpPlatform({CookieJar? jar}) : jar = jar ?? CookieJar();
  final CookieJar jar;

  @override
  void configure(Dio dio) => dio.interceptors.add(CookieManager(jar));

  static const _sessionNames = {'refresh_token', 'csrf_token'};

  @override
  Future<String?> snapshot(Uri origin) async {
    final cookies =
        await jar.loadForRequest(origin.resolve('/api/auth/refresh'));
    final session = {
      for (final cookie in cookies)
        if (_sessionNames.contains(cookie.name)) cookie.name: cookie,
    };
    if (session.length != _sessionNames.length) return null;
    final now = DateTime.now();
    return jsonEncode({
      for (final cookie in session.values)
        cookie.name: (Cookie.fromSetCookieValue(cookie.toString())
              ..expires = cookie.maxAge == null
                  ? cookie.expires
                  : now.add(Duration(seconds: cookie.maxAge!))
              ..maxAge = null)
            .toString(),
    });
  }

  @override
  Future<bool> restoreSnapshot(Uri origin, String snapshot) async {
    try {
      final data = jsonDecode(snapshot);
      if (data is! Map<String, dynamic>) return false;
      final cookies = <Cookie>[];
      for (final name in _sessionNames) {
        final value = data[name];
        if (value is! String) return false;
        final cookie = Cookie.fromSetCookieValue(value);
        if (cookie.name != name ||
            cookie.value.isEmpty ||
            cookie.expires?.isAfter(DateTime.now()) != true ||
            cookie.path != (name == 'refresh_token' ? '/api/auth' : '/')) {
          return false;
        }
        cookies.add(cookie);
      }
      await jar.saveFromResponse(origin.resolve('/api/auth/refresh'), cookies);
      return true;
    } on FormatException {
      return false;
    }
  }

  @override
  Future<String?> csrfToken(Uri origin) async {
    final cookies =
        await jar.loadForRequest(origin.resolve('/api/auth/refresh'));
    for (final cookie in cookies) {
      if (cookie.name == 'csrf_token') return cookie.value;
    }
    return null;
  }
}
