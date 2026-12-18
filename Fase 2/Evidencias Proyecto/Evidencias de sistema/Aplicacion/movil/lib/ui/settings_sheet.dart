import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/config.dart';
import '../core/theme.dart';
import '../data/demo_repository.dart';
import '../models/models.dart';
import '../providers.dart';
import '../services/file_download.dart';
import 'security_settings.dart';
import 'widgets.dart';

/// Estado visible del interruptor de simulación (se sincroniza con el repo).
final _simToggleProvider = StateProvider<bool>((ref) {
  final repo = ref.watch(repositoryProvider);
  return repo is DemoRepository ? repo.simulationEnabled : false;
});

Future<void> showSettingsSheet(BuildContext context, WidgetRef ref) {
  return showCsSheet(
    context,
    Consumer(builder: (ctx, ref, _) {
      final c = cs(ctx);
      final s = ref.watch(stringsProvider);
      final user = ref.watch(authProvider);
      final dark = ref.watch(darkModeProvider);
      final lang = ref.watch(langProvider);
      final repo = ref.watch(repositoryProvider);
      final demoRepo = repo is DemoRepository ? repo : null;

      final roleColor = user == null
          ? c.mut
          : switch (user.role) {
              UserRole.admin => c.acc,
              UserRole.groupLeader => c.indigo,
              UserRole.developer => c.green,
            };

      return Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          SheetTitle(s('settings')),
          if (user != null)
            Row(children: [
              UserAvatar(user, size: 44),
              const SizedBox(width: 12),
              Expanded(child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(user.fullName,
                      style: const TextStyle(fontSize: 15, fontWeight: FontWeight.w700)),
                  const SizedBox(height: 4),
                  CsChip(label: s('role_${ref.watch(apiModeProvider) && user.role == UserRole.groupLeader ? 'TEAM_LEADER' : user.role.wire}'), color: roleColor, dot: false),
                  if (ref.watch(apiModeProvider)) ...[
                    const SizedBox(height: 6),
                    Text(ref.watch(authControllerProvider).profile?.email ?? '', style: TextStyle(fontSize: 12, color: c.mut, height: 1.45)),
                  ],
                  if (ref.watch(companyNameProvider) case final company?) ...[
                    const SizedBox(height: 2),
                    Text('${s('company')}: $company', key: const Key('settings_company'),
                        style: TextStyle(fontSize: 12, color: c.mut, height: 1.45)),
                  ],
                ],
              )),
            ]),
          if (user?.role == UserRole.admin && ref.watch(planProvider) != null)
            _SettingRow(
              key: const Key('settings_plan'),
              label: s('plan_title'),
              sublabel: s(ref.watch(planProvider)!.code == 'PROFESSIONAL' ? 'plan_includes_professional' : 'plan_includes_basic'),
              child: Text(s('plan_${ref.watch(planProvider)!.code}'), style: const TextStyle(fontWeight: FontWeight.w700)),
            ),
          if (user?.role == UserRole.admin && ref.watch(planProvider)?.auditRetentionDays != null)
            _SettingRow(
              key: const Key('settings_audit_retention'),
              label: s('audit_retention_title'),
              sublabel: s('audit_retention_hint'),
              child: Text(s('audit_retention_days').replaceAll('{n}', '${ref.watch(planProvider)!.auditRetentionDays}'),
                  style: const TextStyle(fontWeight: FontWeight.w700)),
            ),
          if (user?.role == UserRole.admin && ref.watch(hasFeatureProvider('audit_export')) &&
              ref.watch(planProvider)?.auditRetentionDays != null)
            // El botón va bajo el texto: en una fila le quitaba el ancho al título en
            // pantallas angostas. En Android no hay descarga y solo se informa.
            Padding(
              key: const Key('settings_audit_export'),
              padding: const EdgeInsets.symmetric(vertical: 8),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(s('audit_export'), style: const TextStyle(fontSize: 14)),
                  Text(
                    ref.watch(fileDownloadSupportedProvider)
                        ? s('audit_export_hint').replaceAll('{n}', '${ref.watch(planProvider)!.auditRetentionDays}')
                        : s('audit_export_web_only'),
                    style: TextStyle(fontSize: 11.5, color: c.faint),
                  ),
                  if (ref.watch(fileDownloadSupportedProvider)) ...[
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      key: const Key('settings_audit_export_button'),
                      icon: const Icon(Icons.download_outlined, size: 18),
                      label: Text(s('audit_choose_format')),
                      onPressed: () async {
                        final format = await showCsSheet<String>(
                          ctx,
                          Column(mainAxisSize: MainAxisSize.min, children: [
                            SheetTitle(s('audit_choose_format')),
                            for (final (format, key, icon) in const [
                              ('ndjson', 'audit_export_download', Icons.verified_outlined),
                              ('csv', 'audit_export_download_csv', Icons.table_view_outlined),
                              ('xlsx', 'audit_export_download_xlsx', Icons.grid_on_outlined),
                            ])
                              _AuditFormat(format: format, label: s(key), icon: icon),
                          ]),
                        );
                        if (format != null && ctx.mounted) await _exportAudit(ctx, ref, format);
                      },
                    ),
                  ],
                ],
              ),
            ),
          const SizedBox(height: 14),
          if (user != null && ref.watch(authControllerProvider).profile?.clientId != null)
            OutlinedButton.icon(
              icon: const Icon(Icons.security_outlined),
              label: Text(s('security_settings')),
              onPressed: () async {
                final auth = ref.read(authControllerProvider.notifier);
                final changed = await showDialog<bool>(context: ctx,
                  builder: (_) => SecuritySettingsDialog(admin: user.role == UserRole.admin));
                if (changed == true && ctx.mounted) {
                  Navigator.pop(ctx);
                  await auth.logout();
                }
              },
            ),
          _SettingRow(
            label: s('theme'),
            child: SegmentedButton<bool>(
              segments: [
                ButtonSegment(value: true, label: Text(s('dark'))),
                ButtonSegment(value: false, label: Text(s('light'))),
              ],
              selected: {dark},
              onSelectionChanged: (v) =>
                  ref.read(darkModeProvider.notifier).set(v.first),
            ),
          ),
          _SettingRow(
            label: s('language'),
            child: SegmentedButton<String>(
              segments: const [
                ButtonSegment(value: 'es', label: Text('Español')),
                ButtonSegment(value: 'en', label: Text('English')),
              ],
              selected: {lang},
              onSelectionChanged: (v) =>
                  ref.read(langProvider.notifier).set(v.first),
            ),
          ),
          if (AppConfig.isDemo && demoRepo != null)
            _SettingRow(
              label: s('push_demo'),
              sublabel: s('push_demo_sub'),
              child: Switch(
                value: ref.watch(_simToggleProvider),
                onChanged: (v) {
                  demoRepo.simulationEnabled = v;
                  ref.read(_simToggleProvider.notifier).state = v;
                },
              ),
            ),
          const SizedBox(height: 16),
          OutlinedButton.icon(
            style: OutlinedButton.styleFrom(foregroundColor: c.red),
            icon: const Icon(Icons.logout),
            label: Text(s('logout')),
            onPressed: () {
              Navigator.pop(ctx);
              ref.read(authControllerProvider.notifier).logout();
            },
          ),
        ],
      );
    }),
  );
}

class _AuditFormat extends StatelessWidget {
  const _AuditFormat({required this.format, required this.label, required this.icon});
  final String format, label;
  final IconData icon;

  @override
  Widget build(BuildContext context) => ListTile(
    key: Key('settings_audit_export_${format}_button'),
    leading: Icon(icon),
    title: Text(label),
    onTap: () => Navigator.of(context).pop(format),
  );
}

class _SettingRow extends StatelessWidget {
  const _SettingRow({super.key, required this.label, this.sublabel, required this.child});

  final String label;
  final String? sublabel;
  final Widget child;

  @override
  Widget build(BuildContext context) {
    final c = cs(context);
    return Padding(
      padding: const EdgeInsets.symmetric(vertical: 8),
      child: Row(
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(label, style: const TextStyle(fontSize: 14)),
                if (sublabel != null)
                  Text(sublabel!, style: TextStyle(fontSize: 11.5, color: c.faint)),
              ],
            ),
          ),
          child,
        ],
      ),
    );
  }
}

/// TRV-08: el servidor decide empresa, plan y periodo; la app solo entrega el archivo.
/// `ndjson`: eventos firmados para un auditor externo; `csv` y `xlsx`: columnas planas para leer.
Future<void> _exportAudit(BuildContext context, WidgetRef ref, String format) async {
  final s = ref.read(stringsProvider);
  final messenger = ScaffoldMessenger.maybeOf(context);
  try {
    final excel = format == 'xlsx';
    final content = await ref.read(apiClientProvider).request('/api/audit/export?format=$format', bytes: excel);
    final today = DateTime.now().toUtc().toIso8601String().substring(0, 10);
    final filename = 'corestream-auditoria-$today.$format';
    final saved = excel
        ? downloadBytesFile(filename, content is List<int> ? content : const <int>[],
            mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')
        : downloadTextFile(filename, content is String ? content : '');
    messenger?.showSnackBar(SnackBar(content: Text(s(saved ? 'audit_export_done' : 'audit_export_web_only'))));
  } catch (_) {
    messenger?.showSnackBar(SnackBar(content: Text(s('audit_export_failed'))));
  }
}
