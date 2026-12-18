import 'package:flutter/material.dart' show Color;

import '../data/api_error.dart';
import 'models.dart';

Never invalid(String field) => throw ApiError(ApiErrorKind.contract, 'Respuesta API inválida: $field');
Map<String, dynamic> jsonObject(Object? value) => value is Map<String, dynamic> ? value : invalid('objeto JSON');
String text(Map<String, dynamic> json, String key) => json[key] is String && (json[key] as String).isNotEmpty ? json[key] as String : invalid(key);
bool boolean(Map<String, dynamic> json, String key) => json[key] is bool ? json[key] as bool : invalid(key);
int count(Map<String, dynamic> json, String key) => json[key] is int && (json[key] as int) >= 0 ? json[key] as int : invalid(key);
String uuid(Map<String, dynamic> json, String key) {
  final value = text(json, key);
  if (!RegExp(r'^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$').hasMatch(value)) invalid(key);
  return value;
}
DateTime date(Map<String, dynamic> json, String key) {
  final value = text(json, key);
  if (!RegExp(r'(Z|[+-]\d{2}:\d{2})$').hasMatch(value)) invalid(key);
  return DateTime.tryParse(value)?.toUtc() ?? invalid(key);
}

// Decorative metadata must not prevent access to otherwise valid resources.
Color apiColor(Object? value) => value is String && RegExp(r'^#[0-9a-fA-F]{6}$').stringMatch(value) == value
    ? Color(0xFF000000 | int.parse(value.substring(1), radix: 16))
    : const Color(0xFF4C8DFF);

String apiMonogram(Object? value) => value is String && RegExp(r'^[A-Z0-9]{1,3}$').stringMatch(value) == value
    ? value : '';

class MfaChallenge implements Exception {
  MfaChallenge.fromJson(Map<String, dynamic> json)
      : id = text(json, 'challenge_id'),
        setupKey = json['setup_key'] == null ? null : text(json, 'setup_key'),
        recoveryCode = json['recovery_code'] == null ? null : text(json, 'recovery_code');

  final String id;
  final String? setupKey, recoveryCode;
}

class ApiToken {
  ApiToken.fromJson(Object? value) {
    final json = jsonObject(value);
    access = text(json, 'access_token');
    if (text(json, 'token_type').toLowerCase() != 'bearer') invalid('token_type');
    mustChangePassword = boolean(json, 'must_change_password');
    expiresIn = json['expires_in'] == null ? null : count(json, 'expires_in');
    if (expiresIn == 0) invalid('expires_in');
    clientId = json.containsKey('client_id') ? clientUuid(json, 'client_id') : null;
  }
  late final String access;
  late final bool mustChangePassword;
  late final int? expiresIn;
  late final String? clientId;
}

String clientUuid(Map<String, dynamic> json, String key) {
  final value = uuid(json, key).toLowerCase();
  if (value == '00000000-0000-0000-0000-000000000000') invalid(key);
  return value;
}

class ApiClientSummary {
  ApiClientSummary.fromJson(Object? value) {
    final json = jsonObject(value);
    id = clientUuid(json, 'id');
    code = text(json, 'code');
    name = text(json, 'name');
  }
  late final String id, code, name;
}

class ApiProfile {
  ApiProfile.fromJson(Object? value, {bool passwordRequired = false}) {
    final json = jsonObject(value);
    id = uuid(json, 'id');
    email = text(json, 'email');
    role = text(json, 'role');
    final userRole = switch (role) {
      'ADMIN' => UserRole.admin,
      'TEAM_LEADER' => UserRole.groupLeader,
      'DEVELOPER' => UserRole.developer,
      _ => invalid('role'),
    };
    date(json, 'created_at');
    mustChangePassword = boolean(json, 'must_change_password') || passwordRequired;
    if (json.containsKey('client_id') || json.containsKey('client')) {
      clientId = clientUuid(json, 'client_id');
      client = ApiClientSummary.fromJson(json['client']);
      if (client!.id != clientId) invalid('client.id');
    } else {
      clientId = null;
      client = null;
    }
    // Un perfil legacy no trae plan y no filtra funciones; si viene, debe ser válido.
    plan = json.containsKey('plan') ? ApiPlan.fromJson(json['plan']) : null;
    if (json['specialty'] != null && json['specialty'] is! String) invalid('specialty');
    final preferences = json['preferences'];
    user = User(id: id, fullName: text(json, 'full_name'), role: userRole, email: email,
        specialty: json['specialty'] as String?, isActive: boolean(json, 'is_active'),
        avatarColor: apiColor(preferences is Map ? preferences['avatar_color'] : null));
  }
  late final String id, email, role;
  late final User user;
  late final bool mustChangePassword;
  late final String? clientId;
  late final ApiClientSummary? client;
  late final ApiPlan? plan;
}

class ApiPlan {
  ApiPlan.fromJson(Object? value) {
    final json = jsonObject(value);
    code = text(json, 'code');
    if (!const {'BASIC', 'PROFESSIONAL'}.contains(code)) invalid('plan.code');
    final list = json['features'];
    if (list is! List || list.any((e) => e is! String)) invalid('plan.features');
    features = Set<String>.unmodifiable(list.cast<String>());
    // TRV-08: plazo de retención de auditoría del plan; ausente en servidores anteriores.
    final days = json['audit_retention_days'];
    if (days != null && (days is! int || days < 1)) invalid('plan.audit_retention_days');
    auditRetentionDays = days as int?;
  }
  late final String code;
  late final Set<String> features;
  late final int? auditRetentionDays;
}

class ApiApplication {
  ApiApplication.fromJson(Object? value) {
    final json = jsonObject(value);
    id = uuid(json, 'id');
    name = text(json, 'name');
    active = boolean(json, 'is_active');
    createdAt = date(json, 'created_at');
    epicCount = count(json, 'epic_count');
    pendingCount = count(json, 'pending_count');
    delayedCount = count(json, 'delayed_count');
    color = apiColor(json['color']);
    monogram = apiMonogram(json['icon']);
  }
  late final String id, name;
  late final bool active;
  late final DateTime createdAt;
  late final int epicCount, pendingCount, delayedCount;
  late final Color color;
  late final String monogram;
}

class ApiNotification {
  ApiNotification.fromJson(Object? value) {
    final json = jsonObject(value);
    id = uuid(json, 'id');
    userId = uuid(json, 'user_id');
    title = text(json, 'title');
    message = text(json, 'message');
    rawType = text(json, 'type');
    read = boolean(json, 'is_read');
    createdAt = date(json, 'created_at');
    ticketId = json['ticket_id'] == null ? null : uuid(json, 'ticket_id');
  }
  late final String id, userId, title, message, rawType;
  late final String? ticketId;
  late final bool read;
  late final DateTime createdAt;
  AppNotification get display => AppNotification(id: id, kind: switch (rawType) {
    'QUESTION_RAISED' => NotificationKind.question,
    'TICKET_REDIRECTED' => NotificationKind.redirect,
    _ => NotificationKindWire.parse(rawType),
  }, title: title, message: message, ts: createdAt, read: read, ticketId: ticketId);
}
