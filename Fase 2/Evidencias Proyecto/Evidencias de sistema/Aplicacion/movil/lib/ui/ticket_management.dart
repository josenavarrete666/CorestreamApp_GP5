import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../data/api_repository.dart';
import '../data/repository.dart';
import '../models/models.dart';
import '../providers.dart';
import 'ticket_sheets.dart';
import 'widgets.dart';

enum _TicketAction { edit, move, subtasks, remove }

class TicketManagementMenu extends ConsumerWidget {
  const TicketManagementMenu(
      {super.key, required this.detail, required this.repository});

  final TicketDetail detail;
  final ApiRepository repository;

  Future<void> _select(
      BuildContext context, WidgetRef ref, _TicketAction action) async {
    final s = ref.read(stringsProvider);
    final ticket = detail.ticket;
    switch (action) {
      case _TicketAction.edit:
        await showEditTicketSheet(context, epic: detail.epic, ticket: ticket);
      case _TicketAction.move:
        await showCsSheet<void>(
            context, _MoveTicket(detail: detail, repository: repository));
      case _TicketAction.subtasks:
        await showCsSheet<void>(context,
            _SubtaskManager(ticketId: ticket.id, repository: repository));
      case _TicketAction.remove:
        final removed = await showPermanentDeleteDialog(
          context,
          title: s('ticket_delete'),
          detail: s('ticket_delete_warning').replaceAll('{name}', ticket.title),
          remove: () => repository.deleteTicket(ticket.id),
        );
        if (removed == true && context.mounted) {
          ScaffoldMessenger.of(context)
              .showSnackBar(SnackBar(content: Text(s('ticket_deleted'))));
          Navigator.of(context).maybePop();
        }
    }
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    final permissions = detail.permissions;
    return PopupMenuButton<_TicketAction>(
      tooltip: s('ticket_actions'),
      onSelected: (action) => _select(context, ref, action),
      itemBuilder: (_) => [
        if (permissions.canEdit) ...[
          PopupMenuItem(
              value: _TicketAction.edit, child: Text(s('ticket_edit'))),
          PopupMenuItem(
              value: _TicketAction.move, child: Text(s('ticket_move'))),
        ],
        if (permissions.canEditSubtasks)
          PopupMenuItem(
              value: _TicketAction.subtasks, child: Text(s('subtask_manage'))),
        if (permissions.canDelete)
          PopupMenuItem(
              value: _TicketAction.remove, child: Text(s('ticket_delete'))),
      ],
    );
  }
}

class _MoveTicket extends ConsumerStatefulWidget {
  const _MoveTicket({required this.detail, required this.repository});
  final TicketDetail detail;
  final ApiRepository repository;

  @override
  ConsumerState<_MoveTicket> createState() => _MoveTicketState();
}

class _MoveTicketState extends ConsumerState<_MoveTicket> {
  String? _destination;

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    return AsyncView<Board>(
      value: ref.watch(boardProvider(widget.detail.project.id)),
      builder: (board) {
        final epics = board.epics
            .map((item) => item.epic)
            .where((epic) => epic.id != widget.detail.epic.id)
            .toList();
        final selected =
            epics.any((epic) => epic.id == _destination) ? _destination : null;
        return Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SheetTitle(s('ticket_move'), subtitle: widget.detail.ticket.title),
            if (epics.isEmpty)
              Text(s('ticket_move_empty'))
            else ...[
              DropdownButtonFormField<String>(
                key: ValueKey(epics.map((epic) => epic.id).join('|')),
                initialValue: selected,
                isExpanded: true,
                decoration: InputDecoration(labelText: s('epic_destination')),
                items: [
                  for (final epic in epics)
                    DropdownMenuItem(value: epic.id, child: Text(epic.name))
                ],
                onChanged: (value) => setState(() => _destination = value),
              ),
              const SizedBox(height: 16),
              CsMutationButton(
                icon: Icons.drive_file_move_outline,
                enabled: selected != null,
                child: Text(s('ticket_move')),
                onPressed: () async {
                  if (selected == null) return;
                  await widget.repository
                      .moveTicket(widget.detail.ticket.id, selected);
                  if (context.mounted) Navigator.of(context).pop();
                },
              ),
            ],
          ],
        );
      },
    );
  }
}

class _SubtaskManager extends ConsumerWidget {
  const _SubtaskManager({required this.ticketId, required this.repository});
  final String ticketId;
  final ApiRepository repository;

  void _edit(BuildContext context, Subtask? subtask) => showCsSheet<void>(
      context,
      _SubtaskEditor(
          ticketId: ticketId, repository: repository, subtask: subtask));

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    return AsyncView<TicketDetail>(
      value: ref.watch(ticketDetailProvider(ticketId)),
      builder: (detail) => Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(s('subtask_manage'), subtitle: detail.ticket.title),
          if (!detail.permissions.canEditSubtasks)
            Text(s('view_only'))
          else ...[
            for (final subtask in detail.ticket.subtasks)
              ListTile(
                title: Text(subtask.title),
                leading:
                    Icon(subtask.done ? Icons.task_alt : Icons.circle_outlined),
                trailing: const Icon(Icons.edit_outlined),
                onTap: () => _edit(context, subtask),
              ),
            FilledButton.icon(
              onPressed: () => _edit(context, null),
              icon: const Icon(Icons.add),
              label: Text(s('subtask_new')),
            ),
          ],
        ],
      ),
    );
  }
}

class _SubtaskEditor extends ConsumerStatefulWidget {
  const _SubtaskEditor(
      {required this.ticketId, required this.repository, this.subtask});
  final String ticketId;
  final ApiRepository repository;
  final Subtask? subtask;

  @override
  ConsumerState<_SubtaskEditor> createState() => _SubtaskEditorState();
}

class _SubtaskEditorState extends ConsumerState<_SubtaskEditor> {
  final _form = GlobalKey<FormState>();
  late final _title = TextEditingController(text: widget.subtask?.title);

  @override
  void dispose() {
    _title.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final subtask = widget.subtask;
    return Form(
      key: _form,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s(subtask == null ? 'subtask_new' : 'subtask_edit')),
        TextFormField(
          controller: _title,
          autofocus: true,
          maxLength: 255,
          decoration: InputDecoration(labelText: s('subtask_title')),
          validator: (value) =>
              (value?.trim().isEmpty ?? true) ? s('required') : null,
        ),
        const SizedBox(height: 8),
        CsMutationButton(
          child: Text(s('save')),
          onPressed: () async {
            if (!_form.currentState!.validate()) return;
            await widget.repository.saveSubtask(
                widget.ticketId, _title.text.trim(),
                subtaskId: subtask?.id);
            if (context.mounted) Navigator.of(context).pop();
          },
        ),
        if (subtask != null)
          TextButton(
            onPressed: () async {
              final removed = await showPermanentDeleteDialog(
                context,
                title: s('subtask_delete'),
                detail: s('subtask_delete_warning')
                    .replaceAll('{name}', subtask.title),
                remove: () => widget.repository
                    .deleteSubtask(widget.ticketId, subtask.id),
              );
              if (removed == true && context.mounted) {
                Navigator.of(context).pop();
              }
            },
            child: Text(s('subtask_delete')),
          ),
      ]),
    );
  }
}
