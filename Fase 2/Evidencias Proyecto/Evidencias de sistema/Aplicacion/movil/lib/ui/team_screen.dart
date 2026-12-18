import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../data/api_error.dart';
import '../data/api_repository.dart';
import '../data/repository.dart';
import '../models/models.dart';
import '../providers.dart';
import 'floating_nav_bar.dart';
import 'invitations_sheets.dart';
import 'ticket_detail_screen.dart';
import 'widgets.dart';

class TeamScreen extends ConsumerStatefulWidget {
  const TeamScreen({super.key});

  @override
  ConsumerState<TeamScreen> createState() => _TeamScreenState();
}

class _TeamScreenState extends ConsumerState<TeamScreen> {
  String _query = '';

  @override
  Widget build(BuildContext context) {
    final s = ref.watch(stringsProvider);
    final team = ref.watch(teamWorkloadProvider);
    // Invitar es de ADMIN y solo existe contra el backend real.
    final canInvite = ref.watch(apiModeProvider) && ref.watch(authProvider)?.role == UserRole.admin;

    return AsyncView<List<MemberLoad>>(
      value: team,
      keepData: true,
      builder: (members) {
        final results = members.where((member) => member.user.fullName.toLowerCase().contains(_query) ||
            (member.user.email?.toLowerCase().contains(_query) ?? false));
        return RefreshIndicator(
        onRefresh: () {
          refreshApiData(ref);
          if (canInvite) ref.invalidate(pendingInvitationsProvider);
          return ref.refresh(teamWorkloadProvider.future);
        },
        child: ListView(
          key: const PageStorageKey('team_list'),
          physics: const AlwaysScrollableScrollPhysics(),
          padding: EdgeInsets.fromLTRB(16, 8, 16, floatingNavInset(context)),
          children: [
            if (canInvite) const InviteHeader(),
            if (members.length > 1 || _query.isNotEmpty)
              ListSearchField(label: s('search_team'), onChanged: (value) => setState(() => _query = value)),
            if (members.isEmpty)
              Padding(padding: const EdgeInsets.symmetric(vertical: 12), child: Text(s('no_team'), style: TextStyle(color: cs(context).mut))),
            if (members.isNotEmpty && results.isEmpty) EmptyState(s('search_empty'), icon: Icons.search_off),
            for (final m in results) ...[
              _MemberCard(
                key: ValueKey(m.user.id), member: m,
                onReinvite: canInvite && m.user.email != null ? () {
                  if (context.mounted) showInviteSheet(context, initialEmail: m.user.email!);
                } : null,
              ),
              const SizedBox(height: 10),
            ],
            if (canInvite) const PendingInvitationsSection(),
          ],
        ),
      );
      },
    );
  }
}

class _MemberCard extends ConsumerStatefulWidget {
  const _MemberCard({super.key, required this.member, this.onReinvite});
  final MemberLoad member;
  final VoidCallback? onReinvite;

  @override
  ConsumerState<_MemberCard> createState() => _MemberCardState();
}

class _MemberCardState extends ConsumerState<_MemberCard> {
  bool _removing = false;

  Future<void> _remove(ApiRepository repository) async {
    if (_removing) return;
    final s = ref.read(stringsProvider);
    final user = widget.member.user;
    final onReinvite = widget.onReinvite;
    final identity = user.email == null ? user.fullName : '${user.fullName} (${user.email})';
    final open = widget.member.activeTickets;
    final choice = await showDialog<_AccountDecision>(context: context, builder: (dialogContext) {
      final colors = Theme.of(dialogContext).colorScheme;
      return AlertDialog(
        title: Text(s('account_remove')),
        scrollable: true,
        content: Column(mainAxisSize: MainAxisSize.min, crossAxisAlignment: CrossAxisAlignment.start, children: [
          Text(s('account_remove_confirm').replaceAll('{name}', identity)),
          if (open > 0) ...[
            const SizedBox(height: 12),
            Text(s('account_work_warning').replaceAll('{n}', '$open')),
            TextButton(
              onPressed: () => Navigator.of(dialogContext).pop(_AccountDecision.review),
              child: Text(s('account_work_review').replaceAll('{n}', '$open')),
            ),
          ],
        ]),
        actions: [
          TextButton(onPressed: () => Navigator.of(dialogContext).pop(), child: Text(s('cancel'))),
          FilledButton(
            style: FilledButton.styleFrom(backgroundColor: colors.error, foregroundColor: colors.onError),
            onPressed: () => Navigator.of(dialogContext).pop(_AccountDecision.remove),
            child: Text(s('account_remove')),
          ),
        ],
      );
    });
    if (!mounted || _removing) return;
    if (choice == _AccountDecision.review) {
      await showCsSheet<void>(context, _MemberOpenTickets(user: user, repository: repository));
      return;
    }
    if (choice != _AccountDecision.remove) return;
    final messenger = ScaffoldMessenger.of(context);
    setState(() => _removing = true);
    try {
      await repository.removeAccount(user.id);
      if (messenger.mounted) {
        messenger.showSnackBar(SnackBar(
          content: Text(s('account_removed')),
          duration: const Duration(seconds: 8),
          action: onReinvite == null ? null : SnackBarAction(label: s('reinvite'), onPressed: onReinvite),
        ));
      }
    } on ApiError catch (error) {
      if (messenger.mounted && error.kind != ApiErrorKind.superseded) {
        messenger.showSnackBar(SnackBar(content: Text(error.message)));
      }
    } finally {
      if (mounted) setState(() => _removing = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final c = cs(context);
    final s = ref.watch(stringsProvider);
    final m = widget.member;
    final currentUser = ref.watch(authProvider);
    final repository = ref.watch(repositoryProvider);
    final canRemove = currentUser?.role == UserRole.admin && currentUser?.id != m.user.id;
    final roleColor = switch (m.user.role) {
      UserRole.admin => c.acc,
      UserRole.groupLeader => c.indigo,
      UserRole.developer => c.green,
    };
    return CsCard(
      child: Row(
        children: [
          UserAvatar(m.user, size: 42),
          const SizedBox(width: 12),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(m.user.fullName, style: const TextStyle(fontSize: 14.5, fontWeight: FontWeight.w700)),
                if (m.user.specialty != null)
                  Text(m.user.specialty!, maxLines: 1, overflow: TextOverflow.ellipsis, style: TextStyle(fontSize: 12, color: c.mut)),
                const SizedBox(height: 5),
                CsChip(
                    label: s('role_${ref.watch(apiModeProvider) && m.user.role == UserRole.groupLeader ? 'TEAM_LEADER' : m.user.role.wire}'),
                    color: roleColor,
                    dot: false),
              ],
            ),
          ),
          const SizedBox(width: 8),
          Column(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              Text('${m.activeTickets}',
                  style: TextStyle(fontSize: 18, fontWeight: FontWeight.w700, color: m.blocked > 0 ? c.amber : c.ink)),
              Text(m.activeTickets == 1 ? s('active_ticket_singular') : '${s('tickets')} ${s('active_t')}',
                  style: TextStyle(fontSize: 10.5, color: c.faint)),
              if (m.blocked > 0)
                Text('${m.blocked} ${s('st_blocked').toLowerCase()}',
                    style: TextStyle(fontSize: 10.5, color: c.amber, fontWeight: FontWeight.w700)),
            ],
          ),
          if (canRemove && repository is ApiRepository)
            PopupMenuButton<bool>(
              tooltip: s('account_actions'),
              enabled: !_removing,
              onSelected: (_) => _remove(repository),
              itemBuilder: (_) => [PopupMenuItem(value: true, child: Text(s('account_remove')))],
            ),
        ],
      ),
    );
  }
}

enum _AccountDecision { review, remove }

final _openTicketsProvider = FutureProvider.autoDispose.family<List<Ticket>, (String, ApiRepository)>((ref, input) {
  ref.watch(dataRevisionProvider);
  return input.$2.fetchOpenTicketsForUser(input.$1);
});

class _MemberOpenTickets extends ConsumerWidget {
  const _MemberOpenTickets({required this.user, required this.repository});

  final User user;
  final ApiRepository repository;

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    return Column(crossAxisAlignment: CrossAxisAlignment.stretch, children: [
      SheetTitle(s('account_open_tickets').replaceAll('{name}', user.fullName)),
      AsyncView<List<Ticket>>(
        value: ref.watch(_openTicketsProvider((user.id, repository))),
        builder: (tickets) {
          if (tickets.isEmpty) return EmptyState(s('account_no_open_tickets'), icon: Icons.task_alt);
          return Column(children: [
            for (final ticket in tickets) Padding(
              padding: const EdgeInsets.only(bottom: 8),
              child: TicketRow(ticket, onTap: () => Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => TicketDetailScreen(ticketId: ticket.id)),
              )),
            ),
          ]);
        },
      ),
    ]);
  }
}
