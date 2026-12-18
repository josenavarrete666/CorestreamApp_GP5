import 'package:web/web.dart' as web;

/// Cookie propia de plataforma: nunca lee `csrf_token` de la sesión empresarial.
String? readPlatformCsrf(Uri origin) {
  if (web.window.location.hostname != origin.host) return null;
  for (final part in web.document.cookie.split(';')) {
    final cookie = part.trim();
    if (cookie.startsWith('platform_csrf_token=')) return cookie.substring('platform_csrf_token='.length);
  }
  return null;
}
