import 'package:dio/dio.dart';

abstract interface class SessionCookies {
  Future<String?> snapshot(Uri origin);
  Future<bool> restoreSnapshot(Uri origin, String snapshot);
}

abstract class HttpPlatform {
  void configure(Dio dio);
  Future<String?> csrfToken(Uri origin);
}
