import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../providers.dart';
import 'widgets.dart';

final _emailPattern = RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$');

/// Pide el enlace de restablecer contraseña. La respuesta no revela si el correo existe.
Future<void> showForgotPasswordSheet(BuildContext context) => showCsSheet<void>(context, const _ForgotForm());

class _ForgotForm extends ConsumerStatefulWidget {
  const _ForgotForm();

  @override
  ConsumerState<_ForgotForm> createState() => _ForgotFormState();
}

class _ForgotFormState extends ConsumerState<_ForgotForm> {
  final _formKey = GlobalKey<FormState>();
  final _email = TextEditingController();
  String? _error;
  bool _done = false;

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _error = null);
    try {
      await ref.read(apiClientProvider).publicRequest('/api/auth/password-reset/request',
          method: 'POST', body: {'email': _email.text.trim().toLowerCase()});
      if (mounted) setState(() => _done = true);
    } on ApiError catch (error) {
      if (mounted) setState(() => _error = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    if (_done) {
      return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(s('forgot_done'), key: const Key('forgot_done')),
        const SizedBox(height: 8),
        Text(s('forgot_spam'), style: TextStyle(color: c.mut)),
        const SizedBox(height: 14),
        FilledButton(onPressed: () => Navigator.of(context).pop(), child: Text(s('go_login'))),
      ]);
    }
    return Form(
      key: _formKey,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s('forgot_password'), subtitle: s('forgot_sub')),
        const SizedBox(height: 16),
        TextFormField(
          key: const Key('forgot_email'),
          controller: _email,
          keyboardType: TextInputType.emailAddress,
          autofillHints: const [AutofillHints.email],
          decoration: InputDecoration(labelText: s('email')),
          validator: (v) => v == null || v.trim().isEmpty ? s('required') : (_emailPattern.hasMatch(v.trim()) ? null : s('email_invalid')),
        ),
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, key: const Key('forgot_error'), style: TextStyle(color: c.red, fontSize: 13)),
        ],
        const SizedBox(height: 18),
        CsMutationButton(key: const Key('forgot_send'), icon: Icons.send_outlined, onPressed: _send, child: Text(s('forgot_send'))),
      ]),
    );
  }
}
