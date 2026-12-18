import '../data/api_client.dart';
import '../models/api_models.dart';

class ApiAuthService {
  ApiAuthService(this.client);
  final ApiClient client;

  Future<ApiProfile> profile({bool passwordRequired = false}) async {
    final generation = client.sessionGeneration;
    final profile = ApiProfile.fromJson(await client.request('/api/auth/me'), passwordRequired: passwordRequired);
    client.validateProfileContext(profile.clientId, generation: generation);
    client.planFeatures = profile.plan?.features;
    return profile;
  }

  Future<ApiProfile> login(String email, String password) async {
    final token = await client.login(email, password);
    return profile(passwordRequired: token.mustChangePassword);
  }

  Future<ApiProfile> loginWithGoogle(String token) async {
    final session = await client.loginWithGoogle(token);
    return profile(passwordRequired: session.mustChangePassword);
  }

  Future<ApiProfile> finishMfa(MfaChallenge challenge, String code) async {
    final session = await client.finishMfa(challenge, code);
    return profile(passwordRequired: session.mustChangePassword);
  }

  Future<ApiProfile> restore() async {
    client.beginSession();
    final token = await client.refresh();
    return profile(passwordRequired: token.mustChangePassword);
  }

  Future<void> changePassword(String oldPassword, String newPassword) async {
    await client.request('/api/auth/change-password', method: 'POST',
        body: {'old_password': oldPassword, 'new_password': newPassword});
  }

  Future<bool> logout({String? deviceToken}) => client.logout(deviceToken: deviceToken);
}
