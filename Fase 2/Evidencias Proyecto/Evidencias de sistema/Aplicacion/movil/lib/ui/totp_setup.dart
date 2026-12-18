import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:qr_flutter/qr_flutter.dart';

import '../providers.dart';

class TotpSetup extends ConsumerWidget {
  const TotpSetup(
      {super.key, required this.secret, this.account, this.recoveryCode});

  final String secret;
  final String? account;
  final String? recoveryCode;

  static const _issuer = 'CoreStream';

  Uri get provisioningUri {
    final label = account?.replaceAll(':', ' ').trim();
    return Uri(
      scheme: 'otpauth',
      host: 'totp',
      pathSegments: [
        label == null || label.isEmpty ? _issuer : '$_issuer:$label'
      ],
      queryParameters: {'secret': secret, 'issuer': _issuer},
    );
  }

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    final colors = Theme.of(context).colorScheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(s('mfa_scan_hint'), textAlign: TextAlign.center),
        const SizedBox(height: 12),
        Center(
          child: ClipRRect(
            borderRadius: BorderRadius.circular(12),
            child: QrImageView(
              key: const Key('mfa_qr'),
              data: provisioningUri.toString(),
              size: 188,
              padding: const EdgeInsets.all(20),
              backgroundColor: Colors.white,
              semanticsLabel: s('mfa_qr_label'),
            ),
          ),
        ),
        ExpansionTile(
          tilePadding: EdgeInsets.zero,
          expandedCrossAxisAlignment: CrossAxisAlignment.stretch,
          title: Text(s('mfa_manual_setup')),
          children: [
            Text(s('mfa_setup_hint')),
            const SizedBox(height: 8),
            SelectableText(secret, key: const Key('mfa_setup_key')),
            Align(
              alignment: AlignmentDirectional.centerStart,
              child: TextButton.icon(
                icon: const Icon(Icons.copy_outlined),
                label: Text(s('mfa_copy_key')),
                onPressed: () async {
                  try {
                    await Clipboard.setData(ClipboardData(text: secret));
                    if (context.mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(s('mfa_key_copied'))),
                      );
                    }
                  } on PlatformException {
                    if (context.mounted) {
                      ScaffoldMessenger.of(context).showSnackBar(
                        SnackBar(content: Text(s('mfa_copy_failed'))),
                      );
                    }
                  }
                },
              ),
            ),
          ],
        ),
        if (recoveryCode case final code?)
          DecoratedBox(
            decoration: BoxDecoration(
              color: colors.surfaceContainerHighest,
              borderRadius: BorderRadius.circular(12),
            ),
            child: Padding(
              padding: const EdgeInsets.all(12),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(s('mfa_save_recovery')),
                  const SizedBox(height: 6),
                  SelectableText(code, key: const Key('mfa_recovery_code')),
                ],
              ),
            ),
          ),
      ],
    );
  }
}
