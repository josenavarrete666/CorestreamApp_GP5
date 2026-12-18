import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../core/theme.dart';
import '../models/models.dart';
import '../providers.dart';
import '../services/api_websocket_service.dart';
import '../services/app_background.dart';
import 'dashboard_screen.dart';
import 'floating_nav_bar.dart';
import 'incidents_screens.dart';
import 'live_status_dot.dart';
import 'notifications_screen.dart';
import 'projects_screens.dart';
import 'settings_sheet.dart';
import 'team_screen.dart';
import 'notification_navigation.dart';
import 'widgets.dart';

/// Contenedor principal: pestañas según rol, campana con badge y ajustes.
/// También escucha el stream de pushes y muestra el toast superior.
class HomeShell extends ConsumerStatefulWidget {
  const HomeShell({super.key});

  @override
  ConsumerState<HomeShell> createState() => _HomeShellState();
}

class _HomeShellState extends ConsumerState<HomeShell> {
  int _tab = 0;
  bool? _hadIncidents;

  void _openNotification(AppNotification n) {
    openNotification(context, ref, n);
  }

  @override
  Widget build(BuildContext context) {
    final user = ref.watch(authProvider)!;
    final s = ref.watch(stringsProvider);
    final api = ref.watch(apiModeProvider);
    final ws = api ? ref.watch(apiWebsocketProvider) : null;
    final status = api ? ref.watch(websocketStatusProvider).valueOrNull ?? ws?.status ?? WsStatus.connecting : null;

    // Pushes entrantes -> toast superior estilo notificación del sistema.
    ref.listen(pushStreamProvider, (prev, next) {
      final n = next.valueOrNull;
      if (n != null && mounted) {
        showPushToast(context, ref, n, onOpen: _openNotification);
      }
    });
    // Push FCM tocado en Android: abre el ticket o la incidencia (APP-06).
    ref.listen(pushOpenedProvider, (prev, next) {
      final n = next.valueOrNull;
      if (n != null && mounted) _openNotification(n);
    });

    final isLead = user.isLead;
    final hasIncidents = ref.watch(hasFeatureProvider('incidents'));
    final home = DashboardScreen(
      onOpenProjects: () => setState(() => _tab = 1),
      onOpenIncidents: hasIncidents ? () => setState(() => _tab = 2) : null,
    );
    final pages = [
      home,
      const ProjectsScreen(),
      if (hasIncidents) const IncidentsScreen(),
      if (isLead) const TeamScreen(),
    ];
    // La pestaña elegida puede desaparecer al cambiar el plan con la app abierta.
    if (_tab >= pages.length || _hadIncidents != hasIncidents) _tab = 0;
    _hadIncidents = hasIncidents;

    // La pestaña activa ya se ve en la barra inferior: solo Inicio saluda.
    final greeting = '${s('hello')}, ${user.fullName.split(' ').first}';

    final company = ref.watch(companyNameProvider);
    final title = Text(_tab == 0 ? greeting : 'CoreStream', overflow: TextOverflow.ellipsis);

    final unreadState = ref.watch(unreadCountProvider);
    final unread = unreadState.valueOrNull ?? 0;

    return Listener(onPointerDown: (_) => ws?.activity(), onPointerSignal: (_) => ws?.activity(), child: PopScope(
      canPop: false,
      onPopInvokedWithResult: (didPop, _) => _onBack(didPop),
      child: Scaffold(
      extendBody: true,
      appBar: AppBar(
        title: Row(children: [
          Flexible(child: company == null
              ? title
              : Column(crossAxisAlignment: CrossAxisAlignment.start, mainAxisSize: MainAxisSize.min, children: [
                  title,
                  Row(key: const Key('header_company'), mainAxisSize: MainAxisSize.min, children: [
                    Icon(Icons.business_outlined, size: 13, color: cs(context).mut),
                    const SizedBox(width: 4),
                    Flexible(child: Text(company, overflow: TextOverflow.ellipsis,
                        style: TextStyle(fontSize: 12, fontWeight: FontWeight.w500, color: cs(context).mut))),
                  ]),
                ])),
          if (status != null)
            LiveStatusDot(
              status: status,
              label: s('ws_${status.name}'),
              resumeLabel: s('resume_ws'),
              onResume: () => ws?.activity(),
            ),
        ]),
        actions: [
          if (api)
            IconButton(tooltip: s('refresh'), icon: const Icon(Icons.refresh), onPressed: () => refreshApiData(ref)),
          IconButton(
            tooltip: s('notifications'),
            onPressed: () => Navigator.of(context).push(
                MaterialPageRoute(builder: (_) => const NotificationsScreen())),
            icon: Badge(
              isLabelVisible: unread > 0,
              label: Text('$unread'),
              child: unreadState.hasError
                  ? Tooltip(message: '${unreadState.error}', child: const Icon(Icons.error_outline))
                  : const Icon(Icons.notifications_outlined),
            ),
          ),
          IconButton(
            tooltip: s('settings'),
            onPressed: () => showSettingsSheet(context, ref),
            icon: const Icon(Icons.settings_outlined),
          ),
          const SizedBox(width: 4),
        ],
      ),
      body: IndexedStack(index: _tab, children: pages),
      bottomNavigationBar: FloatingNavBar(
        selectedIndex: _tab,
        onDestinationSelected: (i) => setState(() => _tab = i),
        destinations: [
          NavigationDestination(
            icon: const Icon(Icons.home_outlined),
            selectedIcon: const Icon(Icons.home),
            label: isLead ? s('tab_home') : s('tab_work'),
          ),
          NavigationDestination(
            icon: const Icon(Icons.folder_outlined),
            selectedIcon: const Icon(Icons.folder),
            label: s('tab_projects'),
          ),
          if (hasIncidents)
            NavigationDestination(
              icon: const Icon(Icons.warning_amber_outlined),
              selectedIcon: const Icon(Icons.warning_amber),
              label: s('tab_incidents'),
            ),
          if (isLead)
            NavigationDestination(
              icon: const Icon(Icons.people_outline),
              selectedIcon: const Icon(Icons.people),
              label: s('tab_team'),
            ),
        ],
      ),
    )));
  }

  /// "Atrás" en el shell: primero vuelve a Inicio; desde Inicio deja la app en
  /// segundo plano (Android) sin cerrar la sesión. Cerrar sesión es solo el
  /// botón de Ajustes, que revoca en el servidor.
  Future<void> _onBack(bool didPop) async {
    if (didPop) return;
    if (_tab != 0) {
      setState(() => _tab = 0);
      return;
    }
    if (!await moveAppToBackground()) await SystemNavigator.pop();
  }
}

final pushStreamProvider = StreamProvider<AppNotification>(
  (ref) => ref.watch(repositoryProvider).incomingPush,
);
