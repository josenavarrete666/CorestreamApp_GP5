import 'package:flutter/material.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'core/theme.dart';
import 'providers.dart';
import 'ui/home_shell.dart';
import 'ui/login_screen.dart';
import 'ui/change_password_screen.dart';
import 'ui/biometric_lock_screen.dart';
import 'ui/auth_layout.dart';
import 'ui/tenant_access_screens.dart';
import 'models/session_state.dart';

Future<void> main() async {
  WidgetsFlutterBinding.ensureInitialized();
  final prefs = await SharedPreferences.getInstance();
  runApp(ProviderScope(
    overrides: [prefsProvider.overrideWithValue(prefs)],
    child: const CoreStreamApp(),
  ));
}

class CoreStreamApp extends ConsumerStatefulWidget {
  const CoreStreamApp({super.key});

  @override
  ConsumerState<CoreStreamApp> createState() => _CoreStreamAppState();
}

class _CoreStreamAppState extends ConsumerState<CoreStreamApp> with WidgetsBindingObserver {
  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.hidden || state == AppLifecycleState.paused) {
      ref.read(authControllerProvider.notifier).biometricBackgrounded();
      ref.read(biometricSessionLockProvider.notifier).background();
    }
  }

  @override
  Widget build(BuildContext context) {
    final dark = ref.watch(darkModeProvider);
    final user = ref.watch(authProvider);
    final state = ref.watch(authControllerProvider);
    final ws = ref.watch(apiModeProvider) ? ref.watch(apiWebsocketProvider) : null;
    if (ref.watch(apiModeProvider)) ref.watch(pushRegistrationProvider);
    final invite = ref.watch(inviteTokenProvider);
    final reset = ref.watch(resetTokenProvider);
    final pushIssue = ref.watch(pushBindingIssueProvider);
    final locked = ref.watch(biometricSessionLockProvider.select((state) => state.locked));
    Widget home;
    if (locked || state.phase == SessionPhase.biometricOffer ||
        state.phase == SessionPhase.biometricReady) {
      home = const BiometricLockScreen();
    } else if (invite != null) {
      // Los enlaces deben seguir visibles aunque la sesión se restaure.
      home = InviteAcceptScreen(token: invite);
    } else if (reset != null) {
      home = PasswordResetScreen(token: reset);
    } else if (state.phase == SessionPhase.clientSuspended) {
      home = const ClientSuspendedScreen();
    } else if (state.phase == SessionPhase.restoring || state.phase == SessionPhase.signingOut) {
      final s = ref.watch(stringsProvider);
      final message = s(state.phase == SessionPhase.restoring ? 'restore_session' : 'closing_session');
      home = AuthLayout(subtitle: message, child: Center(child: CircularProgressIndicator(semanticsLabel: message)));
    } else if (state.phase == SessionPhase.passwordRequired || (state.phase == SessionPhase.signingIn && state.profile != null)) {
      home = const ChangePasswordScreen();
    } else if (user == null) {
      home = const LoginScreen();
    } else {
      home = HomeShell(key: ValueKey(user.id));
    }

    return MaterialApp(
      // Al bloquear, retira todas las rutas privadas, incluidos detalles y diálogos.
      key: ValueKey((invite != null || reset != null ? 'link' : user?.id, locked)),
      title: 'CoreStream',
      locale: Locale(ref.watch(langProvider)),
      supportedLocales: const [Locale('es'), Locale('en')],
      localizationsDelegates: GlobalMaterialLocalizations.delegates,
      debugShowCheckedModeBanner: false,
      theme: buildTheme(Brightness.light),
      darkTheme: buildTheme(Brightness.dark),
      themeMode: dark ? ThemeMode.dark : ThemeMode.light,
      builder: (context, child) => Listener(onPointerDown: (_) => ws?.activity(),
          onPointerSignal: (_) => ws?.activity(),
          child: Column(children: [
            if (pushIssue != null && user != null && !locked)
              Material(child: SafeArea(bottom: false, child: ListTile(
                key: const Key('push_binding_issue'), dense: true,
                leading: const Icon(Icons.notifications_off_outlined),
                title: Text('Notificaciones no disponibles en este dispositivo. $pushIssue'),
                // Sin Tooltip: este banner vive por encima del Overlay de la app.
                trailing: TextButton(key: const Key('push_binding_dismiss'),
                    onPressed: () => ref.read(pushBindingIssueProvider.notifier).state = null,
                    child: const Text('Descartar')),
              ))),
            Expanded(child: child!),
          ])),
      home: home,
    );
  }
}
