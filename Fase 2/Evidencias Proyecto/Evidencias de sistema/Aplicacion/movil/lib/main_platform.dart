import 'package:flutter/foundation.dart' show kIsWeb;
import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'platform/platform_api.dart';
import 'platform/platform_app.dart';
import 'providers.dart';
import 'services/link_fragment.dart';

/// Entrada exclusiva del panel de plataforma; no forma parte de la app empresarial.
const _apiUrl = String.fromEnvironment('CS_API_URL');
const _appUrl = String.fromEnvironment('CS_APP_URL', defaultValue: 'http://localhost:7358');
const _unifiedLogin = bool.fromEnvironment('CS_UNIFIED_WEB_LOGIN');

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  // Solo para las preferencias visuales de los componentes compartidos.
  final prefs = await SharedPreferences.getInstance();
  runApp(ProviderScope(
    overrides: [prefsProvider.overrideWithValue(prefs)],
    child: PlatformApp(
      api: PlatformApi(_apiUrl),
      appOrigin: _appUrl,
      openAppSignIn: kIsWeb && _unifiedLogin ? openAppSignIn : null,
    ),
  ));
}
