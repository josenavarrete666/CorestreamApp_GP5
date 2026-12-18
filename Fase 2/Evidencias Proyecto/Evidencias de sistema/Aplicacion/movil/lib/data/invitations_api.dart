import '../models/api_domain_models.dart';
import '../models/api_models.dart';
import '../models/invitation_models.dart';
import 'api_client.dart';

/// Invitaciones de la empresa: solo las usa el ADMIN en modo API. No pasa por
/// el repositorio de datos: el modo demo no tiene este concepto.
class InvitationsApi {
  InvitationsApi(this.client);
  final ApiClient client;

  Future<List<PendingInvitation>> fetchPending() async =>
      jsonList(await client.request('/api/invitations/pending')).map((v) => PendingInvitation.fromJson(jsonObject(v))).toList();

  /// Sin reintento automático: un resultado ambiguo se resuelve reconsultando pendientes.
  Future<IssuedInvitation> create({required String email, required String role}) async =>
      IssuedInvitation.fromJson(jsonObject(await client.request('/api/invitations/', method: 'POST', body: {'email': email, 'role': role})));

  Future<IssuedInvitation> resend(String id) async =>
      IssuedInvitation.fromJson(jsonObject(await client.request('/api/invitations/${Uri.encodeComponent(id)}/resend', method: 'POST')));

  Future<void> cancel(String id) async {
    final result = await client.request('/api/invitations/${Uri.encodeComponent(id)}', method: 'DELETE');
    if (result != null && result != '') invalid('resultado de cancelación de invitación');
  }
}
