import 'package:corestream_mobile/core/theme.dart';
import 'package:corestream_mobile/services/api_websocket_service.dart';
import 'package:corestream_mobile/ui/live_status_dot.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

Widget _host(WsStatus status, VoidCallback onResume) => MaterialApp(
      theme: buildTheme(Brightness.dark),
      home: Scaffold(
        body: LiveStatusDot(status: status, label: 'Tiempo real conectado', resumeLabel: 'Reanudar', onResume: onResume),
      ),
    );

Color _dotColor(WidgetTester tester) =>
    (tester.widget<Container>(find.byKey(const ValueKey('live-status-dot'))).decoration! as BoxDecoration).color!;

void main() {
  testWidgets('conectado se muestra verde y no reanuda al tocarlo', (tester) async {
    var taps = 0;
    await tester.pumpWidget(_host(WsStatus.connected, () => taps++));
    expect(_dotColor(tester), CsColors.dark.green);
    await tester.tap(find.byType(LiveStatusDot));
    expect(taps, 0);
  });

  testWidgets('caído se muestra rojo y reanuda al tocarlo', (tester) async {
    var taps = 0;
    await tester.pumpWidget(_host(WsStatus.failed, () => taps++));
    expect(_dotColor(tester), CsColors.dark.red);
    await tester.tap(find.byType(LiveStatusDot));
    expect(taps, 1);
  });

  testWidgets('conectando se muestra ámbar', (tester) async {
    await tester.pumpWidget(_host(WsStatus.connecting, () {}));
    expect(_dotColor(tester), CsColors.dark.amber);
  });
}
