import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../data/api_error.dart';
import '../models/api_models.dart';
import '../providers.dart';
import '../services/google_identity.dart';
import 'totp_setup.dart';

class SecuritySettingsDialog extends ConsumerStatefulWidget {
  const SecuritySettingsDialog({super.key, required this.admin});
  final bool admin;

  @override
  ConsumerState<SecuritySettingsDialog> createState() =>
      _SecuritySettingsDialogState();
}

class _SecuritySettingsDialogState
    extends ConsumerState<SecuritySettingsDialog> {
  final _password = TextEditingController();
  final _mfaPassword = TextEditingController();
  final _code = TextEditingController();
  bool? _required, _google;
  bool _linked = false;
  bool _busy = false;
  bool _enrolling = false;
  bool _enrolled = false;
  MfaChallenge? _challenge;
  String? _error;
  late final _settings = _load();

  Future<Map<String, dynamic>> _load() async => jsonObject(
      await ref.read(apiClientProvider).request('/api/auth/security'));

  @override
  void initState() {
    super.initState();
    unawaited(GoogleIdentity.warmUp());
  }

  @override
  void dispose() {
    _password.dispose();
    _mfaPassword.dispose();
    _code.dispose();
    super.dispose();
  }

  Future<void> _change(Future<void> Function() change) async {
    setState(() {
      _busy = true;
      _error = null;
    });
    try {
      await change();
    } on ApiError catch (error) {
      if (mounted) {
        final expired = _enrolling && error.code == 'MFA_EXPIRED';
        if (expired) _code.clear();
        setState(() {
          if (expired) _challenge = null;
          _error = expired
              ? ref.read(stringsProvider)('mfa_setup_expired')
              : error.message;
        });
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _save(bool required, bool google) => _change(() async {
        await ref.read(apiClientProvider).request('/api/auth/security',
            method: 'PUT',
            body: {'mfa_required': required, 'google_sso_enabled': google});
        if (mounted) Navigator.of(context).pop(true);
      });

  Future<void> _link() => _change(() async {
        final password = _password.text;
        final client = ref.read(apiClientProvider);
        final generation = client.sessionGeneration;
        final token = await GoogleIdentity.getToken();
        if (!mounted || client.sessionGeneration != generation) return;
        await client.request('/api/auth/google/link',
            method: 'POST', body: {'id_token': token, 'password': password});
        if (!mounted) return;
        _password.clear();
        setState(() => _linked = true);
      });

  void _setEnrolling(bool value) {
    _mfaPassword.clear();
    _code.clear();
    setState(() {
      _enrolling = value;
      _challenge = null;
      _error = null;
    });
  }

  Future<void> _startEnrollment() => _change(() async {
        final response = await ref.read(apiClientProvider).request(
            '/api/auth/mfa/enroll',
            method: 'POST',
            body: {'password': _mfaPassword.text});
        final challenge = MfaChallenge.fromJson(jsonObject(response));
        if (challenge.setupKey == null) invalid('setup_key');
        if (!mounted) return;
        _mfaPassword.clear();
        setState(() => _challenge = challenge);
      });

  Future<void> _verifyEnrollment(MfaChallenge challenge) => _change(() async {
        await ref
            .read(apiClientProvider)
            .confirmMfaEnrollment(challenge, _code.text);
        if (!mounted) return;
        _setEnrolling(false);
        setState(() => _enrolled = true);
      });

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    return FutureBuilder(
      future: _settings,
      builder: (context, snapshot) {
        final data = snapshot.data;
        final required = _required ?? (data?['mfa_required'] == true);
        final google = _google ?? (data?['google_sso_enabled'] == true);
        final changed = data != null &&
            (required != data['mfa_required'] ||
                google != data['google_sso_enabled']);
        final enrolled = _enrolled || data?['mfa_enrolled'] == true;
        final challenge = _challenge;
        final account = ref.watch(authProvider)?.email;
        return AlertDialog(
          scrollable: true,
          title: Text(s(_enrolling ? 'mfa_activate' : 'security_settings')),
          content: data == null
              ? snapshot.hasError
                  ? Text(snapshot.error.toString())
                  : const Center(child: CircularProgressIndicator())
              : Column(
                  crossAxisAlignment: CrossAxisAlignment.stretch,
                  mainAxisSize: MainAxisSize.min,
                  children: [
                    if (_enrolling && challenge == null) ...[
                      Text(s('mfa_activate_password')),
                      const SizedBox(height: 8),
                      TextField(
                        key: const Key('mfa_enrollment_password'),
                        controller: _mfaPassword,
                        enabled: !_busy,
                        obscureText: true,
                        autocorrect: false,
                        enableSuggestions: false,
                        decoration: InputDecoration(labelText: s('password')),
                        onChanged: (_) => setState(() {}),
                        onSubmitted: (_) {
                          if (!_busy && _mfaPassword.text.isNotEmpty) {
                            _startEnrollment();
                          }
                        },
                      ),
                    ] else if (_enrolling && challenge != null) ...[
                      TotpSetup(
                          secret: challenge.setupKey!,
                          account: account,
                          recoveryCode: challenge.recoveryCode),
                      const SizedBox(height: 12),
                      TextField(
                        key: const Key('mfa_enrollment_code'),
                        controller: _code,
                        enabled: !_busy,
                        keyboardType: TextInputType.number,
                        inputFormatters: [
                          FilteringTextInputFormatter.digitsOnly
                        ],
                        maxLength: 6,
                        autofillHints: const [AutofillHints.oneTimeCode],
                        decoration: InputDecoration(labelText: s('mfa_code')),
                        onChanged: (_) => setState(() {}),
                        onSubmitted: (_) {
                          if (!_busy && _code.text.length == 6) {
                            _verifyEnrollment(challenge);
                          }
                        },
                      ),
                    ] else ...[
                      if (widget.admin) ...[
                        SwitchListTile(
                            contentPadding: EdgeInsets.zero,
                            title: Text(s('mfa_required')),
                            value: required,
                            onChanged: _busy
                                ? null
                                : (value) => setState(() => _required = value)),
                        SwitchListTile(
                            contentPadding: EdgeInsets.zero,
                            title: Text(s('google_allow')),
                            subtitle: data['google_available'] == true
                                ? null
                                : Text(s('google_unconfigured')),
                            value: google,
                            onChanged: _busy ||
                                    (data['google_available'] != true &&
                                        !google)
                                ? null
                                : (value) => setState(() => _google = value)),
                        if (changed) Text(s('logout_company_session')),
                      ] else if (required)
                        Text(s('mfa_required')),
                      if (enrolled)
                        Text(s('mfa_enrolled'))
                      else ...[
                        Text(s('mfa_inactive')),
                        const SizedBox(height: 8),
                        OutlinedButton(
                          key: const Key('mfa_enroll'),
                          onPressed: _busy ? null : () => _setEnrolling(true),
                          child: Text(s('mfa_activate')),
                        ),
                        const SizedBox(height: 8),
                      ],
                      if (_linked || data['google_linked'] == true)
                        Text(s('google_linked'))
                      else if (data['google_sso_enabled'] == true &&
                          GoogleIdentity.configured) ...[
                        const SizedBox(height: 12),
                        Text(s('google_link_password')),
                        const SizedBox(height: 8),
                        TextField(
                            controller: _password,
                            enabled: !_busy,
                            obscureText: true,
                            decoration:
                                InputDecoration(labelText: s('password')),
                            onChanged: (_) => setState(() {})),
                        const SizedBox(height: 8),
                        OutlinedButton(
                            onPressed:
                                _busy || _password.text.isEmpty ? null : _link,
                            child: Text(s('google_link'))),
                      ],
                    ],
                    if (_error case final error?)
                      Padding(
                        padding: const EdgeInsets.only(top: 8),
                        child: Text(error,
                            style: TextStyle(
                                color: Theme.of(context).colorScheme.error)),
                      ),
                  ],
                ),
          actions: [
            if (_enrolling) ...[
              TextButton(
                  onPressed: _busy ? null : () => _setEnrolling(false),
                  child: Text(s('cancel'))),
              if (challenge == null)
                FilledButton(
                  onPressed: _busy || _mfaPassword.text.isEmpty
                      ? null
                      : _startEnrollment,
                  child: Text(s('confirm')),
                )
              else
                FilledButton(
                  onPressed: _busy || _code.text.length != 6
                      ? null
                      : () => _verifyEnrollment(challenge),
                  child: Text(s('mfa_verify')),
                ),
            ] else ...[
              TextButton(
                  onPressed: _busy ? null : () => Navigator.of(context).pop(),
                  child: Text(s('security_close'))),
              if (widget.admin && changed)
                FilledButton(
                    onPressed: _busy ? null : () => _save(required, google),
                    child: Text(s('security_save'))),
            ],
          ],
        );
      },
    );
  }
}
