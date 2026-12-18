import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../data/repository.dart';
import '../models/models.dart';
import '../providers.dart';
import 'project_sheets.dart';
import 'ticket_detail_screen.dart';
import 'ticket_sheets.dart';
import 'floating_nav_bar.dart';
import 'widgets.dart';

// ------------------------------------------------------------ lista proyectos

class ProjectsScreen extends ConsumerStatefulWidget {
  const ProjectsScreen({super.key});

  @override
  ConsumerState<ProjectsScreen> createState() => _ProjectsScreenState();
}

class _ProjectsScreenState extends ConsumerState<ProjectsScreen> {
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final projects = ref.watch(projectsProvider);
    final s = ref.watch(stringsProvider);
    // Crear proyectos es de ADMIN y TEAM_LEADER y solo existe contra el backend real.
    final canCreate = ref.watch(apiModeProvider) && (ref.watch(authProvider)?.isLead ?? false);
    return AsyncView<List<ProjectSummary>>(
      value: projects,
      keepData: true,
      builder: (list) {
        final matches = list.where((item) => item.project.name.toLowerCase().contains(_query)).toList();
        return RefreshIndicator(
        onRefresh: () { refreshApiData(ref); return ref.refresh(projectsProvider.future); },
        child: ListView(
          key: const PageStorageKey('projects_list'),
          physics: const AlwaysScrollableScrollPhysics(),
          padding: EdgeInsets.fromLTRB(16, 8, 16, floatingNavInset(context)),
          children: [
            if (canCreate)
              Padding(
                padding: const EdgeInsets.only(bottom: 14),
                child: FilledButton.icon(
                  key: const Key('project_new'),
                  icon: const Icon(Icons.add),
                  label: Text(s('project_new')),
                  onPressed: () => showNewProjectSheet(context),
                ),
              ),
            if (list.length > 1 || _query.isNotEmpty)
              ListSearchField(label: s('search_projects'), onChanged: (value) => setState(() => _query = value)),
            if (list.isEmpty)
              Padding(
                padding: const EdgeInsets.symmetric(vertical: 12),
                child: Text(s(canCreate ? 'projects_empty_cta' : 'empty_applications'), key: const Key('projects_empty'),
                    style: TextStyle(color: cs(context).mut)),
              ),
            if (list.isNotEmpty && matches.isEmpty) EmptyState(s('search_empty'), icon: Icons.search_off),
            for (final item in matches) ...[
              ProjectCard(summary: item),
              const SizedBox(height: 10),
            ],
          ],
        ),
      );
      },
    );
  }
}

class ProjectCard extends ConsumerWidget {
  const ProjectCard({super.key, required this.summary});
  final ProjectSummary summary;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = cs(context);
    final s = ref.watch(stringsProvider);
    final p = summary;
    return CsCard(
      onTap: () => Navigator.of(context).push(
          MaterialPageRoute(builder: (_) => BoardScreen(projectId: p.project.id))),
      child: Row(
        children: [
          Container(
            width: 42,
            height: 42,
            alignment: Alignment.center,
            decoration: BoxDecoration(
                color: p.project.color, borderRadius: BorderRadius.circular(13)),
            child: p.project.code.isEmpty ? const Icon(Icons.folder_outlined, color: Colors.white) : Text(p.project.code,
                style: const TextStyle(
                    color: Colors.white, fontWeight: FontWeight.w800, fontSize: 15)),
          ),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(p.project.name,
                    style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700)),
                const SizedBox(height: 3),
                Text.rich(
                  TextSpan(
                    style: TextStyle(fontSize: 12, color: c.mut),
                    children: [
                      TextSpan(text: '${p.epicsCount} ${s(p.epicsCount == 1 ? 'epic_singular' : 'epics')} · ${p.pending} ${s('pending')}'),
                      if (p.overdue > 0)
                        TextSpan(
                            text: ' · ${p.overdue} ${s('overdue')}',
                            style: TextStyle(color: c.red, fontWeight: FontWeight.w700)),
                    ],
                  ),
                ),
                const SizedBox(height: 8),
                ProgressBar(p.progress),
              ],
            ),
          ),
          const SizedBox(width: 10),
          Text('${(p.progress * 100).round()}%',
              style: TextStyle(fontSize: 12, color: c.mut, fontWeight: FontWeight.w600)),
        ],
      ),
    );
  }
}

// ------------------------------------------------------------------- tablero

class BoardScreen extends ConsumerWidget {
  const BoardScreen({super.key, required this.projectId});
  final String projectId;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final c = cs(context);
    final s = ref.watch(stringsProvider);
    final board = ref.watch(boardProvider(projectId));
    final me = ref.watch(authProvider);
    final api = ref.watch(apiModeProvider);
    final canManage = api && (me?.isLead ?? false);
    final canDelete = api && me?.role == UserRole.admin;
    final current = board.valueOrNull;

    return Scaffold(
      appBar: AppBar(
        title: Text(current?.project.name ?? ''),
        actions: [
          if (canDelete && current != null)
            PopupMenuButton<String>(
              key: const Key('board_menu'),
              tooltip: s('project_actions'),
              onSelected: (_) async {
                final total = current.epics.fold<int>(0, (sum, e) => sum + e.tickets.length);
                final done = current.epics.fold<int>(0, (sum, e) => sum + e.done);
                final deleted = await showDeleteProjectSheet(context,
                    projectId: projectId, name: current.project.name,
                    epics: current.epics.length, tickets: total, pending: total - done);
                if (deleted == true && context.mounted) Navigator.of(context).pop();
              },
              itemBuilder: (_) => [
                PopupMenuItem(value: 'delete', key: const Key('board_delete'), child: Text(s('project_delete'))),
              ],
            ),
        ],
      ),
      body: AsyncView<Board>(
        value: board,
        keepData: true,
        builder: (b) => b.epics.isEmpty && !canManage ? EmptyState(s('no_epics'), icon: Icons.folder_open_outlined) : RefreshIndicator(
          onRefresh: () { refreshApiData(ref); return ref.refresh(boardProvider(projectId).future); },
          child: ListView(
            key: PageStorageKey('board_$projectId'),
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
            children: [
              if (canManage)
                Padding(
                  padding: const EdgeInsets.only(bottom: 14),
                  child: FilledButton.icon(
                    key: const Key('epic_new'),
                    icon: const Icon(Icons.add),
                    label: Text(s('epic_new')),
                    onPressed: () => showNewEpicSheet(context, projectId: projectId),
                  ),
                ),
              if (b.epics.isEmpty)
                Padding(
                  padding: const EdgeInsets.symmetric(vertical: 12),
                  child: Text(s('epics_empty_cta'), key: const Key('epics_empty'), style: TextStyle(color: c.mut)),
                ),
              for (final (index, e) in b.epics.indexed) ...[
                CsCard(
                  key: ValueKey(e.epic.id),
                  padding: const EdgeInsets.all(0),
                  child: Column(
                    crossAxisAlignment: CrossAxisAlignment.stretch,
                    children: [
                      Padding(
                        padding: const EdgeInsets.all(14),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.start,
                          children: [
                            Row(
                              children: [
                                Expanded(child: Text(e.epic.name,
                                  style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700))),
                                if (canManage)
                                  _EpicMenu(epic: e, index: index, count: b.epics.length, canDelete: canDelete),
                              ],
                            ),
                            const SizedBox(height: 3),
                            Text(
                              '${e.done} ${s('of')} ${e.tickets.length} ${s(e.tickets.length == 1 ? 'ticket_singular' : 'tickets')} · ${(e.progress * 100).round()}%',
                              style: TextStyle(fontSize: 12, color: c.mut),
                            ),
                            const SizedBox(height: 8),
                            ProgressBar(e.progress),
                          ],
                        ),
                      ),
                      Divider(height: 1, color: c.line.withValues(alpha: 0.6)),
                      Padding(
                        padding: const EdgeInsets.all(12),
                        child: Column(
                          crossAxisAlignment: CrossAxisAlignment.stretch,
                          children: [
                            for (final t in e.tickets) ...[
                              TicketRow(
                                t,
                                onTap: () => Navigator.of(context).push(MaterialPageRoute(
                                    builder: (_) => TicketDetailScreen(ticketId: t.id))),
                              ),
                              const SizedBox(height: 8),
                            ],
                            if (me != null && me.isLead)
                              OutlinedButton.icon(
                                onPressed: () =>
                                    showNewTicketSheet(context, ref, epic: e.epic),
                                icon: const Icon(Icons.add, size: 18),
                                label: Text(s('new_ticket')),
                              ),
                          ],
                        ),
                      ),
                    ],
                  ),
                ),
                const SizedBox(height: 12),
              ],
            ],
          ),
        ),
      ),
    );
  }
}

enum _EpicAction { edit, up, down, remove }

class _EpicMenu extends ConsumerStatefulWidget {
  const _EpicMenu({required this.epic, required this.index, required this.count, required this.canDelete});
  final EpicBoard epic;
  final int index, count;
  final bool canDelete;

  @override
  ConsumerState<_EpicMenu> createState() => _EpicMenuState();
}

class _EpicMenuState extends ConsumerState<_EpicMenu> {
  bool _busy = false;

  Future<void> _select(_EpicAction action) async {
    final item = widget.epic;
    final s = ref.read(stringsProvider);
    final api = ref.read(projectsApiProvider);
    if (action == _EpicAction.edit) {
      await showEditEpicSheet(context, item.epic);
      return;
    }
    setState(() => _busy = true);
    try {
      if (action == _EpicAction.remove) {
        await showPermanentDeleteDialog(
          context, title: s('epic_delete'),
          detail: s('epic_delete_warning').replaceAll('{name}', item.epic.name)
              .replaceAll('{visible}', '${item.tickets.length}'),
          remove: () => api.deleteEpic(item.epic.id),
        );
      } else {
        await api.reorderEpic(item.epic.id, widget.index + (action == _EpicAction.up ? -1 : 1));
      }
    } on ApiError catch (error) {
      if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(error.message)));
    } finally {
      if (mounted) {
        refreshApiData(ref);
        setState(() => _busy = false);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    return PopupMenuButton<_EpicAction>(
      tooltip: s('epic_actions'),
      enabled: !_busy,
      onSelected: _select,
      itemBuilder: (_) => [
        PopupMenuItem(value: _EpicAction.edit, child: Text(s('epic_edit'))),
        if (widget.index > 0) PopupMenuItem(value: _EpicAction.up, child: Text(s('epic_up'))),
        if (widget.index < widget.count - 1) PopupMenuItem(value: _EpicAction.down, child: Text(s('epic_down'))),
        if (widget.canDelete) PopupMenuItem(value: _EpicAction.remove, child: Text(s('epic_delete'))),
      ],
    );
  }
}
