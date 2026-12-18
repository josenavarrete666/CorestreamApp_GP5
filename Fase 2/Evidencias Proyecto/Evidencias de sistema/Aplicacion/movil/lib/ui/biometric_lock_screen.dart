import 'package:flutter/material.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';

import '../models/session_state.dart';
import '../providers.dart';
import 'auth_layout.dart';

class BiometricLockScreen extends ConsumerWidget {
  const BiometricLockScreen({super.key});

  @override
  Widget build(BuildContext context, WidgetRef ref) {
    final s = ref.watch(stringsProvider);
    final session = ref.watch(authControllerProvider);
    final lock = ref.watch(biometricSessionLockProvider);
    final auth = ref.read(authControllerProvider.notifier);
    final offer = session.phase == SessionPhase.biometricOffer;
    final saved = session.phase == SessionPhase.biometricReady;
    final busy = session.biometricBusy || lock.busy;
    final error = session.biometricError ?? lock.error;
    final title = offer
        ? 'biometric_offer_title'
        : saved
            ? 'biometric_saved'
            : 'biometric_locked';
    final primary = offer
        ? 'biometric_remember'
        : saved
            ? 'biometric_sign_in'
            : 'biometric_unlock';
    final reason = s(offer ? 'biometric_enable_prompt' : primary);

    return AuthLayout(
      subtitle: s(title),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (error != null)
            Padding(
              padding: const EdgeInsets.only(bottom: 12),
              child: AuthNotice(s(error), error: true),
            ),
          FilledButton.icon(
            key: const Key('biometric_unlock'),
            icon: const Icon(Icons.fingerprint),
            label: Text(s(busy ? 'biometric_verifying' : primary)),
            onPressed: busy
                ? null
                : () {
                    if (offer) {
                      auth.rememberWithBiometrics(reason);
                    } else if (saved) {
                      auth.restoreWithBiometrics(reason);
                    } else {
                      ref
                          .read(biometricSessionLockProvider.notifier)
                          .unlock(reason);
                    }
                  },
          ),
          TextButton(
            key: const Key('biometric_password'),
            onPressed: busy && (offer || saved)
                ? null
                : () {
                    if (offer) {
                      auth.skipBiometricOffer();
                    } else if (saved) {
                      auth.usePassword();
                    } else {
                      auth.logout();
                    }
                  },
            child: Text(s(offer ? 'biometric_skip' : 'biometric_password')),
          ),
        ],
      ),
    );
  }
}
