"""Destino explícito de las herramientas operativas (TRV-01.5).

La revisión real de la base decide el modo: sobre legacy no se acepta empresa y
sobre multiempresa es obligatoria. Nunca hay empresa por defecto ni fallback, y
preparar los mappers candidatos solo ocurre si la base ya está migrada.
"""

from __future__ import annotations

import argparse
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_engine, get_session_maker
from app.models import User
from app.tenancy import (
    ClientContext,
    ClientTaskPrincipal,
    client_task_session_maker,
    prepare_candidate_mappers,
)
from app.tenancy_schema import CANDIDATE_REVISION, Client

ADVISORY_LOCK = 843003


class ToolTargetError(RuntimeError):
    """Destino ausente o incoherente; el mensaje no contiene datos sensibles."""


def add_client_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--client-code", help="Empresa destino; obligatoria en una base multiempresa")


async def is_multitenant_database() -> bool:
    async with get_engine().connect() as connection:
        return await connection.scalar(text("SELECT version_num FROM alembic_version")) == CANDIDATE_REVISION


async def resolve_target(client_code: str | None) -> ClientContext | None:
    if not await is_multitenant_database():
        if client_code:
            raise ToolTargetError("La base es legacy: no admite --client-code")
        return None
    if not client_code:
        raise ToolTargetError("La base es multiempresa: indicar --client-code")
    prepare_candidate_mappers()
    clients = Client.__table__
    async with get_engine().connect() as connection:
        row = (await connection.execute(select(clients).where(clients.c.code == client_code))).mappings().one_or_none()
    if row is None:
        raise ToolTargetError("Empresa destino inexistente")
    if row["status"] != "ACTIVE":
        raise ToolTargetError("Empresa destino suspendida")
    return ClientContext(row["id"], row["auth_version"], row["code"], row["name"], row["plan"])


async def require_legacy_database(tool: str) -> None:
    if await is_multitenant_database():
        raise ToolTargetError(f"{tool} es exclusiva de la instalación legacy")


def tool_session(client: ClientContext | None, purpose: str) -> AsyncSession:
    if client is None:
        return get_session_maker()()
    return client_task_session_maker()(principal=ClientTaskPrincipal(client, purpose))


async def email_taken_globally(email: str) -> bool:
    """Excepción acotada: el correo es único global y solo se devuelve un bool."""
    users = User.__table__
    async with get_engine().connect() as connection:
        return (await connection.execute(select(users.c.id).where(users.c.email == email))).first() is not None


@asynccontextmanager
async def client_tool_lock(client: ClientContext | None) -> AsyncIterator[None]:
    """La sesión limitada rechaza SQL textual: el lock vive en su propia conexión."""
    if client is None:
        yield
        return
    async with get_engine().connect() as connection:
        await connection.execute(text("SELECT pg_advisory_lock(:key)"), {"key": ADVISORY_LOCK})
        try:
            yield
        finally:
            await connection.execute(text("SELECT pg_advisory_unlock(:key)"), {"key": ADVISORY_LOCK})
            await connection.rollback()
