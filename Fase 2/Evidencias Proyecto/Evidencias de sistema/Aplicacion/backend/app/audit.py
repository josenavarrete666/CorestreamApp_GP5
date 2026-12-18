"""TRV-07: eventos allowlisted, spool durable y firmas Ed25519.

El spool pertenece a auditoría, no a las tablas de negocio. Un fallo del destino
externo no participa en la transacción de la API. La firma acredita contenido;
la custodia de la clave y los checkpoints externos siguen siendo necesarios
para detectar la eliminación completa de un stream.
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
import re
import threading
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterator
from uuid import UUID, uuid4

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from starlette.routing import compile_path

logger = logging.getLogger("corestream.audit")
logger.setLevel(logging.INFO)  # La auditoría no depende del LOG_LEVEL técnico.

_CODE = re.compile(r"^[a-zA-Z0-9_.:/{}-]{1,160}$")
_ROLES = {"ADMIN", "TEAM_LEADER", "DEVELOPER"}
_DETAILS = {
    "reason", "operation", "persistence", "commits", "changes", "changed_fields",
    "device_state", "previous_user_id", "recipient_id", "notification_id", "device_id",
    "delivery", "close_code", "duration_ms", "initiator_id", "initiator_role",
    "access_revoked", "refresh_revoked", "device_deactivated", "attempt",
    "change_count", "batch", "batches", "retention_days", "deleted_epics", "deleted_tickets",
}


def get_request_id() -> str | None:
    # middleware/__init__.py reexporta auth; diferir evita audit -> auth -> audit.
    from app.middleware.request_id import get_request_id as request_id

    return request_id()


def canonical(value: dict[str, Any]) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def identifier(value: object) -> str | None:
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        return None


def code(value: object, fallback: str = "unknown") -> str:
    text = str(value)
    return text if _CODE.fullmatch(text) else fallback


def safe_text(value: str, limit: int = 256) -> str:
    # Only used for User-Agent and technical messages; event details are stricter.
    from app.log_safety import redact

    return "".join(c if c.isprintable() else " " for c in redact(value))[:limit]


def details(values: dict[str, Any]) -> dict[str, Any]:
    """Nunca acepta texto libre, cuerpos, headers, tokens ni valores de campos."""
    result: dict[str, Any] = {}
    for key, value in values.items():
        if key not in _DETAILS:
            continue
        if isinstance(value, (bool, int)) or value is None:
            result[key] = value
        elif isinstance(value, str):
            result[key] = identifier(value) or code(value)
        elif key == "changes" and isinstance(value, list):
            result[key] = [
                {"type": code(v.get("type")), "id": identifier(v.get("id")),
                 "operation": code(v.get("operation")),
                 **({"affected_rows": v["affected_rows"] if isinstance(v["affected_rows"], int)
                     and v["affected_rows"] >= 0 else None} if "affected_rows" in v else {})}
                for v in value[:100] if isinstance(v, dict)
            ]
        elif key == "changed_fields" and isinstance(value, list):
            result[key] = [code(v) for v in value[:50]]
    return result


@dataclass
class AuditContext:
    actor: dict[str, Any] = field(default_factory=lambda: {
        "type": "anonymous", "id": None, "role": None, "verification": "none",
    })
    source: dict[str, Any] = field(default_factory=lambda: {"ip": None, "user_agent": None})
    method: str | None = None
    route: str = "unmatched"
    action: str = "request"
    request_id: str | None = None
    commits: int = 0
    effects: int = 0
    partial: bool = False
    scope: Any = field(default=None, repr=False)
    client_id: str | None = None


current: ContextVar[AuditContext | None] = ContextVar("audit_context", default=None)


@lru_cache(maxsize=32)
def route_patterns(app: Any) -> list[tuple[Any, str]]:
    # FastAPI >=0.141 guarda en scope.route la ruta HIJA, sin el prefix.
    # El contrato OpenAPI conserva el template completo; nunca inferirlo de
    # segmentos de URL suministrados por el cliente (pueden ser secretos).
    paths = list(app.openapi()["paths"]) if callable(getattr(app, "openapi", None)) else []
    paths.extend(path for path in (
        "/health", "/api/ws/{user_id}", getattr(app, "docs_url", None),
        getattr(app, "redoc_url", None), getattr(app, "openapi_url", None),
    ) if path and path not in paths)
    return [(compile_path(path)[0], path) for path in paths]


def refresh_route(context: AuditContext) -> None:
    if context.scope is not None:
        route = context.scope.get("route")
        context.route = getattr(route, "path", "unmatched")
        context.action = code(getattr(route, "name", "unmatched"))
        app = context.scope.get("app")
        if app:
            for pattern, template in route_patterns(app):
                if pattern.fullmatch(context.scope.get("path", "")):
                    context.route = template
                    break


def set_actor(user_id: object, role: object, verification: str = "user", *, client_id: object = None) -> None:
    context = current.get()
    if context is not None and (uid := identifier(user_id)):
        normalized = str(role)
        context.actor = {"type": "user", "id": uid,
                         "role": normalized if normalized in _ROLES else None,
                         "verification": code(verification)}
        context.client_id = identifier(client_id)


def set_platform_actor(account_id: object, verification: str) -> None:
    """Identidad de plataforma: distinguible y nunca con empresa ni rol empresarial."""
    context = current.get()
    if context is not None and (uid := identifier(account_id)):
        context.actor = {"type": "platform", "id": uid, "role": None, "verification": code(verification)}
        context.client_id = None


def set_client(client_id: object) -> None:
    """Empresa de una capacidad opaca verificada, sin identidad de usuario."""
    context = current.get()
    if context is not None:
        context.client_id = identifier(client_id)


def mark_partial() -> None:
    context = current.get()
    if context:
        context.partial = True


@contextmanager
def system_context(action: str, *, client_id: object = None) -> Iterator[None]:
    """Copia escalares: una tarea no comparte el actor mutable de su petición."""
    parent = current.get()
    if parent:
        refresh_route(parent)
    context = AuditContext(
        actor={"type": "system", "id": None, "role": None, "verification": "internal"},
        source=dict(parent.source) if parent else {"ip": None, "user_agent": None},
        request_id=parent.request_id if parent else get_request_id(),
        action=action,
        route=parent.route if parent else "internal",
        client_id=identifier(client_id),
    )
    token = current.set(context)
    try:
        yield
    finally:
        current.reset(token)


class AuditWriter:
    """Un stream por proceso; append+fsync antes de avanzar la cadena.

    El recolector mantiene offsets y, desde TRV-08, retira del spool solo streams
    ya entregados e inactivos más que el plazo mínimo de los planes.
    """

    def __init__(self, directory: str = "", key_file: str = "", required: bool = False):
        self.directory = Path(directory) if directory else None
        self.key: Ed25519PrivateKey | None = None
        self.key_id: str | None = None
        if key_file:
            key = serialization.load_pem_private_key(Path(key_file).read_bytes(), password=None)
            if not isinstance(key, Ed25519PrivateKey):
                raise ValueError("La clave de auditoría debe ser Ed25519")
            self.key = key
            public = key.public_key().public_bytes(serialization.Encoding.Raw,
                                                   serialization.PublicFormat.Raw)
            self.key_id = hashlib.sha256(public).hexdigest()[:32]
        if required and (not self.directory or not self.key):
            raise ValueError("Auditoría requerida: configurar spool y clave de firma")
        if self.directory:
            self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.stream = str(uuid4())
        self.sequence = 0
        self.previous = "0" * 64
        self.lock = threading.Lock()
        self.failed = False
        self.broken = False

    def write(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self.lock:
            if self.broken:
                raise OSError("audit.stream_unavailable")
            event = {**payload, "integrity": {
                "algorithm": "Ed25519" if self.key else "unsigned",
                "key_id": self.key_id, "stream_id": self.stream,
                "sequence": self.sequence + 1, "previous_hash": self.previous,
            }}
            digest = hashlib.sha256(canonical(event)).hexdigest()
            event["integrity"]["payload_sha256"] = digest
            event["integrity"]["signature"] = (
                base64.b64encode(self.key.sign(bytes.fromhex(digest))).decode() if self.key else None
            )
            if self.directory:
                # Exclusive process stream + lock avoids interleaved/partial concurrent records.
                path = self.directory / f"{self.stream}.jsonl"
                # Unbuffered I/O lets rollback remove even a short write without
                # a closing buffer appending those bytes a second time.
                with path.open("a+b", buffering=0) as output:
                    os.chmod(path, 0o600)
                    position = output.tell()
                    try:
                        record = canonical(event) + b"\n"
                        if output.write(record) != len(record):
                            raise OSError("audit.short_write")
                        os.fsync(output.fileno())
                    except BaseException:
                        self.failed = True
                        try:
                            output.truncate(position)
                            os.fsync(output.fileno())
                        except OSError:
                            # Never append another sequence to an ambiguous tail.
                            # Restart creates a new stream; preserve this one.
                            self.broken = True
                        raise
            self.sequence += 1
            self.previous = digest
            self.failed = False
        return event


_writer = AuditWriter()
_schema_version = 1


def configure_audit(directory: str = "", key_file: str = "", required: bool = False,
                    schema_version: int = 1) -> None:
    """v1 legacy intacto; solo el proceso multiempresa emite v2 (mapping ampliado antes)."""
    global _writer, _schema_version
    if schema_version not in {1, 2}:
        raise ValueError("audit.invalid_schema_version")
    _writer = AuditWriter(directory, key_file, required)
    _schema_version = schema_version
    # Alembic fileConfig puede deshabilitar loggers importados antes del lifespan.
    logger.disabled = False
    logger.setLevel(logging.INFO)
    logger.propagate = True


def audit_health() -> str:
    return "error" if _writer.failed else "ok"


def emit(action: str, outcome: str, *, kind: str = "security", resource_type: str | None = None,
         resource_id: object = None, http_status: int | None = None, **metadata: Any) -> None:
    """No convierte un commit/logout exitoso en fallo HTTP si el disco falla.

    Un fallo de escritura queda crítico en stderr/JSON y degrada readiness; el
    payload completo no se vuelca al logger de error (podría contener PII).
    """
    context = current.get() or AuditContext(
        actor={"type": "system", "id": None, "role": None, "verification": "internal"},
    )
    refresh_route(context)
    if outcome == "success" and (metadata.get("access_revoked") or metadata.get("refresh_revoked")):
        context.effects += 1
    target_client_id = metadata.pop("target_client_id", None)
    payload: dict[str, Any] = {
        "schema_version": _schema_version, "event_id": str(uuid4()),
        "occurred_at": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
        "kind": code(kind), "action": code(action), "outcome": code(outcome),
        "actor": dict(context.actor), "source": dict(context.source),
        "request_id": context.request_id or get_request_id(),
        "http": {"method": context.method, "route": context.route, "status": http_status},
        "resource": {"type": code(resource_type) if resource_type else None,
                     "id": identifier(resource_id)},
        "details": details(metadata),
    }
    if _schema_version == 2:
        # Empresa del actor verificado; el objetivo de una acción de plataforma va aparte.
        payload["client_id"] = context.client_id
        payload["target_client_id"] = identifier(target_client_id)
    try:
        event = _writer.write(payload)
    except Exception as exc:
        _writer.failed = True
        logger.critical("audit.spool_write_failed type=%s", type(exc).__name__)
        return
    logger.info("audit.event", extra={"audit_event": event})


def verify_event(event: dict[str, Any], public_key: Ed25519PublicKey) -> None:
    """El public key viene de configuración confiable, nunca del propio evento."""
    unsigned = {**event, "integrity": dict(event["integrity"])}
    integrity = unsigned["integrity"]
    signature = integrity.pop("signature")
    digest = integrity.pop("payload_sha256")
    public = public_key.public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    key_id = hashlib.sha256(public).hexdigest()[:32]
    if integrity["algorithm"] != "Ed25519" or integrity["key_id"] != key_id:
        raise ValueError("audit.untrusted_key")
    calculated = hashlib.sha256(canonical(unsigned)).hexdigest()
    if calculated != digest:
        raise ValueError("audit.content_modified")
    try:
        public_key.verify(base64.b64decode(signature, validate=True), bytes.fromhex(digest))
    except (InvalidSignature, ValueError) as exc:
        raise ValueError("audit.invalid_signature") from exc
