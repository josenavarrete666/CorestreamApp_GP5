import 'api_models.dart';

/// Invitación sin usar de la empresa del ADMIN. El token no se conserva: solo existe
/// en la respuesta de crear o reenviar.
class PendingInvitation {
  PendingInvitation.fromJson(Map<String, dynamic> json)
      : id = text(json, 'id'),
        email = text(json, 'email'),
        role = text(json, 'role'),
        expiresAt = date(json, 'expires_at'),
        isExpired = boolean(json, 'is_expired');
  final String id, email, role;
  final DateTime expiresAt;
  final bool isExpired;
}

/// Resultado de crear o reenviar: el enlace solo se muestra si el correo no salió.
class IssuedInvitation {
  IssuedInvitation.fromJson(Map<String, dynamic> json)
      : id = text(json, 'id'),
        email = text(json, 'email'),
        role = text(json, 'role'),
        inviteUrl = text(json, 'invite_url'),
        emailSent = boolean(json, 'email_sent');
  final String id, email, role, inviteUrl;
  final bool emailSent;
}
