import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../models/models.dart';
import '../providers.dart';
import 'widgets.dart';

/// Paleta corta de proyectos: el servidor guarda `#RRGGBB`. Cada color lleva su nombre
/// para lectores de pantalla.
const _palette = [
  ('color_blue', '#2A62D6'),
  ('color_green', '#1E9E5C'),
  ('color_amber', '#C97F10'),
  ('color_red', '#D93B34'),
  ('color_indigo', '#6A5AE0'),
  ('color_gray', '#5D6980'),
];

Color _hex(String value) => Color(int.parse('FF${value.substring(1)}', radix: 16));

/// Hoja «Nuevo proyecto». Solo ADMIN y TEAM_LEADER; el servidor fija propietario y empresa.
Future<void> showNewProjectSheet(BuildContext context) => showCsSheet<void>(context, const _ProjectForm());

/// Hoja «Nueva épica» de un proyecto.
Future<void> showNewEpicSheet(BuildContext context, {required String projectId}) =>
    showCsSheet<void>(context, _EpicForm(projectId: projectId));

Future<void> showEditEpicSheet(BuildContext context, Epic epic) =>
    showCsSheet<void>(context, _EpicForm(projectId: epic.projectId, epic: epic));

/// Hoja de confirmación del borrado. Devuelve true si el proyecto se eliminó.
Future<bool?> showDeleteProjectSheet(BuildContext context,
        {required String projectId, required String name, required int epics, required int tickets, required int pending}) =>
    showCsSheet<bool>(
        context, _DeleteProjectForm(projectId: projectId, name: name, epics: epics, tickets: tickets, pending: pending));

class _ProjectForm extends ConsumerStatefulWidget {
  const _ProjectForm();

  @override
  ConsumerState<_ProjectForm> createState() => _ProjectFormState();
}

class _ProjectFormState extends ConsumerState<_ProjectForm> {
  final _formKey = GlobalKey<FormState>();
  final _name = TextEditingController();
  final _description = TextEditingController();
  String _color = _palette.first.$2;
  String? _error;

  @override
  void dispose() {
    _name.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _error = null);
    final s = ref.read(stringsProvider);
    try {
      await ref.read(projectsApiProvider).createProject(name: _name.text, description: _description.text, color: _color);
      refreshApiData(ref);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(s('project_created'))));
      Navigator.of(context).pop();
    } on ApiError catch (error) {
      // Un resultado ambiguo no se repite solo: se reconsulta la lista.
      refreshApiData(ref);
      if (mounted) setState(() => _error = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    return Form(
      key: _formKey,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s('project_new'), subtitle: s('project_new_sub')),
        const SizedBox(height: 16),
        TextFormField(
          key: const Key('project_name'),
          controller: _name,
          autofocus: true,
          maxLength: 255,
          textInputAction: TextInputAction.next,
          decoration: InputDecoration(labelText: s('project_name')),
          validator: (v) => v == null || v.trim().isEmpty ? s('required') : null,
        ),
        const SizedBox(height: 4),
        TextFormField(
          key: const Key('project_description'),
          controller: _description,
          maxLength: 1000,
          maxLines: 3,
          minLines: 2,
          decoration: InputDecoration(labelText: s('project_description')),
        ),
        const SizedBox(height: 8),
        Text(s('project_color'), style: TextStyle(fontSize: 12, fontWeight: FontWeight.w700, color: c.mut)),
        const SizedBox(height: 8),
        Wrap(spacing: 10, runSpacing: 10, children: [
          for (final (label, hex) in _palette)
            Semantics(
              button: true,
              selected: _color == hex,
              label: s(label),
              child: InkResponse(
                key: Key('project_color_$hex'),
                onTap: () => setState(() => _color = hex),
                radius: 26,
                child: Container(
                  width: 44,
                  height: 44,
                  alignment: Alignment.center,
                  decoration: BoxDecoration(
                    color: _hex(hex),
                    borderRadius: BorderRadius.circular(12),
                    border: Border.all(color: _color == hex ? c.ink : Colors.transparent, width: 2.5),
                  ),
                  child: _color == hex ? const Icon(Icons.check, color: Colors.white) : null,
                ),
              ),
            ),
        ]),
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, key: const Key('project_error'), style: TextStyle(color: c.red, fontSize: 13)),
        ],
        const SizedBox(height: 18),
        CsMutationButton(key: const Key('project_create'), icon: Icons.add, onPressed: _create, child: Text(s('project_create'))),
      ]),
    );
  }
}

class _EpicForm extends ConsumerStatefulWidget {
  const _EpicForm({required this.projectId, this.epic});
  final String projectId;
  final Epic? epic;

  @override
  ConsumerState<_EpicForm> createState() => _EpicFormState();
}

class _EpicFormState extends ConsumerState<_EpicForm> {
  final _formKey = GlobalKey<FormState>();
  late final _title = TextEditingController(text: widget.epic?.name);
  late final _description = TextEditingController(text: widget.epic?.description);
  String? _error;

  @override
  void dispose() {
    _title.dispose();
    _description.dispose();
    super.dispose();
  }

  Future<void> _create() async {
    if (!_formKey.currentState!.validate()) return;
    setState(() => _error = null);
    final s = ref.read(stringsProvider);
    try {
      final api = ref.read(projectsApiProvider);
      final epic = widget.epic;
      if (epic == null) {
        await api.createEpic(projectId: widget.projectId, title: _title.text, description: _description.text);
      } else {
        await api.updateEpic(epic.id, title: _title.text.trim(), description: _description.text.trim());
      }
      if (!mounted) return;
      refreshApiData(ref);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(s(epic == null ? 'epic_created' : 'changes_saved'))));
      Navigator.of(context).pop();
    } on ApiError catch (error) {
      if (mounted) {
        refreshApiData(ref);
        setState(() => _error = error.message);
      }
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    return Form(
      key: _formKey,
      child: Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
        SheetTitle(s(widget.epic == null ? 'epic_new' : 'epic_edit'),
            subtitle: widget.epic == null ? s('epic_new_sub') : null),
        const SizedBox(height: 16),
        TextFormField(
          key: const Key('epic_title'),
          controller: _title,
          autofocus: true,
          maxLength: 255,
          textInputAction: TextInputAction.next,
          decoration: InputDecoration(labelText: s('epic_title')),
          validator: (v) => v == null || v.trim().isEmpty ? s('required') : null,
        ),
        const SizedBox(height: 4),
        TextFormField(
          key: const Key('epic_description'),
          controller: _description,
          maxLength: 2000,
          maxLines: 3,
          minLines: 2,
          decoration: InputDecoration(labelText: s('project_description')),
        ),
        if (_error != null) ...[
          const SizedBox(height: 12),
          Text(_error!, key: const Key('epic_error'), style: TextStyle(color: c.red, fontSize: 13)),
        ],
        const SizedBox(height: 18),
        CsMutationButton(key: const Key('epic_create'), icon: widget.epic == null ? Icons.add : Icons.check,
            onPressed: _create, child: Text(s(widget.epic == null ? 'epic_create' : 'save'))),
      ]),
    );
  }
}

class _DeleteProjectForm extends ConsumerStatefulWidget {
  const _DeleteProjectForm(
      {required this.projectId, required this.name, required this.epics, required this.tickets, required this.pending});
  final String projectId, name;
  final int epics, tickets, pending;

  @override
  ConsumerState<_DeleteProjectForm> createState() => _DeleteProjectFormState();
}

class _DeleteProjectFormState extends ConsumerState<_DeleteProjectForm> {
  final _typed = TextEditingController();
  String? _error;

  @override
  void dispose() {
    _typed.dispose();
    super.dispose();
  }

  bool get _confirmed => _typed.text.trim() == widget.name;

  Future<void> _delete() async {
    if (!_confirmed) return;
    setState(() => _error = null);
    try {
      await ref.read(projectsApiProvider).deleteProject(widget.projectId);
      refreshApiData(ref);
      if (mounted) Navigator.of(context).pop(true);
    } on ApiError catch (error) {
      // Resultado ambiguo: se reconsulta, y el servidor dirá si el proyecto sigue existiendo.
      refreshApiData(ref);
      if (mounted) setState(() => _error = error.message);
    }
  }

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final c = cs(context);
    final warning = s('project_delete_warning')
        .replaceAll('{epics}', '${widget.epics}')
        .replaceAll('{tickets}', '${widget.tickets}')
        .replaceAll('{pending}', '${widget.pending}');
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SheetTitle(s('project_delete'), subtitle: widget.name),
      const SizedBox(height: 12),
      Text(warning, key: const Key('delete_warning'), style: TextStyle(color: c.red, fontSize: 13, height: 1.45)),
      const SizedBox(height: 16),
      TextField(
        key: const Key('delete_confirm_name'),
        controller: _typed,
        autocorrect: false,
        enableSuggestions: false,
        onChanged: (_) => setState(() {}),
        decoration: InputDecoration(labelText: s('project_delete_type').replaceAll('{name}', widget.name)),
      ),
      if (_error != null) ...[
        const SizedBox(height: 12),
        Text(_error!, key: const Key('delete_error'), style: TextStyle(color: c.red, fontSize: 13)),
      ],
      const SizedBox(height: 18),
      CsMutationButton(
        key: const Key('delete_confirm'),
        icon: Icons.delete_outline,
        enabled: _confirmed,
        style: FilledButton.styleFrom(backgroundColor: c.red, foregroundColor: Colors.white),
        onPressed: _delete,
        child: Text(s('project_delete')),
      ),
      TextButton(onPressed: () => Navigator.of(context).pop(false), child: Text(s('cancel'))),
    ]);
  }
}
