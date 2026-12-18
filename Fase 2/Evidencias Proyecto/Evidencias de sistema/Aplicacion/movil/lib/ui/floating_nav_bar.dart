import 'dart:ui' show ImageFilter;

import 'package:flutter/material.dart';

import '../core/theme.dart';

const double _barHeight = 64;
const double _barRadius = 24;

/// Espacio que las listas de las pestañas deben dejar abajo para que su último
/// elemento no quede tapado por la barra, que flota sobre el contenido.
double floatingNavInset(BuildContext context) =>
    _barHeight + 4 + 10 + 12 + MediaQuery.viewPaddingOf(context).bottom;

/// Barra de navegación inferior flotante con efecto vidrio: el contenido que
/// pasa por debajo se desenfoca. La opacidad del relleno es lo bastante alta
/// para que el texto mantenga contraste sobre cualquier fondo. Es el único
/// elemento con desenfoque de las pantallas principales.
class FloatingNavBar extends StatelessWidget {
  const FloatingNavBar({
    super.key,
    required this.selectedIndex,
    required this.onDestinationSelected,
    required this.destinations,
  });

  final int selectedIndex;
  final ValueChanged<int> onDestinationSelected;
  final List<Widget> destinations;

  @override
  Widget build(BuildContext context) {
    final c = cs(context);
    final dark = Theme.of(context).brightness == Brightness.dark;
    final fill = dark ? c.surface : Colors.white;
    final glint = Colors.white.withValues(alpha: dark ? 0.30 : 0.95);
    final edge = Colors.white.withValues(alpha: dark ? 0.06 : 0.35);
    return SafeArea(
      top: false,
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 4, 16, 10),
        // Borde de 1 px con degradado: brilla arriba a la izquierda y se apaga
        // abajo a la derecha, como el canto de un vidrio.
        child: DecoratedBox(
          decoration: BoxDecoration(
            borderRadius: BorderRadius.circular(_barRadius + 1),
            gradient: LinearGradient(begin: Alignment.topLeft, end: Alignment.bottomRight, colors: [glint, edge, glint.withValues(alpha: glint.a * 0.5)]),
            boxShadow: [BoxShadow(color: Colors.black.withValues(alpha: dark ? 0.35 : 0.14), blurRadius: 24, offset: const Offset(0, 8))],
          ),
          child: Padding(
            padding: const EdgeInsets.all(1),
            child: ClipRRect(
              borderRadius: BorderRadius.circular(_barRadius),
              child: BackdropFilter(
                filter: ImageFilter.blur(sigmaX: 22, sigmaY: 22),
                child: DecoratedBox(
                  decoration: BoxDecoration(
                    gradient: LinearGradient(
                      begin: Alignment.topLeft,
                      end: Alignment.bottomRight,
                      colors: [fill.withValues(alpha: dark ? 0.80 : 0.84), fill.withValues(alpha: dark ? 0.68 : 0.72)],
                    ),
                  ),
                  child: NavigationBarTheme(
                    data: NavigationBarThemeData(
                      backgroundColor: Colors.transparent,
                      surfaceTintColor: Colors.transparent,
                      elevation: 0,
                      height: _barHeight,
                      indicatorColor: c.accSoft,
                      indicatorShape: RoundedRectangleBorder(borderRadius: BorderRadius.circular(16)),
                      iconTheme: WidgetStateProperty.resolveWith((states) => IconThemeData(
                            color: states.contains(WidgetState.selected) ? c.ink : c.mut,
                          )),
                      labelTextStyle: WidgetStateProperty.resolveWith((states) => TextStyle(
                            fontSize: 11,
                            fontWeight: FontWeight.w600,
                            color: states.contains(WidgetState.selected) ? c.ink : c.mut,
                          )),
                    ),
                    child: NavigationBar(
                      selectedIndex: selectedIndex,
                      onDestinationSelected: onDestinationSelected,
                      destinations: destinations,
                    ),
                  ),
                ),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
