import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../models/invitation_models.dart';
import '../providers.dart';
import 'widgets.dart';

const _roles = ['DEVELOPER', 'TEAM_LEADER', 'ADMIN'];
final _emailPattern = RegExp(r'^[^\s@]+@[^\s@]+\.[^\s@]+$');

void _refreshInvitations(WidgetRef ref) => ref.read(invitationsRevisionProvider.notifier).state++;

/// Hoja «Invitar usuario»: correo y rol. El servidor fija la empresa y manda el correo.
Future<void> showInviteSheet(BuildContext context, {String initialEmail = ''}) =>
    showCsSheet<void>(context, _InviteForm(initialEmail: initialEmail));

class _InviteForm extends ConsumerStatefulWidget {
  const _InviteForm({required this.initialEmail});
  final String initialEmail;

  @override
  ConsumerState<_InviteForm> createState() => _InviteFormState();
}

class _InviteFormState extends ConsumerState<_InviteForm> {
  final _formKey = GlobalKey<FormState>();
  late final _email = TextEditingController(text: widget.initialEmail);
  String _role = 'DEVELOPER';
  String? _error;
  IssuedInvitation? _issued;

  @override
  void dispose() {
    _email.dispose();
    super.dispose();
  }

  Future<void> _send() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _error = null);
    try {
      final issued = await ref.read(invitationsApiProvider).create(email: _email.text.trim().toLowerCase(), role: _role);
      _refreshInvitations(ref);
      if (mounted) setState(() => _issued = issued);
    } on ApiError catch (error) {
      // Un resultado ambiguo no se repite solo: se reconsultan las pendientes.
      _refreshInvitations(ref);
      if (mounted) setState(() => _error = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    final issued = _issued;
    if (issued != null) return InvitationResult(issued: issued);
    return Form(
      key: _formKey,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s('invite_user'), subtitle: s('invite_sub')),
        const SizedBox(height: 16),
        TextFormField(
          key: const Key('invite_email'),
          controller: _email,
          keyboardType: TextInputType.emailAddress,
          autofillHints: const [AutofillHints.email],
          textInputAction: TextInputAction.done,
          decoration: InputDecoration(labelText: s('email')),
          validator: (v) => v == null || v.trim().isEmpty ? s('required') : (_emailPattern.hasMatch(v.trim()) ? null : s('email_invalid')),
        ),
        const SizedBox(height: 12),
        DropdownButtonFormField<String>(
          key: const Key('invite_role'),
          initialValue: _role,
          decoration: InputDecoration(labelText: s('invite_role')),
          items: [for (final r in _roles) DropdownMenuItem(value: r, child: Text(s('role_$r')))],
          onChanged: (v) => setState(() => _role = v ?? _role),
        ),
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, key: const Key('invite_error'), style: TextStyle(color: c.red, fontSize: 13)),
        ],
        const SizedBox(height: 18),
        CsMutationButton(
          key: const Key('invite_send'),
          icon: Icons.send_outlined,
          onPressed: _send,
          child: Text(s('invite_send')),
        ),
      ]),
    );
  }
}

/// Resultado de crear o reenviar. Si el correo no salió, el enlace se muestra una sola vez.
class InvitationResult extends ConsumerWidget {
  const InvitationResult({super.key, required this.issued});
  final IssuedInvitation issued;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      if (issued.emailSent)
        Row(children: [
          Icon(Icons.check_circle_outline, color: c.green),
          const SizedBox(width: 10),
          Expanded(child: Text(s('invite_sent').replaceAll('{email}', issued.email), key: const Key('invite_email_state'))),
        ])
      else ...[
        Text(s('invite_not_sent').replaceAll('{email}', issued.email), key: const Key('invite_email_state'), style: TextStyle(color: c.amber)),
        const SizedBox(height: 12),
        Text(s('invite_link'), style: TextStyle(fontSize: 12, color: c.mut)),
        const SizedBox(height: 4),
        SelectableText(issued.inviteUrl, key: const Key('invitation_link')),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          key: const Key('invite_copy'),
          icon: const Icon(Icons.copy_outlined),
          label: Text(s('copy_link')),
          onPressed: () async {
            await Clipboard.setData(ClipboardData(text: issued.inviteUrl));
            if (context.mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(s('link_copied'))));
          },
        ),
      ],
      const SizedBox(height: 14),
      FilledButton(key: const Key('invite_close'), onPressed: () => Navigator.of(context).pop(), child: Text(s('invite_close'))),
    ]);
  }
}

/// Encabezado de Equipo para el ADMIN: acción principal de la pantalla.
class InviteHeader extends ConsumerWidget {
  const InviteHeader({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    return Padding(
      padding: const EdgeInsets.only(bottom: 14),
      child: FilledButton.icon(
        key: const Key('invite_open'),
        icon: const Icon(Icons.person_add_alt_1_outlined),
        label: Text(s('invite_user')),
        onPressed: () => showInviteSheet(context),
      ),
    );
  }
}

/// Invitaciones pendientes de la empresa, con reenvío y cancelación.
class PendingInvitationsSection extends ConsumerWidget {
  const PendingInvitationsSection({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    final pending = ref.watch(pendingInvitationsProvider);
    return Padding(
      padding: const EdgeInsets.only(top: 18),
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        Text(s('invites_pending'), style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
        const SizedBox(height: 8),
        pending.when(
          loading: () => const Padding(padding: EdgeInsets.all(12), child: Center(child: CircularProgressIndicator(strokeWidth: 2))),
          error: (error, _) => Row(children: [
            Expanded(child: Text(s('invites_error'), style: TextStyle(color: c.red, fontSize: 13))),
            TextButton(onPressed: () => ref.invalidate(pendingInvitationsProvider), child: Text(s('retry'))),
          ]),
          data: (items) => items.isEmpty
              ? Text(s('invites_empty'), key: const Key('invites_empty'), style: TextStyle(color: c.mut, fontSize: 13))
              : Column(children: [for (final item in items) _PendingRow(key: ValueKey(item.id), item: item)]),
        ),
      ]),
    );
  }
}

class _PendingRow extends ConsumerStatefulWidget {
  const _PendingRow({super.key, required this.item});
  final PendingInvitation item;

  @override
  ConsumerState<_PendingRow> createState() => _PendingRowState();
}

class _PendingRowState extends ConsumerState<_PendingRow> {
  bool _busy = false;

  Future<void> _confirmCancellation() async {
    final s = ref.read(stringsProvider);
    final confirmed = await showDialog<bool>(context: context, builder: (context) {
      final colors = Theme.of(context).colorScheme;
      return AlertDialog(
        title: Text(s('invite_cancel')),
        content: Text(s('invite_cancel_confirm').replaceAll('{email}', widget.item.email)),
        actions: [
          TextButton(onPressed: () => Navigator.pop(context, false), child: Text(s('back'))),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: colors.error, foregroundColor: colors.onError),
            onPressed: () => Navigator.pop(context, true),
            child: Text(s('invite_cancel')),
          ),
        ],
      );
    });
    if (mounted && confirmed == true) await _change(cancel: true);
  }

  Future<void> _change({required bool cancel}) async {
    if (_busy) return;
    final s = ref.read(stringsProvider);
    final api = ref.read(invitationsApiProvider);
    final item = widget.item;
    setState(() => _busy = true);
    try {
      if (cancel) {
        await api.cancel(item.id);
        if (!mounted) return;
        _refreshInvitations(ref);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(s('invite_cancelled'))));
        return;
      }
      final issued = await api.resend(item.id);
      if (!mounted) return;
      _refreshInvitations(ref);
      if (issued.emailSent) {
        final sent = s('invite_resent').replaceAll('{email}', issued.email);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$sent ${s('invite_previous_replaced')}')));
      } else {
        await showCsSheet<void>(context, InvitationResult(issued: issued));
      }
    } on ApiError catch (error) {
      if (mounted) {
        _refreshInvitations(ref);
        ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    final item = widget.item;
    final expires = item.isExpired
        ? s('invite_expired')
        : s('invite_expires').replaceAll('{date}', MaterialLocalizations.of(context).formatShortDate(item.expiresAt.toLocal()));
    return Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: CsCard(
        child: Row(children: [
          Expanded(
            child: Column(crossAxisAlignment: CrossAxisAlignment.start, children: [
              Text(item.email, maxLines: 1, overflow: TextOverflow.ellipsis, style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w600)),
              const SizedBox(height: 2),
              Text('${s('role_${item.role}')} · $expires', style: TextStyle(fontSize: 12, color: item.isExpired ? c.amber : c.mut)),
            ]),
          ),
          TextButton(
            key: Key('invite_resend_${item.id}'),
            style: TextButton.styleFrom(minimumSize: const Size(48, 48)),
            onPressed: _busy ? null : () => _change(cancel: false),
            child: Text(s('invite_resend')),
          ),
          IconButton(
            key: Key('invite_cancel_${item.id}'),
            tooltip: s('invite_cancel'),
            icon: const Icon(Icons.link_off_outlined),
            onPressed: _busy ? null : _confirmCancellation,
          ),
        ]),
      ),
    );
  }
}
