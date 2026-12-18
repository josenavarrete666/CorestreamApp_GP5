import 'package:firebase_auth/firebase_auth.dart';
import 'package:firebase_core/firebase_core.dart';
import 'package:flutter/foundation.dart';
import 'package:google_sign_in/google_sign_in.dart';

import '../data/api_error.dart';

/// Firebase acredita la identidad. La sesión de trabajo se abre en CoreStream.
class GoogleIdentity {
  static const _project = String.fromEnvironment('CS_FIREBASE_PROJECT_ID');
  static const _apiKey = String.fromEnvironment('CS_FIREBASE_WEB_API_KEY');
  static const _appId = String.fromEnvironment('CS_FIREBASE_WEB_APP_ID');
  static const _authDomain = String.fromEnvironment('CS_FIREBASE_AUTH_DOMAIN');
  static const _sender = String.fromEnvironment('CS_FIREBASE_MESSAGING_SENDER_ID');
  static const _androidClient = String.fromEnvironment('CS_GOOGLE_SERVER_CLIENT_ID');
  static Future<FirebaseAuth>? _initialization;

  static bool get configured => _project.isNotEmpty && (kIsWeb
      ? [_apiKey, _appId, _authDomain, _sender].every((value) => value.isNotEmpty)
      : defaultTargetPlatform == TargetPlatform.android && _androidClient.isNotEmpty);

  static Future<FirebaseAuth> _initialize() async {
    if (kIsWeb) {
      final app = await Firebase.initializeApp(
        name: 'corestream-identity',
        options: const FirebaseOptions(apiKey: _apiKey, appId: _appId,
            messagingSenderId: _sender, projectId: _project, authDomain: _authDomain),
      );
      final auth = FirebaseAuth.instanceFor(app: app);
      await auth.setPersistence(Persistence.NONE);
      return auth;
    }
    final app = await Firebase.initializeApp();
    if (app.options.projectId != _project) {
      throw StateError('El proyecto Firebase de Android no coincide con CoreStream.');
    }
    await GoogleSignIn.instance.initialize(serverClientId: _androidClient);
    return FirebaseAuth.instanceFor(app: app);
  }

  static Future<void> warmUp() async {
    if (!configured) return;
    try {
      await (_initialization ??= _initialize());
    } catch (_) {
      _initialization = null;
    }
  }

  static Future<String> getToken() async {
    if (!configured) {
      throw const ApiError(ApiErrorKind.operation, 'El acceso con Google no está configurado en esta versión.');
    }
    try {
      final auth = await (_initialization ??= _initialize());
      try {
        final UserCredential result;
        if (kIsWeb) {
          final provider = GoogleAuthProvider()..setCustomParameters({'prompt': 'select_account'});
          result = await auth.signInWithPopup(provider);
        } else {
          final account = await GoogleSignIn.instance.authenticate();
          result = await auth.signInWithCredential(
            GoogleAuthProvider.credential(idToken: account.authentication.idToken),
          );
        }
        final token = await result.user?.getIdToken();
        if (token == null || token.isEmpty) throw StateError('Credencial vacía.');
        return token;
      } finally {
        await auth.signOut();
        if (!kIsWeb) await GoogleSignIn.instance.signOut();
      }
    } catch (_) {
      throw const ApiError(ApiErrorKind.operation, 'No se pudo completar el acceso con Google.');
    }
  }
}
