import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/session_state.dart';
import '../providers.dart';
import '../services/google_identity.dart';
import 'auth_layout.dart';
import 'forgot_password_sheet.dart';
import 'totp_setup.dart';

class CredentialsScreen extends ConsumerStatefulWidget {
  const CredentialsScreen({super.key});
  @override
  ConsumerState<CredentialsScreen> createState() => _CredentialsScreenState();
}

class _CredentialsScreenState extends ConsumerState<CredentialsScreen> {
  /// Tiempo que se muestra «Sesión revocada.» antes de ocultarse.
  static const revokedNoticeDuration = Duration(seconds: 5);

  final _form = GlobalKey<FormState>();
  final _email = TextEditingController();
  final _password = TextEditingController();
  final _code = TextEditingController();
  String? _totpAccount;
  bool _obscure = true;
  int _retrySeconds = 0;
  bool get _cooldown => _retrySeconds > 0;
  Timer? _timer;
  bool _showRevoked = false;
  Timer? _revokedTimer;

  @override
  void initState() {
    super.initState();
    unawaited(GoogleIdentity.warmUp());
    if (ref.read(authControllerProvider).revocationConfirmed) _flashRevoked();
  }

  void _flashRevoked() {
    _revokedTimer?.cancel();
    _showRevoked = true;
    _revokedTimer = Timer(revokedNoticeDuration, () {
      if (mounted) setState(() => _showRevoked = false);
    });
  }

  Future<void> _submit() async {
    if (_cooldown || ref.read(authControllerProvider).busy || !_form.currentState!.validate()) return;
    _totpAccount = _email.text.trim();
    await ref.read(authControllerProvider.notifier).login(_email.text, _password.text);
    if (!mounted) return;
    final state = ref.read(authControllerProvider);
    if (state.phase != SessionPhase.signedOut) _password.clear();
    _startCooldown();
  }

  Future<void> _submitCode() async {
    if (_cooldown || ref.read(authControllerProvider).busy || !_form.currentState!.validate()) return;
    await ref.read(authControllerProvider.notifier).verifyMfa(_code.text);
    if (!mounted) return;
    _code.clear();
    _startCooldown();
  }

  void _startCooldown() {
    final state = ref.read(authControllerProvider);
    if (state.error?.status == 429) {
      _timer?.cancel();
      final delay = state.error?.retryAfter ?? const Duration(seconds: 30);
      final seconds = (delay.inMilliseconds / 1000).ceil();
      setState(() => _retrySeconds = seconds < 1 ? 1 : seconds);
      _timer = Timer.periodic(const Duration(seconds: 1), (timer) {
        if (!mounted) { timer.cancel(); return; }
        setState(() => _retrySeconds--);
        if (_retrySeconds == 0) timer.cancel();
      });
    }
  }

  @override
  void dispose() { _timer?.cancel(); _revokedTimer?.cancel(); _email.dispose(); _password.dispose(); _code.dispose(); super.dispose(); }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final state = ref.watch(authControllerProvider);
    ref.listen(authControllerProvider, (previous, next) {
      if (next.revocationConfirmed && previous?.revocationConfirmed != true) {
        setState(_flashRevoked);
      }
    });
    final pending = state.phase == SessionPhase.logoutPending;
    final challenge = state.mfa;
    final auth = ref.read(authControllerProvider.notifier);
    return AuthLayout(
      subtitle: s(challenge == null ? 'api_login_sub' : 'mfa_subtitle'),
      footer: s('api_capabilities'),
      child: AutofillGroup(child: Form(
        key: _form,
        child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
          if (pending) ...[
            AuthNotice(s('logout_pending'), key: const Key('logout_pending')),
            const SizedBox(height: 12),
            FilledButton(onPressed: state.busy ? null : () => ref.read(authControllerProvider.notifier).resolvePendingLogout(), child: Text(s('finish_logout'))),
          ] else if (challenge != null) ...[
            if (challenge.setupKey case final key?) ...[
              TotpSetup(secret: key, account: _totpAccount, recoveryCode: challenge.recoveryCode),
              const SizedBox(height: 16),
            ],
            TextFormField(
              key: const Key('mfa_code'),
              controller: _code,
              enabled: !state.busy,
              autocorrect: false,
              enableSuggestions: false,
              autofillHints: const [AutofillHints.oneTimeCode],
              keyboardType: challenge.setupKey == null ? TextInputType.text : TextInputType.number,
              onFieldSubmitted: (_) => _submitCode(),
              decoration: InputDecoration(labelText: s(challenge.setupKey == null ? 'mfa_code_or_recovery' : 'mfa_code')),
              validator: (value) => (value?.trim().length ?? 0) < 6 ? s('required') : null,
            ),
            const SizedBox(height: 16),
            FilledButton(
              key: const Key('mfa_submit'),
              onPressed: state.busy || _cooldown ? null : _submitCode,
              child: Text(s('mfa_verify')),
            ),
            TextButton(onPressed: state.busy ? null : () {
              _code.clear();
              auth.cancelMfa();
            }, child: Text(s('mfa_cancel'))),
          ] else ...[
            TextFormField(key: const Key('login_email'), controller: _email,
              enabled: !state.busy, keyboardType: TextInputType.emailAddress,
              autocorrect: false,
              autofillHints: const [AutofillHints.username], textInputAction: TextInputAction.next,
              decoration: InputDecoration(labelText: s('email'), prefixIcon: const Icon(Icons.email_outlined)),
              validator: (value) => value != null && RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$').hasMatch(value.trim()) ? null : s('email_invalid')),
            const SizedBox(height: 16),
            TextFormField(key: const Key('login_password'), controller: _password,
              enabled: !state.busy, obscureText: _obscure, autofillHints: const [AutofillHints.password],
              autocorrect: false, enableSuggestions: false, textInputAction: TextInputAction.done,
              onFieldSubmitted: (_) => _submit(),
              decoration: InputDecoration(labelText: s('password'), prefixIcon: const Icon(Icons.lock_outline),
                suffixIcon: IconButton(tooltip: s(_obscure ? 'show_password' : 'hide_password'),
                   onPressed: state.busy ? null : () => setState(() => _obscure = !_obscure), icon: Icon(_obscure ? Icons.visibility_outlined : Icons.visibility_off_outlined))),
              validator: (value) => value == null || value.isEmpty ? s('required') : null),
            const SizedBox(height: 24),
            FilledButton(key: const Key('login_submit'), onPressed: state.busy || _cooldown ? null : _submit,
               child: state.busy ? SizedBox(width: 20, height: 20, child: CircularProgressIndicator(
                 strokeWidth: 2, color: Theme.of(context).colorScheme.onPrimary, semanticsLabel: s('signing_in'))) : Text(s('sign_in'))),
            if (GoogleIdentity.configured) ...[
              const SizedBox(height: 12),
              OutlinedButton(
                onPressed: state.busy || _cooldown ? null : () async {
                  _totpAccount = null;
                  _password.clear();
                  await auth.loginWithGoogle(GoogleIdentity.getToken);
                  if (mounted) _startCooldown();
                },
                child: Text(s('google_sign_in')),
              ),
            ],
            TextButton(key: const Key('forgot_open'), onPressed: state.busy ? null : () => showForgotPasswordSheet(context),
              child: Text(s('forgot_password'))),
          ],
          if (state.biometricError case final error?) ...[
            const SizedBox(height: 12),
            AuthNotice(s(error), error: true),
          ],
          if (state.error != null) ...[
            const SizedBox(height: 16),
            AuthNotice(state.error!.message, key: const Key('login_error'), error: true),
            if (_cooldown) Padding(padding: const EdgeInsets.only(top: 12),
              child: Text(s('login_retry_after').replaceAll('{seconds}', '$_retrySeconds'),
                key: const Key('login_cooldown'), textAlign: TextAlign.center)),
          ],
          AnimatedSwitcher(
            duration: const Duration(milliseconds: 300),
            child: state.revocationConfirmed && _showRevoked
                ? Padding(key: const Key('revoked_notice'), padding: const EdgeInsets.only(top: 12),
                    child: AuthNotice(s('signed_out_confirmed'), confirmed: true))
                : const SizedBox.shrink()),
        ]),
      )),
    );
  }
}
