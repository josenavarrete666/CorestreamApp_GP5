import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:local_auth/local_auth.dart';

enum BiometricResult {
  verified,
  unavailable,
  rejected;

  String? get errorKey => switch (this) {
        unavailable => 'biometric_unavailable',
        rejected => 'biometric_failed',
        verified => null,
      };
}

class DeviceBiometrics {
  final _auth = LocalAuthentication();

  bool get supported =>
      !kIsWeb && defaultTargetPlatform == TargetPlatform.android;

  Future<bool> get available async {
    if (!supported) return false;
    try {
      return (await _auth.getAvailableBiometrics()).isNotEmpty;
    } on LocalAuthException {
      return false;
    } on PlatformException {
      return false;
    } on MissingPluginException {
      return false;
    }
  }

  Future<BiometricResult> confirm(String reason) async {
    if (!supported) return BiometricResult.unavailable;
    try {
      final verified = await _auth.authenticate(
        localizedReason: reason,
        biometricOnly: true,
      );
      return verified ? BiometricResult.verified : BiometricResult.rejected;
    } on LocalAuthException catch (error) {
      return switch (error.code) {
        LocalAuthExceptionCode.noBiometricHardware ||
        LocalAuthExceptionCode.noBiometricsEnrolled ||
        LocalAuthExceptionCode.noCredentialsSet =>
          BiometricResult.unavailable,
        _ => BiometricResult.rejected,
      };
    } on PlatformException {
      return BiometricResult.unavailable;
    } on MissingPluginException {
      return BiometricResult.unavailable;
    }
  }
}

class BiometricLockState {
  const BiometricLockState({
    this.locked = false,
    this.busy = false,
    this.error,
  });

  final bool locked;
  final bool busy;
  final String? error;
}

class BiometricSessionLock extends StateNotifier<BiometricLockState> {
  BiometricSessionLock(this._device, this._enabled, this._validate)
      : super(const BiometricLockState());

  final DeviceBiometrics _device;
  final bool _enabled;
  final Future<bool> Function() _validate;
  int _backgroundRevision = 0;

  void background() {
    _backgroundRevision++;
    if (_enabled) {
      state = BiometricLockState(locked: true, busy: state.busy);
    }
  }

  Future<void> unlock(String reason) async {
    if (!state.locked || state.busy) return;
    final revision = _backgroundRevision;
    state = const BiometricLockState(locked: true, busy: true);

    final result = await _device.confirm(reason);
    if (!mounted) return;
    final verified =
        result == BiometricResult.verified && revision == _backgroundRevision;
    final validSession = verified && await _validate();
    if (!mounted) return;
    final current = revision == _backgroundRevision;
    state = BiometricLockState(
      locked: !validSession || !current,
      error: !current
          ? null
          : (verified && !validSession
              ? 'biometric_session_failed'
              : result.errorKey),
    );
  }
}
