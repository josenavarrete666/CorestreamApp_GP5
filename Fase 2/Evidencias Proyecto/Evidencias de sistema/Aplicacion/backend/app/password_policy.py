"""Regla única de complejidad de contraseñas: cambio, invitación y restablecimiento."""

MIN_LENGTH = 8
MAX_LENGTH = 128
SPECIAL_CHARS = "!@#$%^&*()"


def password_problem(password: str) -> str | None:
    """Devuelve el motivo por el que la contraseña no sirve, o None si cumple."""
    if len(password) < MIN_LENGTH:
        return "La contraseña debe tener al menos 8 caracteres"
    if len(password) > MAX_LENGTH:
        return "La contraseña no puede superar los 128 caracteres"
    if not any(c.isupper() for c in password):
        return "La contraseña debe contener al menos una mayúscula"
    if not any(c.islower() for c in password):
        return "La contraseña debe contener al menos una minúscula"
    if not any(c.isdigit() for c in password):
        return "La contraseña debe contener al menos un dígito"
    if not any(c in SPECIAL_CHARS for c in password):
        return "La contraseña debe contener al menos un carácter especial"
    return None
