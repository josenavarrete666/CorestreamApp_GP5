/// Bottom sheets de acciones sobre tickets: asignar, completar con PR,
/// plantear pregunta, reanudar, redirigir y crear ticket.
library;

import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_repository.dart';
import '../models/models.dart';
import '../providers.dart';
import 'widgets.dart';

// ------------------------------------------------------------ selector de user

class UserPicker extends ConsumerWidget {
  const UserPicker({
    super.key,
    required this.selected,
    required this.onSelect,
    this.excludeUserId,
  });

  final String? selected;
  final ValueChanged<String> onSelect;
  final String? excludeUserId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = cs(context);
    final users = ref.watch(usersProvider);
    final s = ref.watch(stringsProvider);
    return AsyncView<List<User>>(value: users, builder: (values) {
    final list = values
        .where((u) => u.role != UserRole.admin && u.id != excludeUserId && u.isActive)
        .toList();
    if (list.isEmpty) return EmptyState(s('no_users'), icon: Icons.people_outline);
    return Column(
      children: [
        for (final u in list)
          InkWell(
            borderRadius: BorderRadius.circular(12),
            onTap: () => onSelect(u.id),
            child: Container(
              padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 9),
              decoration: BoxDecoration(
                borderRadius: BorderRadius.circular(12),
                color: selected == u.id ? c.accSoft : null,
                border: Border.all(
                    color: selected == u.id ? c.acc : Colors.transparent),
              ),
              child: Row(
                children: [
                  UserAvatar(u, size: 36),
                  const SizedBox(width: 11),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(u.fullName,
                            style: const TextStyle(
                                fontSize: 14, fontWeight: FontWeight.w600)),
                        if (u.specialty != null)
                          Text(u.specialty!,
                              maxLines: 1,
                              overflow: TextOverflow.ellipsis,
                              style: TextStyle(fontSize: 12, color: c.mut)),
                      ],
                    ),
                  ),
                  if (selected == u.id) Icon(Icons.check, color: c.acc, size: 20),
                ],
              ),
            ),
          ),
      ],
    ); });
  }
}

// ------------------------------------------------------------------- asignar

Future<void> showAssignSheet(BuildContext context, WidgetRef ref, Ticket ticket) {
  final s = ref.read(stringsProvider);
  String? picked;
  return showCsSheet(
    context,
    StatefulBuilder(
      builder: (ctx, setState) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(
            ticket.assigneeId == null ? s('assign') : s('reassign'),
            subtitle: '“${ticket.title}”\n${s('assign_sub')}',
          ),
          UserPicker(selected: picked, onSelect: (id) => setState(() => picked = id)),
          const SizedBox(height: 14),
          Row(
            children: [
              Expanded(
                child: OutlinedButton(
                  onPressed: () => Navigator.pop(ctx),
                  child: Text(s('cancel')),
                ),
              ),
              const SizedBox(width: 10),
              Expanded(
                child: CsMutationButton(
                  enabled: picked != null,
                  onPressed: () async {
                          await ref
                              .read(repositoryProvider)
                              .assignTicket(ticket.id, picked!);
                          if (ctx.mounted) Navigator.pop(ctx);
                        },
                  child: Text(s('confirm')),
                ),
              ),
            ],
          ),
        ],
      ),
    ),
  );
}

// ------------------------------------------------------------------ completar

Future<void> showCompleteSheet(BuildContext context, WidgetRef ref, Ticket ticket) {
  final s = ref.read(stringsProvider);
  final controller = TextEditingController();
  String? error;
  return showCsSheet(
    context,
    StatefulBuilder(
      builder: (ctx, setState) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(s('complete'), subtitle: s(ref.read(apiModeProvider) ? 'complete_api_sub' : 'complete_sub')),
          TextField(
            controller: controller,
            autofocus: true,
            keyboardType: TextInputType.url,
            decoration: InputDecoration(
              labelText: s('pr_link'),
              hintText: 'https://github.com/wellq/portal/pull/431',
              errorText: error,
            ),
          ),
          const SizedBox(height: 14),
          CsMutationButton(
            style: FilledButton.styleFrom(backgroundColor: cs(ctx).green),
            icon: Icons.check,
            child: Text(s('complete')),
            onPressed: () async {
              final url = controller.text.trim();
              if ((!ref.read(apiModeProvider) || url.isNotEmpty) && !prLinkPattern.hasMatch(url)) {
                setState(() => error = s('pr_invalid'));
                return;
              }
              await ref.read(repositoryProvider).completeTicket(ticket.id, url);
              if (ctx.mounted) Navigator.pop(ctx);
            },
          ),
        ],
      ),
    ),
  );
}

// ------------------------------------------------- pregunta / reanudar (texto)

Future<void> _showTextActionSheet(
  BuildContext context,
  WidgetRef ref, {
  required String title,
  required String subtitle,
  required String hint,
  required String cta,
  required Color ctaColor,
  required IconData icon,
  int minLength = 10,
  required Future<void> Function(String text) onSubmit,
}) {
  final s = ref.read(stringsProvider);
  final controller = TextEditingController();
  String? error;
  return showCsSheet(
    context,
    StatefulBuilder(
      builder: (ctx, setState) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(title, subtitle: subtitle),
          TextField(
            controller: controller,
            autofocus: true,
            maxLines: 3,
            maxLength: ref.read(apiModeProvider) ? 2000 : 500,
            decoration: InputDecoration(hintText: hint, errorText: error),
          ),
          const SizedBox(height: 6),
          CsMutationButton(
            style: FilledButton.styleFrom(backgroundColor: ctaColor),
            icon: icon,
            child: Text(cta),
            onPressed: () async {
              final text = controller.text.trim();
              if (text.length < minLength) {
                setState(() => error = '${s('min_chars')} $minLength');
                return;
              }
              await onSubmit(text);
              if (ctx.mounted) Navigator.pop(ctx);
            },
          ),
        ],
      ),
    ),
  );
}

Future<void> showQuestionSheet(BuildContext context, WidgetRef ref, Ticket ticket) {
  final s = ref.read(stringsProvider);
  return _showTextActionSheet(
    context, ref,
    title: s('raise_q'),
    subtitle: s('q_sub'),
    hint: s('q_ph'),
    cta: s('send'),
    ctaColor: cs(context).amber,
    icon: Icons.help_outline,
    onSubmit: (text) => ref.read(repositoryProvider).raiseQuestion(ticket.id, text),
  );
}

Future<void> showResumeSheet(BuildContext context, WidgetRef ref, Ticket ticket) {
  final s = ref.read(stringsProvider);
  return _showTextActionSheet(
    context, ref,
    title: s('resume'),
    subtitle: s('rs_sub'),
    hint: '…',
    cta: s('resume'),
    ctaColor: cs(context).green,
    icon: Icons.play_arrow,
    minLength: ref.read(apiModeProvider) ? 5 : 1,
    onSubmit: (text) => ref.read(repositoryProvider).resolveQuestion(ticket.id, text),
  );
}

// ----------------------------------------------------------------- redirigir

Future<void> showRedirectSheet(BuildContext context, WidgetRef ref, Ticket ticket) {
  final s = ref.read(stringsProvider);
  final me = ref.read(authProvider);
  final controller = TextEditingController();
  String? picked;
  String? error;
  return showCsSheet(
    context,
    StatefulBuilder(
      builder: (ctx, setState) => Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(s('redirect'), subtitle: s('rd_sub')),
          UserPicker(
            selected: picked,
            excludeUserId: me?.id,
            onSelect: (id) => setState(() => picked = id),
          ),
          const SizedBox(height: 10),
          TextField(
            controller: controller,
            maxLines: 2,
            maxLength: ref.read(apiModeProvider) ? 1000 : 500,
            decoration: InputDecoration(labelText: s('rd_reason'), errorText: error),
          ),
          const SizedBox(height: 6),
          CsMutationButton(
            style: FilledButton.styleFrom(backgroundColor: cs(ctx).indigo),
            icon: Icons.swap_horiz,
            enabled: picked != null,
            onPressed: () async {
              final reason = controller.text.trim();
              if (picked == null) return;
              if (reason.length < 10) {
                setState(() => error = s('q_short'));
                return;
              }
              await ref.read(repositoryProvider).redirectTicket(ticket.id, picked!, reason);
              if (ctx.mounted) {
                Navigator.pop(ctx); // cierra el sheet
                Navigator.of(context).maybePop(); // vuelve del detalle
              }
            },
            child: Text(s('confirm')),
          ),
        ],
      ),
    ),
  );
}

// --------------------------------------------------------------- nuevo ticket

Future<void> showNewTicketSheet(BuildContext context, WidgetRef ref, {required Epic epic}) =>
    showCsSheet<void>(context, _TicketForm(epic: epic));

Future<void> showEditTicketSheet(BuildContext context, {required Epic epic, required Ticket ticket}) =>
    showCsSheet<void>(context, _TicketForm(epic: epic, ticket: ticket));

class _TicketForm extends ConsumerStatefulWidget {
  const _TicketForm({required this.epic, this.ticket});

  final Epic epic;
  final Ticket? ticket;

  @override
  ConsumerState<_TicketForm> createState() => _TicketFormState();
}

class _TicketFormState extends ConsumerState<_TicketForm> {
  final _form = GlobalKey<FormState>();
  late final _title = TextEditingController(text: widget.ticket?.title);
  late final _description = TextEditingController(text: widget.ticket?.description);
  final _estimate = TextEditingController();
  late TicketPriority _priority = widget.ticket?.priority ?? TicketPriority.medium;
  DateTime? _dueDate;
  String? _assignee;

  @override
  void dispose() {
    _title.dispose();
    _description.dispose();
    _estimate.dispose();
    super.dispose();
  }

  Future<void> _save() async {
    if (!_form.currentState!.validate()) return;
    final repo = ref.read(repositoryProvider);
    final ticket = widget.ticket;
    final description = _description.text.trim();
    final minutes = int.tryParse(_estimate.text.trim());
    if (repo is ApiRepository && ticket != null) {
      await repo.updateTicket(ticket.id, title: _title.text.trim(),
          description: description, priority: _priority);
    } else if (repo is ApiRepository && (description.isNotEmpty || _dueDate != null || minutes != null)) {
      await repo.createTicketWithDetails(
        epicId: widget.epic.id, title: _title.text, priority: _priority, assigneeId: _assignee,
        description: description.isEmpty ? null : description,
        dueDate: _dueDate, estimatedSeconds: minutes == null ? null : minutes * 60,
      );
    } else {
      await repo.createTicket(epicId: widget.epic.id, title: _title.text.trim(),
          priority: _priority, assigneeId: _assignee);
    }
    if (mounted) Navigator.pop(context);
  }

  Future<void> _pickDate() async {
    final now = DateTime.now();
    final day = await showDatePicker(
      context: context, initialDate: _dueDate ?? now,
      firstDate: DateUtils.dateOnly(now), lastDate: DateTime(now.year + 5, 12, 31),
    );
    if (mounted && day != null) setState(() => _dueDate = DateTime(day.year, day.month, day.day, 23, 59, 59));
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final api = ref.watch(apiModeProvider);
    final editing = widget.ticket != null;
    final due = _dueDate;
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s(editing ? 'ticket_edit' : 'new_ticket'), subtitle: widget.epic.name),
        TextFormField(
          controller: _title, autofocus: true, maxLength: api ? 255 : 120,
          textInputAction: TextInputAction.next,
          decoration: InputDecoration(labelText: s('nt_title')),
          validator: (value) => (value?.trim().length ?? 0) < (api ? 1 : 5) ? s('nt_short') : null,
        ),
        const SizedBox(height: 8),
        DropdownButtonFormField<TicketPriority>(
          initialValue: _priority,
          decoration: InputDecoration(labelText: s('priority')),
          items: [
            for (final p in TicketPriority.values)
              DropdownMenuItem(value: p, child: Text(s('p_${p.wire}'))),
          ],
          onChanged: (value) => setState(() => _priority = value ?? TicketPriority.medium),
        ),
        if (!editing)
          ExpansionTile(
            tilePadding: EdgeInsets.zero,
            title: Text(s('assignee')),
            subtitle: Text(ref.watch(repositoryProvider).userById(_assignee)?.fullName ?? s('unassigned')),
            children: [UserPicker(selected: _assignee, onSelect: (id) =>
                setState(() => _assignee = _assignee == id ? null : id))],
          ),
        if (api)
          ExpansionTile(
            initiallyExpanded: editing,
            maintainState: true,
            tilePadding: EdgeInsets.zero,
            title: Text(s('ticket_more_details')),
            expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              TextFormField(
                controller: _description, minLines: 2, maxLines: 4, maxLength: 10000,
                decoration: InputDecoration(labelText: s('description')),
              ),
              if (!editing) ...[
                ListTile(
                  contentPadding: EdgeInsets.zero,
                  leading: const Icon(Icons.event_outlined),
                  title: Text(s('due')),
                  subtitle: due == null ? null : Text(MaterialLocalizations.of(context).formatMediumDate(due)),
                  trailing: due == null ? null : IconButton(
                    tooltip: s('clear_date'), icon: const Icon(Icons.clear),
                    onPressed: () => setState(() => _dueDate = null),
                  ),
                  onTap: _pickDate,
                ),
                TextFormField(
                  controller: _estimate, keyboardType: TextInputType.number, maxLength: 7,
                  decoration: InputDecoration(labelText: s('estimate_minutes')),
                  validator: (value) {
                    final text = value?.trim() ?? '';
                    final number = int.tryParse(text);
                    return text.isNotEmpty && (number == null || number < 0) ? s('invalid_minutes') : null;
                  },
                ),
              ],
            ],
          ),
        const SizedBox(height: 12),
        CsMutationButton(icon: editing ? Icons.check : Icons.add, onPressed: _save, child: Text(s('save'))),
      ]),
    );
  }
}
