import 'package:web/web.dart' as web;

void clearLinkFragment() {
  final location = web.window.location;
  web.window.history.replaceState(null, '', '${location.pathname}${location.search}');
}

void openAppSignIn() => web.window.location.replace('/');
