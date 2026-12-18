import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../data/api_error.dart';
import '../models/api_models.dart';
import '../models/session_state.dart';
import '../providers.dart';
import '../services/google_identity.dart';
import '../services/link_fragment.dart';
import 'auth_layout.dart';
import 'password_rules.dart';

/// Bloqueo explícito por empresa suspendida: no es un error de permisos ni de CSRF.
class ClientSuspendedScreen extends ConsumerWidget {
  const ClientSuspendedScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final phase = ref.watch(authControllerProvider).phase;
    return AuthLayout(
      subtitle: 'Acceso no disponible',
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        const AuthNotice(
            'La empresa está suspendida. Contacta con el administrador de CoreStream.',
            error: true),
        const SizedBox(height: 16),
        FilledButton(
          key: const Key('suspended_logout'),
          onPressed: phase == SessionPhase.signingOut
              ? null
              : () => ref.read(authControllerProvider.notifier).logout(),
          child: const Text('Salir'),
        ),
      ]),
    );
  }
}

/// Sale de la pantalla de un enlace. Con [signOut], cierra antes la sesión abierta (con revocación)
/// para que quien llegó por el enlace pueda ingresar en este navegador.
Future<void> _leaveLink(WidgetRef ref, StateController<String?> token,
    {required bool signOut}) async {
  if (signOut && ref.read(authProvider) != null) {
    await ref.read(authControllerProvider.notifier).logout();
  }
  clearLinkFragment();
  token.state = null;
}

/// Aviso de que el navegador ya tiene una sesión abierta, con la salida sin cerrarla.
class _OpenSessionNotice extends ConsumerWidget {
  const _OpenSessionNotice({required this.onBack});
  final VoidCallback onBack;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final user = ref.watch(authProvider);
    if (user == null) return const SizedBox.shrink();
    final s = ref.watch(stringsProvider);
    return Padding(
      padding: const EdgeInsets.only(bottom: 16),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        AuthNotice(s('session_open_notice').replaceAll('{name}', user.fullName),
            key: const Key('open_session_notice')),
        const SizedBox(height: 8),
        OutlinedButton(
            key: const Key('back_to_session'),
            onPressed: onBack,
            child: Text(s('back_to_session'))),
      ]),
    );
  }
}

/// Alta por capacidad opaca: la empresa y el rol los fija el servidor.
class InviteAcceptScreen extends ConsumerStatefulWidget {
  const InviteAcceptScreen({super.key, required this.token});
  final String token;

  @override
  ConsumerState<InviteAcceptScreen> createState() => _InviteAcceptScreenState();
}

class _InviteAcceptScreenState extends ConsumerState<InviteAcceptScreen> {
  final _form = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  late final Future<Map<String, dynamic>> _info = _load();
  String? _error;
  bool _busy = false;
  bool _done = false;
  bool _linkGoogle = false;
  bool _googleLinked = false;

  String get _path => '/api/invitations/${Uri.encodeComponent(widget.token)}';

  Future<Map<String, dynamic>> _load() async {
    final data =
        jsonObject(await ref.read(apiClientProvider).publicRequest(_path));
    if (data['google_sso_enabled'] == true) unawaited(GoogleIdentity.warmUp());
    return data;
  }

  Future<void> _accept() async {
    if (_busy || !_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      final client = ref.read(apiClientProvider);
      final body = {'full_name': _name.text.trim(), 'password': _password.text};
      if (_linkGoogle) {
        body['google_id_token'] = await GoogleIdentity.getToken();
        if (!mounted) return;
      }
      await client.publicRequest('$_path/accept', method: 'POST', body: body);
      if (mounted) {
        _password.clear();
        _confirm.clear();
        setState(() {
          _googleLinked = _linkGoogle;
          _done = true;
        });
      }
    } on ApiError catch (error) {
      // Una respuesta ambigua no se repite sola: el enlace es de un solo uso.
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _back() =>
      _leaveLink(ref, ref.read(inviteTokenProvider.notifier), signOut: false);
  void _toLogin() =>
      _leaveLink(ref, ref.read(inviteTokenProvider.notifier), signOut: true);

  @override
  void dispose() {
    _name.dispose();
    _password.dispose();
    _confirm.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    return AuthLayout(
      subtitle: s('invite_title'),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (!_done) _OpenSessionNotice(onBack: _back),
        _done
            ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                AuthNotice(s('account_created'), confirmed: true),
                if (_googleLinked)
                  Padding(
                    padding: const EdgeInsets.only(top: 8),
                    child: Text(s('google_linked')),
                  ),
                const SizedBox(height: 16),
                FilledButton(
                    key: const Key('invite_to_login'),
                    onPressed: _toLogin,
                    child: Text(s('go_login'))),
              ])
            : FutureBuilder<Map<String, dynamic>>(
                future: _info,
                builder: (context, snapshot) {
                  if (snapshot.connectionState != ConnectionState.done) {
                    return Center(
                        child: CircularProgressIndicator(
                            semanticsLabel: s('checking_invite')));
                  }
                  final info = snapshot.data;
                  final unusable = info == null ||
                      info['is_expired'] == true ||
                      info['is_used'] == true;
                  if (unusable) {
                    final failure = snapshot.error;
                    return Column(
                        crossAxisAlignment: CrossAxisAlignment.stretch,
                        children: [
                          AuthNotice(
                              failure is ApiError
                                  ? failure.message
                                  : s('invite_unavailable'),
                              error: true),
                          if (info != null ||
                              (failure is ApiError &&
                                  failure.status == 404)) ...[
                            const SizedBox(height: 8),
                            Text(s('link_expired_contact')),
                          ],
                          const SizedBox(height: 16),
                          OutlinedButton(
                              onPressed: _back, child: Text(s('back'))),
                        ]);
                  }
                  final role = s('role_${info['role']}');
                  final company = info['company_name'];
                  final join = company is String && company.isNotEmpty
                      ? s('invite_join')
                          .replaceAll('{company}', company)
                          .replaceAll('{role}', role)
                      : s('invite_join_plain').replaceAll('{role}', role);
                  return AutofillGroup(
                    child: Form(
                      key: _form,
                      child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            Text(join, key: const Key('invite_identity')),
                            const SizedBox(height: 4),
                            Text('${info['email']}',
                                key: const Key('invite_email_shown'),
                                style: const TextStyle(
                                    fontWeight: FontWeight.w600)),
                            const SizedBox(height: 16),
                            // Pistas explícitas: sin ellas el navegador rellena aquí un usuario guardado.
                            TextFormField(
                                key: const Key('invite_name'),
                                controller: _name,
                                enabled: !_busy,
                                autofillHints: const [AutofillHints.name],
                                textInputAction: TextInputAction.next,
                                decoration:
                                    InputDecoration(labelText: s('full_name')),
                                validator: (v) => v == null || v.trim().isEmpty
                                    ? s('required')
                                    : null),
                            const SizedBox(height: 12),
                            TextFormField(
                                key: const Key('invite_password'),
                                controller: _password,
                                enabled: !_busy,
                                obscureText: true,
                                autocorrect: false,
                                enableSuggestions: false,
                                textInputAction: TextInputAction.next,
                                autofillHints: const [
                                  AutofillHints.newPassword
                                ],
                                decoration:
                                    InputDecoration(labelText: s('password')),
                                validator: (v) => newPasswordError(v, s.call)),
                            const SizedBox(height: 12),
                            TextFormField(
                                key: const Key('invite_confirm'),
                                controller: _confirm,
                                enabled: !_busy,
                                obscureText: true,
                                autocorrect: false,
                                enableSuggestions: false,
                                textInputAction: TextInputAction.done,
                                onFieldSubmitted: (_) => _accept(),
                                decoration: InputDecoration(
                                    labelText: s('confirm_password')),
                                validator: (v) => v != _password.text
                                    ? s('password_match')
                                    : null),
                            if (info['google_sso_enabled'] == true &&
                                GoogleIdentity.configured)
                              CheckboxListTile(
                                key: const Key('invite_link_google'),
                                contentPadding: EdgeInsets.zero,
                                controlAffinity:
                                    ListTileControlAffinity.leading,
                                value: _linkGoogle,
                                title: Text(s('invite_link_google')),
                                subtitle: _linkGoogle
                                    ? Text(s('invite_link_google_hint'))
                                    : null,
                                onChanged: _busy
                                    ? null
                                    : (value) => setState(() {
                                          _linkGoogle = value == true;
                                          _error = null;
                                        }),
                              ),
                            if (_error != null) ...[
                              const SizedBox(height: 12),
                              AuthNotice(_error!, error: true)
                            ],
                            const SizedBox(height: 16),
                            FilledButton(
                                key: const Key('invite_accept'),
                                onPressed: _busy ? null : _accept,
                                child: Text(s('create_account'))),
                          ]),
                    ),
                  );
                }),
      ]),
    );
  }
}

/// Nueva contraseña desde el enlace del correo (/#/reset-password/<token>), sin sesión.
class PasswordResetScreen extends ConsumerStatefulWidget {
  const PasswordResetScreen({super.key, required this.token});
  final String token;

  @override
  ConsumerState<PasswordResetScreen> createState() =>
      _PasswordResetScreenState();
}

class _PasswordResetScreenState extends ConsumerState<PasswordResetScreen> {
  final _form = GlobalKey<FormState>();
  final _password = TextEditingController();
  final _confirm = TextEditingController();
  String? _error;
  bool _busy = false;
  bool _done = false;

  Future<void> _submit() async {
    if (_busy || !_form.currentState!.validate()) return;
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await ref.read(apiClientProvider).publicRequest(
          '/api/auth/password-reset/confirm',
          method: 'POST',
          body: {'token': widget.token, 'new_password': _password.text});
      if (mounted) setState(() => _done = true);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.message);
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  void _back() =>
      _leaveLink(ref, ref.read(resetTokenProvider.notifier), signOut: false);
  void _toLogin() =>
      _leaveLink(ref, ref.read(resetTokenProvider.notifier), signOut: true);

  @override
  void dispose() {
    _password.dispose();
    _confirm.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    return AuthLayout(
      subtitle: s('reset_title'),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        if (!_done) _OpenSessionNotice(onBack: _back),
        _done
            ? Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
                AuthNotice(s('reset_done'), confirmed: true),
                const SizedBox(height: 16),
                FilledButton(
                    key: const Key('reset_to_login'),
                    onPressed: _toLogin,
                    child: Text(s('go_login'))),
              ])
            : AutofillGroup(
                child: Form(
                  key: _form,
                  child: Column(
                      crossAxisAlignment: CrossAxisAlignment.stretch,
                      children: [
                        TextFormField(
                            key: const Key('reset_password'),
                            controller: _password,
                            enabled: !_busy,
                            obscureText: true,
                            autocorrect: false,
                            enableSuggestions: false,
                            textInputAction: TextInputAction.next,
                            autofillHints: const [AutofillHints.newPassword],
                            decoration:
                                InputDecoration(labelText: s('new_password')),
                            validator: (v) => newPasswordError(v, s.call)),
                        const SizedBox(height: 12),
                        TextFormField(
                            key: const Key('reset_confirm'),
                            controller: _confirm,
                            enabled: !_busy,
                            obscureText: true,
                            autocorrect: false,
                            enableSuggestions: false,
                            textInputAction: TextInputAction.done,
                            onFieldSubmitted: (_) => _submit(),
                            decoration: InputDecoration(
                                labelText: s('confirm_password')),
                            validator: (v) => v != _password.text
                                ? s('password_match')
                                : null),
                        if (_error != null) ...[
                          const SizedBox(height: 12),
                          AuthNotice(_error!, error: true)
                        ],
                        const SizedBox(height: 16),
                        FilledButton(
                            key: const Key('reset_submit'),
                            onPressed: _busy ? null : _submit,
                            child: Text(s('reset_submit'))),
                        const SizedBox(height: 8),
                        TextButton(
                            onPressed: _busy ? null : _back,
                            child: Text(s('back'))),
                      ]),
                ),
              ),
      ]),
    );
  }
}
