/// Regla de contraseña nueva, igual a la del servidor: 8 a 128 caracteres con
/// mayúscula, minúscula, número y un símbolo !@#$%^&*(). [s] resuelve las cadenas i18n.
String? newPasswordError(String? value, String Function(String) s) {
  if (value == null || value.length < 8 || value.length > 128) return s('password_min');
  if (!RegExp(r'[A-Z]').hasMatch(value) || !RegExp(r'[a-z]').hasMatch(value) ||
      !RegExp(r'[0-9]').hasMatch(value) || !RegExp(r'[!@#$%^&*()]').hasMatch(value)) {
    return s('password_strength');
  }
  return null;
}
