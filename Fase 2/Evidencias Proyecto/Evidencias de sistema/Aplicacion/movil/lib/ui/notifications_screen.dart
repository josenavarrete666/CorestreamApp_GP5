import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/i18n.dart';
import '../core/theme.dart';
import '../models/models.dart';
import '../providers.dart';
import 'notification_navigation.dart';
import 'widgets.dart';

class NotificationsScreen extends ConsumerStatefulWidget {
  const NotificationsScreen({super.key});
  @override
  ConsumerState<NotificationsScreen> createState() => _NotificationsScreenState();
}

class _NotificationsScreenState extends ConsumerState<NotificationsScreen> {
  bool _busy = false;
  bool _onlyUnread = false;

  Future<void> _action(Future<void> Function() action) async {
    if (_busy) return;
    setState(() => _busy = true);
    try { await action(); }
    catch (error) { if (mounted) ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text('$error'))); }
    finally { if (mounted) setState(() => _busy = false); }
  }

  void _open(BuildContext context, WidgetRef ref, AppNotification n) {
    _action(() => openNotification(context, ref, n, markRead: true));
  }

  @override
  Widget build(BuildContext context) {
    final c = cs(context);
    final s = ref.watch(stringsProvider);
    final notifs = ref.watch(notificationsProvider);

    return Scaffold(
      appBar: AppBar(
        title: Text(s('notifications')),
        actions: [
          if (notifs.valueOrNull?.isNotEmpty ?? false)
            PopupMenuButton<bool>(
              tooltip: s('notification_filter'),
              onSelected: (value) => setState(() => _onlyUnread = value),
              itemBuilder: (_) => [
                CheckedPopupMenuItem(value: false, checked: !_onlyUnread, child: Text(s('all'))),
                CheckedPopupMenuItem(value: true, checked: _onlyUnread, child: Text(s('notification_only_unread'))),
              ],
            ),
          if ((notifs.valueOrNull ?? const []).any((n) => !n.read))
            TextButton(
              onPressed: _busy ? null : () => _action(ref.read(repositoryProvider).markAllNotificationsRead),
              child: Text(s('mark_all'), style: const TextStyle(fontSize: 12.5)),
            ),
          const SizedBox(width: 6),
        ],
      ),
      body: AsyncView<List<AppNotification>>(
        value: notifs,
        keepData: true,
        builder: (list) {
          if (list.isEmpty) {
            return EmptyState(s('no_notifs'), icon: Icons.notifications_none);
          }
          final visible = _onlyUnread ? list.where((n) => !n.read).toList() : list;
          if (visible.isEmpty) return EmptyState(s('no_unread'), icon: Icons.done_all);
          return ListView.separated(
            key: const PageStorageKey('notification_list'),
            padding: const EdgeInsets.fromLTRB(16, 8, 16, 24),
            itemCount: visible.length,
            separatorBuilder: (_, __) => const SizedBox(height: 10),
            itemBuilder: (_, i) {
              final n = visible[i];
              return Semantics(
                label: s(n.read ? 'notification_read' : 'notification_unread'),
                child: CsCard(
                onTap: _busy ? null : () => _open(context, ref, n),
                padding: const EdgeInsets.all(13),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    NotificationIcon(kind: n.kind),
                    const SizedBox(width: 11),
                    Expanded(
                      child: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(n.title ?? _title(s, n.kind),
                              style: const TextStyle(
                                  fontSize: 13.5, fontWeight: FontWeight.w700)),
                          const SizedBox(height: 2),
                          Text(n.message,
                              style: TextStyle(
                                  fontSize: 12.5, color: c.mut, height: 1.45)),
                          const SizedBox(height: 4),
                          Text(relativeTime(s, n.ts),
                              style: TextStyle(fontSize: 11, color: c.faint)),
                        ],
                      ),
                    ),
                    if (!n.read)
                      Container(
                        margin: const EdgeInsets.only(top: 5, left: 6),
                        width: 8,
                        height: 8,
                        decoration:
                            BoxDecoration(color: c.acc, shape: BoxShape.circle),
                      ),
                  ],
                ),
                ),
              );
            },
          );
        },
      ),
    );
  }

  String _title(S s, NotificationKind k) => switch (k) {
        NotificationKind.assignment => s('n_ASSIGNMENT'),
        NotificationKind.question => s('n_QUESTION'),
        NotificationKind.redirect => s('n_REDIRECT'),
        NotificationKind.completion => s('n_COMPLETION'),
        NotificationKind.incident => s('n_INCIDENT'),
        NotificationKind.system => s('n_SYSTEM'),
      };
}
