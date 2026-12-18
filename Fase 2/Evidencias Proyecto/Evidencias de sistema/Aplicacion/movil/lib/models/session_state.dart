import '../data/api_error.dart';
import 'api_models.dart';
import 'models.dart';

enum SessionPhase { restoring, signedOut, signingIn, secondFactor, biometricOffer, biometricReady, passwordRequired, authenticated, signingOut, logoutPending, clientSuspended }

class SessionState {
  const SessionState(this.phase, {this.user, this.profile, this.error, this.mfa,
    this.revocationConfirmed = false, this.biometricRemembered = false,
    this.biometricBusy = false, this.biometricError});
  final SessionPhase phase;
  final User? user;
  final ApiProfile? profile;
  final ApiError? error;
  final MfaChallenge? mfa;
  final bool revocationConfirmed;
  final bool biometricRemembered;
  final bool biometricBusy;
  final String? biometricError;
  bool get busy => biometricBusy || {SessionPhase.restoring, SessionPhase.signingIn, SessionPhase.signingOut}.contains(phase);
}
