"""Bootstrap del operador de plataforma TRV-01.6; nunca imprime ni cambia contraseñas.

Uso, sobre una base ya migrada a la revisión multiempresa:
    python -m app.scripts.create_platform_operator --email op@example.com \\
        --full-name "Operador" --prompt-password

Idempotente: si el correo ya existe no modifica su hash ni su estado y termina con
código 0. No crea filas `users` ni promueve un ADMIN empresarial.
"""

from __future__ import annotations

import argparse
import asyncio
import getpass
import json
import sys
from pathlib import Path
from typing import cast
from uuid import uuid4

from sqlalchemy import Table, select
from sqlalchemy.exc import IntegrityError

from app.database import dispose_engine, get_engine
from app.scripts.tool_target import ToolTargetError, is_multitenant_database
from app.services.auth_service import AuthService
from app.tenancy_schema import PlatformAccount

MIN_LENGTH, MAX_LENGTH = 12, 128


async def create_operator(email: str, full_name: str, password: str | None) -> str:
    if not await is_multitenant_database():
        raise ToolTargetError("La base no está en la revisión multiempresa")
    email = email.strip().lower()
    accounts = cast(Table, PlatformAccount.__table__)
    async with get_engine().connect() as connection:
        if (await connection.execute(select(accounts.c.id).where(accounts.c.email == email))).first():
            return "exists"
    if password is None:
        raise ToolTargetError("La cuenta no existe: se requiere una fuente de contraseña")
    if not MIN_LENGTH <= len(password) <= MAX_LENGTH:
        raise ToolTargetError(f"La contraseña debe tener entre {MIN_LENGTH} y {MAX_LENGTH} caracteres")
    hashed = AuthService.hash_password(password)
    try:
        async with get_engine().begin() as connection:
            await connection.execute(accounts.insert().values(
                id=uuid4(), email=email, full_name=full_name.strip(), hashed_password=hashed))
    except IntegrityError:
        return "exists"  # Ejecución concurrente: el primero conserva su credencial.
    return "created"


def read_password(args: argparse.Namespace) -> str | None:
    if args.password_file:
        return args.password_file.read_text(encoding="utf-8").rstrip("\r\n")
    if args.prompt_password:
        value = getpass.getpass("Contraseña: ")
        if value != getpass.getpass("Confirmar contraseña: "):
            raise ToolTargetError("Las contraseñas no coinciden")
        return value
    return None


async def run(args: argparse.Namespace) -> int:
    try:
        result = await create_operator(args.email, args.full_name, read_password(args))
        print(json.dumps({"event": "platform.operator", "status": result}))
        return 0
    except (ToolTargetError, OSError) as exc:
        print(f"Operador no preparado: {exc if isinstance(exc, ToolTargetError) else type(exc).__name__}")
        return 1
    finally:
        await dispose_engine()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--email", required=True)
    parser.add_argument("--full-name", required=True)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--password-file", type=Path)
    source.add_argument("--prompt-password", action="store_true")
    sys.exit(asyncio.run(run(parser.parse_args())))


if __name__ == "__main__":
    main()
