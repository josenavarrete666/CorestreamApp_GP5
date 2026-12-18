"""Verifica la identidad federada. Los permisos los resuelve CoreStream."""

import asyncio
import hashlib
import time
from functools import partial

from fastapi import HTTPException
from google.auth import exceptions
from google.auth.transport.requests import Request
from google.oauth2 import id_token
from redis.exceptions import RedisError

from app.config import get_settings
from app.redis_client import get_redis
from app.services.tenant_auth_service import AuthStateError


async def verify_google_credential(raw: str) -> tuple[str, str]:
    settings = get_settings()
    project = settings.GOOGLE_SSO_PROJECT_ID
    if not project:
        raise HTTPException(503, "Acceso con Google sin configurar")
    try:
        verify = partial(id_token.verify_firebase_token, raw, partial(Request(), timeout=5), audience=project)
        claims = await asyncio.to_thread(verify)
    except exceptions.TransportError as exc:
        raise HTTPException(503, "Google no está disponible en este momento") from exc
    except (exceptions.GoogleAuthError, TypeError, ValueError) as exc:
        raise HTTPException(401, "Credencial Google no válida") from exc

    now = int(time.time())
    firebase = claims.get("firebase")
    subject, email = claims.get("sub"), claims.get("email")
    authenticated = claims.get("auth_time")
    if (claims.get("iss") != f"https://securetoken.google.com/{project}"
            or not isinstance(firebase, dict) or firebase.get("sign_in_provider") != "google.com"
            or firebase.get("tenant") is not None
            or claims.get("email_verified") is not True
            or not isinstance(subject, str) or not 1 <= len(subject) <= 128
            or not isinstance(email, str) or not email
            or type(authenticated) is not int or not 0 <= now - authenticated < 300):
        raise HTTPException(401, "Credencial Google no válida")

    digest = hashlib.sha256(raw.encode()).hexdigest()
    key = f"corestream:{settings.ENVIRONMENT}:auth:google:used:{digest}"
    try:
        used = await (await get_redis()).set(key, "1", ex=300, nx=True)
    except (RedisError, RuntimeError) as exc:
        raise AuthStateError(503, "Estado de sesión no disponible", "AUTH_STATE_UNAVAILABLE") from exc
    if not used:
        raise HTTPException(401, "Vuelve a autenticarte con Google")
    return f"{project}:{subject}", email.strip().lower()
