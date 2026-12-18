"""Sanitización de los logs técnicos; auditoría usa además una allowlist."""

from __future__ import annotations

import re
import traceback
from types import TracebackType

_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b")
_BEARER = re.compile(r"(?i)\bBearer\s+[^\s,;\"']+")
_SECRET = re.compile(
    r"(?i)([\"']?(?:password|hashed_password|old_password|new_password|access_token|refresh_token|"
    r"csrf_token|fcm_token|authorization|cookie|secret_key|private_key|token)[\"']?\s*[:=]\s*)"
    r"(?:\"[^\"]*\"|'[^']*'|[^\s,;}\]]+)"
)
_QUERY = re.compile(r"([?&](?:[^\s=&#]+)=)[^\s&#]*")
_CREDENTIAL_URL = re.compile(r"(\w+://)[^\s/@]+:[^\s/@]+@")
_SENSITIVE_PATH = re.compile(r"(/api/invitations/(?:accept/)?)[^/?\s\"']+")


def redact(value: str) -> str:
    value = _JWT.sub("[REDACTED_JWT]", value[:32768])
    value = _BEARER.sub("Bearer [REDACTED]", value)
    value = _SECRET.sub(r"\1[REDACTED]", value)
    value = _QUERY.sub(r"\1[REDACTED]", value)
    value = _CREDENTIAL_URL.sub(r"\1[REDACTED]@", value)
    return _SENSITIVE_PATH.sub(r"\1[REDACTED]", value)


def safe_exception(exc_type: type[BaseException] | None, tb: TracebackType | None) -> str:
    # No exception values, SQL parameters, source-code lines, or local variables.
    frames = traceback.extract_tb(tb) if tb else []
    lines = ["Traceback (frames only; exception values redacted):"]
    lines.extend(f"  {frame.filename}:{frame.lineno} in {frame.name}" for frame in frames)
    lines.append(exc_type.__name__ if exc_type else "Exception")
    return "\n".join(lines)
