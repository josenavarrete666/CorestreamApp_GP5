import 'dart:async';

import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:shared_preferences/shared_preferences.dart';

import '../data/api_error.dart';
import '../data/repository.dart';
import '../models/api_models.dart';
import '../models/models.dart';
import '../models/session_state.dart';
import 'api_auth_service.dart';
import 'biometric_session_access.dart';
import 'biometric_session_lock.dart';

class SessionLifecycle {
  final Set<void Function()> closers = {};
  void close() { for (final callback in closers.toList()) { callback(); } }
}

class AuthNotifier extends StateNotifier<SessionState> {
  AuthNotifier(this.repo, this.prefs, {this.api, this.onClosing, this.deviceToken, this.biometrics})
      : super(SessionState(api == null ? SessionPhase.signedOut : SessionPhase.restoring)) {
    if (api != null) {
      api!.client.onSessionLost = _sessionLost;
      api!.client.onClientSuspended = _clientSuspended;
      api!.client.onFeatureDenied = () => unawaited(refreshProfile());
      if (biometrics != null) {
        api!.client.onRefresh = (token) => token.mustChangePassword
            ? biometrics!.forget() : biometrics!.persist();
      }
      api!.client.onPasswordRequired = () {
        if (!_closed && state.phase == SessionPhase.authenticated) {
          repo.setSession(null);
          state = SessionState(SessionPhase.passwordRequired, user: state.user, profile: state.profile);
          onClosing?.call();
        }
      };
      unawaited(Future<void>.microtask(restore));
    }
  }
  final CoreStreamRepository repo;
  final SharedPreferences prefs;
  final ApiAuthService? api;
  final BiometricSessionAccess? biometrics;
  int _backgroundRevision = 0;

  void biometricBackgrounded() => _backgroundRevision++;
  final void Function()? onClosing;
  /// Token push de este dispositivo, para desactivarlo en el logout (APP-03).
  final Future<String?> Function()? deviceToken;
  int _generation = 0;
  bool _closed = false;
  String get pendingKey => 'logout_pending:${api!.client.origin.origin}';
  bool _current(int generation) => !_closed && generation == _generation;

  /// Un fallo al leer el token push no debe impedir cerrar la sesión.
  Future<String?> _deviceToken() async {
    try { return await deviceToken?.call(); } catch (_) { return null; }
  }

  void _sessionLost(ApiError error) {
    if (_closed || state.phase == SessionPhase.signingOut) return;
    _generation++;
    final access = biometrics;
    if (access != null) unawaited(access.forget());
    api?.client.abandonSession();
    repo.setSession(null);
    state = SessionState(SessionPhase.signedOut, error: error);
    onClosing?.call();
  }

  /// Empresa suspendida: bloqueo explícito con salida, sin bucle de refresh.
  void _clientSuspended() {
    if (_closed || state.phase != SessionPhase.authenticated) return;
    repo.setSession(null);
    final access = biometrics;
    if (access != null) unawaited(access.forget());
    state = const SessionState(SessionPhase.clientSuspended);
    onClosing?.call();
  }

  bool _refreshingProfile = false;

  /// Relee plan y funciones sin reiniciar la sesión ni la navegación.
  Future<void> refreshProfile() async {
    if (api == null || _closed || _refreshingProfile || state.phase != SessionPhase.authenticated) return;
    final generation = _generation;
    _refreshingProfile = true;
    try {
      final updated = await api!.profile();
      if (_current(generation) && state.phase == SessionPhase.authenticated) {
        state = SessionState(SessionPhase.authenticated, user: state.user, profile: updated,
            biometricRemembered: state.biometricRemembered);
      }
    } on ApiError {
      // El plan anterior sigue visible; el servidor continúa aplicando el real.
    } finally {
      _refreshingProfile = false;
    }
  }

  /// Antes de revelar la UI bloqueada, comprueba la misma sesión con el servidor.
  Future<bool> validateRetainedSession() async {
    final currentUser = state.user;
    if (api == null || currentUser == null || state.phase != SessionPhase.authenticated) return false;

    final generation = _generation;
    try {
      final profile = await api!.profile();
      if (!_current(generation) || state.phase != SessionPhase.authenticated) return false;
      if (profile.user.id != currentUser.id || !profile.user.isActive) {
        _sessionLost(const ApiError(ApiErrorKind.session, 'Inicia sesión nuevamente.'));
        return false;
      }
      _accept(profile, remembered: state.biometricRemembered);
      if (profile.mustChangePassword) {
        await biometrics?.forget();
        onClosing?.call();
      }
      return !profile.mustChangePassword;
    } on ApiError {
      return false;
    }
  }

  void _accept(ApiProfile profile, {bool remembered = false}) {
    if (!profile.user.isActive) {
      throw const ApiError(ApiErrorKind.session, 'Cuenta desactivada.', status: 403);
    }
    repo.setSession(profile.mustChangePassword ? null : profile.user);
    state = SessionState(profile.mustChangePassword ? SessionPhase.passwordRequired : SessionPhase.authenticated,
        user: profile.user, profile: profile,
        biometricRemembered: remembered && !profile.mustChangePassword);
  }

  Future<void> restore() async {
    if (api == null || _closed || state.phase == SessionPhase.signingIn || state.phase == SessionPhase.signingOut) return;
    final generation = ++_generation;
    if (prefs.getBool(pendingKey) == true) {
      state = const SessionState(SessionPhase.logoutPending);
      await resolvePendingLogout();
      return;
    }
    state = const SessionState(SessionPhase.restoring);
    repo.setSession(null);
    final access = biometrics;
    if (access != null) {
      final offer = access.saved && await access.device.available;
      if (_current(generation)) {
        state = SessionState(offer ? SessionPhase.biometricReady : SessionPhase.signedOut);
      }
      return;
    }
    try {
      final profile = await api!.restore();
      if (_current(generation)) _accept(profile);
    } on ApiError catch (error) {
      if (_current(generation)) {
        api!.client.abandonSession();
        state = SessionState(SessionPhase.signedOut, error: error.status == 401 ? null : error);
      }
    }
  }

  Future<void> loginAs(User user) async {
    if (api != null || state.busy) return;
    final generation = ++_generation;
    state = const SessionState(SessionPhase.signingIn);
    final actual = await repo.login(user);
    if (_current(generation)) state = SessionState(SessionPhase.authenticated, user: actual);
  }

  Future<void> login(String email, String password) =>
      _signIn((api) => api.login(email, password));

  Future<void> loginWithGoogle(Future<String> Function() getToken) =>
      _signIn((api) async => api.loginWithGoogle(await getToken()));

  Future<void> _signIn(Future<ApiProfile> Function(ApiAuthService) signIn) async {
    if (api == null || state.busy || state.phase == SessionPhase.logoutPending) return;
    final generation = ++_generation;
    state = const SessionState(SessionPhase.signingIn);
    try {
      await biometrics?.forget();
      if (!_current(generation)) return;
      final profile = await signIn(api!);
      await _finishSignIn(profile, generation);
    } on MfaChallenge catch (challenge) {
      if (_current(generation)) state = SessionState(SessionPhase.secondFactor, mfa: challenge);
    } on ApiError catch (error) {
      if (_current(generation)) {
        api!.client.abandonSession();
        state = SessionState(SessionPhase.signedOut, error: error);
      }
    }
  }

  Future<void> verifyMfa(String code) async {
    final challenge = state.mfa;
    if (api == null || challenge == null || state.busy) return;
    final generation = _generation;
    state = SessionState(SessionPhase.signingIn, mfa: challenge);
    try {
      final profile = await api!.finishMfa(challenge, code);
      await _finishSignIn(profile, generation);
    } on ApiError catch (error) {
      if (!_current(generation)) return;
      if (error.code == 'MFA_EXPIRED') {
        cancelMfa();
        state = SessionState(SessionPhase.signedOut, error: error);
      } else {
        state = SessionState(SessionPhase.secondFactor, mfa: challenge, error: error);
      }
    }
  }

  Future<void> _finishSignIn(ApiProfile profile, int generation) async {
    if (!_current(generation)) return;
    final access = biometrics;
    final offer = access != null && profile.user.isActive && !profile.mustChangePassword &&
        await access.device.available;
    if (!_current(generation)) return;
    if (offer) {
      state = SessionState(SessionPhase.biometricOffer, profile: profile);
    } else {
      _accept(profile);
    }
  }

  void skipBiometricOffer() {
    if (state.phase == SessionPhase.biometricOffer && !state.busy) _accept(state.profile!);
  }

  void usePassword() {
    if (state.phase == SessionPhase.biometricReady && !state.busy) {
      state = const SessionState(SessionPhase.signedOut);
    }
  }

  Future<void> rememberWithBiometrics(String reason) async {
    final access = biometrics;
    if (access == null || state.phase != SessionPhase.biometricOffer || state.busy) return;
    final profile = state.profile!;
    final generation = _generation;
    final revision = _backgroundRevision;
    state = SessionState(SessionPhase.biometricOffer, profile: profile, biometricBusy: true);
    final result = await access.device.confirm(reason);
    if (!_current(generation)) return;
    if (result == BiometricResult.verified && revision == _backgroundRevision) {
      final saved = await access.activate();
      if (!_current(generation)) return;
      if (saved && revision == _backgroundRevision) {
        _accept(profile, remembered: true);
        return;
      }
      await access.forget();
      if (!_current(generation)) return;
    }
    state = SessionState(SessionPhase.biometricOffer, profile: profile,
        biometricError: result.errorKey ?? 'biometric_preference_failed');
  }

  Future<void> restoreWithBiometrics(String reason) async {
    final access = biometrics;
    if (access == null || state.phase != SessionPhase.biometricReady || state.busy) return;
    final generation = ++_generation;
    final revision = _backgroundRevision;
    state = const SessionState(SessionPhase.biometricReady, biometricBusy: true);
    final result = await access.device.confirm(reason);
    if (!_current(generation)) return;
    if (result != BiometricResult.verified || revision != _backgroundRevision) {
      state = SessionState(SessionPhase.biometricReady, biometricError: result.errorKey);
      return;
    }
    try {
      final loaded = await access.load();
      if (!_current(generation)) return;
      if (!loaded) {
        await access.forget();
        if (_current(generation)) {
          state = const SessionState(SessionPhase.signedOut, biometricError: 'biometric_session_expired');
        }
        return;
      }
      if (revision != _backgroundRevision) {
        state = const SessionState(SessionPhase.biometricReady);
        return;
      }
      final profile = await api!.restore();
      if (!_current(generation)) return;
      if (revision != _backgroundRevision) {
        api!.client.abandonSession();
        state = const SessionState(SessionPhase.biometricReady);
        return;
      }
      if (profile.mustChangePassword) await access.forget();
      if (_current(generation)) _accept(profile, remembered: true);
    } on ApiError catch (error) {
      if (!_current(generation)) return;
      api!.client.abandonSession();
      if (error.status == 401 || error.status == 403 || error.kind == ApiErrorKind.contract) {
        await access.forget();
        if (!_current(generation)) return;
        state = error.code == 'CLIENT_SUSPENDED'
            ? const SessionState(SessionPhase.clientSuspended)
            : const SessionState(SessionPhase.signedOut, biometricError: 'biometric_session_expired');
      } else {
        state = const SessionState(SessionPhase.biometricReady,
            biometricError: 'biometric_session_failed');
      }
    }
  }

  void cancelMfa() {
    _generation++;
    api?.client.abandonSession();
    state = const SessionState(SessionPhase.signedOut);
  }

  Future<void> changePassword(String oldPassword, String newPassword) async {
    if (api == null || state.phase != SessionPhase.passwordRequired || state.busy) return;
    final generation = _generation;
    final profile = state.profile;
    state = SessionState(SessionPhase.signingIn, profile: profile);
    try {
      await api!.changePassword(oldPassword, newPassword);
      final updated = await api!.profile();
      if (!_current(generation)) return;
      if (updated.mustChangePassword) invalid('must_change_password');
      await logout();
    } on ApiError catch (error) {
      if (_current(generation)) state = SessionState(SessionPhase.passwordRequired, profile: profile, error: error);
    }
  }

  Future<void> logout() async {
    if (state.phase == SessionPhase.signingOut || _closed) return;
    final generation = ++_generation;
    state = const SessionState(SessionPhase.signingOut);
    repo.setSession(null);
    onClosing?.call();
    if (api == null) {
      await repo.logout();
      if (_current(generation)) state = const SessionState(SessionPhase.signedOut);
      return;
    }
    // Persist the barrier before any asynchronous operation can be interrupted.
    await prefs.setBool(pendingKey, true);
    await biometrics?.forget();
    try {
      final confirmed = await api!.logout(deviceToken: await _deviceToken());
      await prefs.remove(pendingKey);
      if (_current(generation)) state = SessionState(SessionPhase.signedOut, revocationConfirmed: confirmed);
    } on ApiError catch (error) {
      if (_current(generation)) state = SessionState(SessionPhase.logoutPending, error: error);
    }
  }

  Future<void> resolvePendingLogout() async {
    if (api == null || _closed) return;
    final generation = ++_generation;
    state = const SessionState(SessionPhase.signingOut);
    await biometrics?.forget();
    try {
      await api!.logout(deviceToken: await _deviceToken());
      await prefs.remove(pendingKey);
      if (_current(generation)) state = const SessionState(SessionPhase.signedOut);
    } on ApiError catch (error) {
      if (_current(generation)) state = SessionState(SessionPhase.logoutPending, error: error);
    }
  }

  @override
  void dispose() {
    _closed = true;
    _generation++;
    if (api != null) {
      api!.client.onSessionLost = null;
      api!.client.onPasswordRequired = null;
      api!.client.onClientSuspended = null;
      api!.client.onFeatureDenied = null;
      api!.client.onRefresh = null;
    }
    super.dispose();
  }
}
