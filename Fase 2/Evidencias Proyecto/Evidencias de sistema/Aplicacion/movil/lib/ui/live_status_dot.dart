import 'package:flutter/material.dart';

import '../core/theme.dart';
import '../services/api_websocket_service.dart';

/// Estado del canal en tiempo real como un punto: verde conectado, rojo caído,
/// ámbar mientras conecta o reconecta, gris en pausa. El texto completo va en el
/// tooltip y en la etiqueta semántica, así el color no es la única señal.
/// Pausado o caído, tocarlo reanuda la conexión.
class LiveStatusDot extends StatelessWidget {
  const LiveStatusDot({super.key, required this.status, required this.label, required this.resumeLabel, required this.onResume});

  final WsStatus status;
  final String label;
  final String resumeLabel;
  final VoidCallback onResume;

  @override
  Widget build(BuildContext context) {
    final c = cs(context);
    final resumable = status == WsStatus.idle || status == WsStatus.failed;
    final color = switch (status) {
      WsStatus.connected => c.green,
      WsStatus.failed => c.red,
      WsStatus.connecting || WsStatus.reconnecting => c.amber,
      WsStatus.idle || WsStatus.stopped => c.gray,
    };
    final text = resumable ? '$label. $resumeLabel' : label;
    return Semantics(
      label: text,
      button: resumable,
      onTap: resumable ? onResume : null,
      excludeSemantics: true,
      child: Tooltip(
        message: text,
        child: InkResponse(
          onTap: resumable ? onResume : null,
          radius: 24,
          child: SizedBox(
            width: 48,
            height: 48,
            child: Center(
              child: Container(
                key: const ValueKey('live-status-dot'),
                width: 10,
                height: 10,
                decoration: BoxDecoration(color: color, shape: BoxShape.circle),
              ),
            ),
          ),
        ),
      ),
    );
  }
}
