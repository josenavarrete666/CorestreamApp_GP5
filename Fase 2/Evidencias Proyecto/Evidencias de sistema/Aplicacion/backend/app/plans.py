"""TRV-02 y TRV-08: catálogo de planes, funciones habilitadas y retención de auditoría.

Es la única definición de qué incluye cada plan: mover una función de plan se
hace aquí. Cada grupo de rutas se asocia a una función en la factory multiempresa.
"""

from __future__ import annotations

from datetime import datetime, timedelta

BASIC = "BASIC"
PROFESSIONAL = "PROFESSIONAL"
PLANS = (BASIC, PROFESSIONAL)

PROJECTS = "projects"
TEAM = "team"
NOTIFICATIONS = "notifications"
INCIDENTS = "incidents"
SUPPORT = "support"
MEETINGS = "meetings"
DOCUMENTS = "documents"
ANALYTICS = "analytics"
AUDIT_EXPORT = "audit_export"

_BASE = frozenset({PROJECTS, TEAM, NOTIFICATIONS})
PLAN_FEATURES: dict[str, frozenset[str]] = {
    BASIC: _BASE,
    PROFESSIONAL: _BASE | {INCIDENTS, SUPPORT, MEETINGS, DOCUMENTS, ANALYTICS, AUDIT_EXPORT},
}

# TRV-08: días que se conservan los eventos de auditoría de cada empresa.
RETENTION_DAYS: dict[str, int] = {BASIC: 30, PROFESSIONAL: 365}
# Eventos sin empresa: plataforma, sistema y v1 anteriores a la multiempresa.
GLOBAL_RETENTION_DAYS = 365
# Al bajar de plan se conserva el plazo anterior durante este periodo: borrar es irreversible.
DOWNGRADE_GRACE_DAYS = 30


def plan_features(plan: str | None) -> frozenset[str]:
    """Plan desconocido o ausente: ninguna función, nunca un permiso por defecto."""
    return PLAN_FEATURES.get(plan or "", frozenset())


def has_feature(plan: str | None, feature: str) -> bool:
    return feature in plan_features(plan)


def retention_days(plan: str | None) -> int | None:
    """Plazo del plan; None si es desconocido, y entonces la retención no borra nada."""
    return RETENTION_DAYS.get(plan or "")


def effective_retention_days(plan: str | None, hold_days: int | None, hold_until: datetime | None,
                             now: datetime) -> int | None:
    """Plazo vigente: el del plan, salvo un periodo de gracia activo con un plazo mayor."""
    days = retention_days(plan)
    if days is None:
        return None
    if hold_days is not None and hold_until is not None and now < hold_until:
        return max(days, hold_days)
    return days


def retention_hold_after_change(old_plan: str | None, old_hold_days: int | None, old_hold_until: datetime | None,
                                new_plan: str, now: datetime) -> tuple[int | None, datetime | None]:
    """Gracia al bajar de plan: conserva el plazo que regía hasta ahora durante DOWNGRADE_GRACE_DAYS.

    Subir a un plan con plazo igual o mayor que el retenido cancela la gracia.
    """
    previous = effective_retention_days(old_plan, old_hold_days, old_hold_until, now)
    new = retention_days(new_plan)
    if previous is None or new is None or new >= previous:
        return None, None
    if old_hold_days is not None and old_hold_until is not None and now < old_hold_until and old_hold_days >= previous:
        return old_hold_days, old_hold_until  # Una gracia vigente no se extiende con cambios sucesivos.
    return previous, now + timedelta(days=DOWNGRADE_GRACE_DAYS)
