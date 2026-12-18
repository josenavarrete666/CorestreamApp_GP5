"""TRV-01.3: contexto/HTTP candidatos sobre PostgreSQL y Redis propios marcados.

Proceso separado de las suites legacy: TRV01_CONTEXT_TESTS=1 y las guardias de
TRV-01.2 son obligatorias. No usa Firebase, archivos ni datos de una instalación.
"""

import asyncio
import hashlib
import importlib
import os
import time
from dataclasses import FrozenInstanceError
from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
import pytest_asyncio
import redis.asyncio as aioredis
import sqlalchemy as sa
from fastapi import Depends
from httpx import ASGITransport, AsyncClient
from jose import jwt
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased, selectinload

from alembic import command
from app.audit import system_context
from app.config import get_settings
from app.database import configure_engine
from app.middleware.auth import create_access_token
from app.models import Base, Invitation, Role, Team, Ticket, User, UserDevice
from app.redis_client import get_redis
from app.services import tenant_auth_service as auth
from app.services import tenant_google_auth as google
from app.services.auth_service import AuthService
from app.services.tenant_second_factor import totp_at
from app.tenancy import (
    BUSINESS_AUDIENCE,
    PLATFORM_AUDIENCE,
    BusinessPrincipal,
    BusinessSession,
    ClientContext,
    PlatformPrincipal,
    TenantBoundaryError,
    business_session_maker,
    platform_session_maker,
)
from app.tenancy_candidate import create_candidate_app
from app.tenancy_schema import TENANT_TABLES, Client, PlatformAccount, build_tenancy_metadata
from scripts.check_tenancy_migration import configuration, verification_engine

pytestmark = [pytest.mark.skipif(os.environ.get("TRV01_CONTEXT_TESTS") != "1",
                                reason="requiere ensayo de contexto TRV-01 en proceso separado"),
              pytest.mark.asyncio(loop_scope="session")]
PASSWORD = "SyntheticContext123!"
PLATFORM_PASSWORD = "SyntheticPlatform456!"


@pytest.fixture(scope="session")
def prepared():
    engine = verification_engine()
    with engine.begin() as connection:
        connection.exec_driver_sql("DROP SCHEMA public CASCADE")
        connection.exec_driver_sql("CREATE SCHEMA public")
    command.upgrade(configuration(candidate=True), "head")
    # Pool de una conexión para acreditar reutilización A/B, también tras rollback.
    get_settings().DB_POOL_SIZE = 1
    get_settings().DB_MAX_OVERFLOW = 0
    configure_engine(os.environ["TEST_DATABASE_URL"])
    app = create_candidate_app()

    @app.get("/test/admin", include_in_schema=False)
    async def admin_probe(user: User = Depends(auth.require_business_role("ADMIN"))):
        return {"id": str(user.id)}

    yield engine, app
    engine.dispose()


@pytest_asyncio.fixture(scope="session", loop_scope="session")
async def runtime(prepared):
    async with prepared[1].router.lifespan_context(prepared[1]):
        yield prepared


@pytest_asyncio.fixture(loop_scope="session")
async def dataset(runtime):
    engine, app = runtime
    # Revalidar propiedad antes de cada limpieza; el marcador no vive en public.
    guard = verification_engine()
    guard.dispose()
    tables = build_tenancy_metadata().tables
    groups = {}
    with engine.begin() as connection:
        connection.exec_driver_sql("TRUNCATE clients, platform_accounts CASCADE")
        roles = dict(connection.execute(sa.select(Role.name, Role.id)).all())
        password_hash = AuthService.hash_password(PASSWORD)
        for label in ("a", "b"):
            cid = uuid4()
            ids = {name: uuid4() for name in TENANT_TABLES}
            users = {"DEVELOPER": ids["users"], "TEAM_LEADER": uuid4(), "ADMIN": uuid4()}
            emails = {role: f"{label}-{role.lower()}@example.com" for role in users}
            connection.execute(Client.__table__.insert().values(id=cid, code=f"company-{label}", name=f"Company {label}",
                                                                plan="PROFESSIONAL"))
            for role, uid in users.items():
                connection.execute(tables["users"].insert().values(
                    id=uid, client_id=cid, email=emails[role], full_name=f"{label} {role}",
                    hashed_password=password_hash, role_id=roles[role], preferences={"theme": "dark"},
                ))
            now = datetime.now(timezone.utc)
            reset_raw = f"synthetic-reset-{uuid4().hex}"
            values = {
                "applications": {"name": f"Application {label}", "owner_id": ids["users"]},
                "teams": {"name": "Same team name"},
                "team_members": {"team_id": ids["teams"], "user_id": ids["users"], "name": "Member"},
                "epics": {"title": "Epic", "application_id": ids["applications"], "team_id": ids["teams"]},
                "tickets": {"title": f"Ticket {label}", "epic_id": ids["epics"], "assignee_id": ids["users"],
                            "created_by_id": ids["users"], "linked_ticket_id": ids["tickets"]},
                "subtasks": {"title": "Subtask", "ticket_id": ids["tickets"]},
                "ticket_events": {"ticket_id": ids["tickets"], "user_id": ids["users"], "event_type": "CREATED"},
                "documents": {"filename": "metadata-only.txt", "file_path": f"documents/{uuid4()}", "file_size": 1,
                              "mime_type": "text/plain", "epic_id": ids["epics"], "uploaded_by_id": ids["users"]},
                "notifications": {"user_id": ids["users"], "ticket_id": ids["tickets"],
                                  "title": "Notification", "message": "Fixture", "type": "SYSTEM"},
                "incidents": {"title": "Incident", "application_id": ids["applications"], "created_by_id": ids["users"]},
                "meetings": {"title": "Meeting", "scheduled_at": now, "application_id": ids["applications"]},
                "meeting_attendances": {"meeting_id": ids["meetings"], "user_id": ids["users"]},
                "invitations": {"email": f"invite-{label}@example.com", "token_hash": uuid4().hex * 2,
                                "role": "ADMIN", "expires_at": now + timedelta(days=1)},
                "password_reset_tokens": {"user_id": ids["users"], "token_hash": hashlib.sha256(reset_raw.encode()).hexdigest(),
                                          "expires_at": now + timedelta(hours=1)},
                "user_devices": {"user_id": ids["users"], "token": f"synthetic-fcm-{label}",
                                 "platform": "ANDROID", "last_seen_at": now},
            }
            for name, row in values.items():
                connection.execute(tables[name].insert().values(id=ids[name], client_id=cid, **row))
            groups[label] = {"client_id": cid, "ids": ids, "users": users, "emails": emails, "reset": reset_raw,
                             "principal": BusinessPrincipal(ids["users"], ClientContext(cid, 1, f"company-{label}",
                                                                                     f"Company {label}", "PROFESSIONAL"), "DEVELOPER")}
        pid = uuid4()
        email = groups["a"]["emails"]["DEVELOPER"]
        connection.execute(PlatformAccount.__table__.insert().values(
            id=pid, email=email, full_name="Platform operator", hashed_password=AuthService.hash_password(PLATFORM_PASSWORD)))
        groups["platform"] = PlatformPrincipal(pid, 1, email, "Platform operator")
    redis = await get_redis()
    for pattern in ("corestream:test:auth:*", "corestream:ratelimit:*"):
        async for key in redis.scan_iter(match=pattern):
            await redis.delete(key)
    return groups


@pytest_asyncio.fixture(loop_scope="session")
async def client(runtime, dataset):
    async with AsyncClient(transport=ASGITransport(app=runtime[1]), base_url="http://testserver") as client:
        yield client


async def login(client, dataset, label="a", role="DEVELOPER"):
    platform = label == "platform"
    email = dataset["platform"].email if platform else dataset[label]["emails"][role]
    path = "/api/platform/auth" if platform else "/api/auth"
    response = await client.post(f"{path}/login", json={"email": email, "password": PLATFORM_PASSWORD if platform else PASSWORD})
    assert response.status_code == 200, response.text
    prefix = "platform_" if platform else ""
    return {"access": response.json()["access_token"], "refresh": response.cookies[f"{prefix}refresh_token"],
            "csrf": response.cookies[f"{prefix}csrf_token"], "response": response}


def bearer(tokens):
    return {"Authorization": f"Bearer {tokens['access']}"}


async def test_new08_security_policy_and_federated_login(client, dataset, monkeypatch):
    project = "corestream-test"
    monkeypatch.setattr(get_settings(), "GOOGLE_SSO_PROJECT_ID", project)
    email = dataset["a"]["emails"]["DEVELOPER"]

    def identity(raw, request, *, audience):
        assert audience == project
        return {
            "sub": "synthetic-google-user", "email": email, "email_verified": True,
            "iss": f"https://securetoken.google.com/{project}",
            "auth_time": int(time.time()),
            "firebase": {"sign_in_provider": "password" if raw == "wrong-provider" else "google.com"},
        }

    monkeypatch.setattr(google.id_token, "verify_firebase_token", identity)
    developer = await login(client, dataset)
    admin = await login(client, dataset, role="ADMIN")
    company_b = await login(client, dataset, label="b")
    policy = {"mfa_required": False, "google_sso_enabled": True}
    scope = "/api/auth"
    assert (await client.put(f"{scope}/security", headers=bearer(developer), json=policy)).status_code == 403
    assert (await client.put(f"{scope}/security", headers=bearer(admin),
                             json={**policy, "client_id": str(dataset["b"]["client_id"])})).status_code == 422
    assert (await client.put(f"{scope}/security", headers=bearer(admin), json=policy)).status_code == 200
    assert (await client.get(f"{scope}/me", headers=bearer(developer))).status_code == 401
    assert (await client.get(f"{scope}/me", headers=bearer(company_b))).status_code == 200
    for credential in ("unlinked", "wrong-provider"):
        assert (await client.post(f"{scope}/google", json={"id_token": credential})).status_code == 401

    developer = await login(client, dataset)
    linked = await client.post(f"{scope}/google/link", headers=bearer(developer),
                               json={"id_token": "link-token", "password": PASSWORD})
    assert linked.status_code == 204, linked.text
    google_session = await client.post(f"{scope}/google", json={"id_token": "linked-first-login"})
    assert google_session.status_code == 200, google_session.text
    google_auth = bearer({"access": google_session.json()["access_token"]})
    who = (await client.get(f"{scope}/me", headers=google_auth)).json()
    assert who["role"] == "DEVELOPER" and who["client_id"] == str(dataset["a"]["client_id"])
    assert (await client.post(f"{scope}/google", json={"id_token": "linked-first-login"})).status_code == 401

    admin = await login(client, dataset, role="ADMIN")
    assert (await client.put(f"{scope}/security", headers=bearer(admin),
                             json={**policy, "mfa_required": True})).status_code == 200
    assert (await client.get(f"{scope}/me", headers=google_auth)).status_code == 401
    company_b_settings = (await client.get(f"{scope}/security", headers=bearer(company_b))).json()
    assert company_b_settings["mfa_required"] is False and company_b_settings["google_sso_enabled"] is False
    password = await client.post(f"{scope}/login", json={"email": email, "password": PASSWORD})
    assert password.status_code == 202 and "access_token" not in password.json()
    pending = await client.post(f"{scope}/google", json={"id_token": "linked-mfa-login"})
    assert pending.status_code == 202 and "access_token" not in pending.json()
    assert pending.cookies.get("refresh_token") is None
    challenge = pending.json()
    secret = challenge["setup_key"]
    code = totp_at(secret, int(time.time()) // 30)
    wrong_code = "not-a-valid-code"
    payload = {"challenge_id": challenge["challenge_id"], "code": wrong_code}
    assert (await client.post(f"{scope}/mfa/verify", json=payload)).json()["code"] == "MFA_INVALID_CODE"
    response = await client.post(f"{scope}/mfa/verify", json={**payload, "code": code})
    assert response.status_code == 200, response.text
    replay = await client.post(f"{scope}/mfa/verify", json={**payload, "code": code})
    assert replay.status_code == 401 and replay.json()["code"] == "MFA_EXPIRED"
    renewed = await client.post(f"{scope}/refresh", headers={"X-CSRF-Token": response.cookies["csrf_token"]})
    assert renewed.status_code == 200, renewed.text
    headers = bearer({"access": renewed.json()["access_token"]})
    assert (await client.get(f"{scope}/security", headers=headers)).json()["mfa_enrolled"] is True

    next_login = await client.post(f"{scope}/login", json={"email": email, "password": PASSWORD})
    assert next_login.status_code == 202 and next_login.json()["setup_key"] is None
    payload = {"challenge_id": next_login.json()["challenge_id"], "code": code}
    replay = await client.post(f"{scope}/mfa/verify", json=payload)
    assert replay.status_code == 401 and replay.json()["code"] == "MFA_INVALID_CODE"
    recovery = challenge["recovery_code"]
    assert (await client.post(f"{scope}/mfa/verify", json={**payload, "code": recovery})).status_code == 200
    next_login = await client.post(f"{scope}/login", json={"email": email, "password": PASSWORD})
    payload = {"challenge_id": next_login.json()["challenge_id"], "code": recovery}
    assert (await client.post(f"{scope}/mfa/verify", json=payload)).status_code == 401


async def test_new08_invitation_links_verified_google_to_invited_role(client, dataset, runtime, monkeypatch):
    project = "corestream-test"
    monkeypatch.setattr(get_settings(), "GOOGLE_SSO_PROJECT_ID", project)
    email = "invite-a@example.com"
    raw = f"synthetic-invitation-{uuid4().hex}"
    with runtime[0].begin() as connection:
        connection.execute(sa.update(Client).where(Client.id == dataset["a"]["client_id"])
                           .values(google_sso_enabled=True))
        connection.execute(sa.update(Invitation).where(Invitation.id == dataset["a"]["ids"]["invitations"])
                           .values(token_hash=hashlib.sha256(raw.encode()).hexdigest(), role="DEVELOPER"))

    def identity(raw_token, request, *, audience):
        assert audience == project
        return {
            "sub": "synthetic-invited-google-user",
            "email": "other@example.com" if raw_token == "different-email" else email,
            "email_verified": True,
            "iss": f"https://securetoken.google.com/{project}",
            "auth_time": int(time.time()),
            "firebase": {"sign_in_provider": "google.com"},
        }

    monkeypatch.setattr(google.id_token, "verify_firebase_token", identity)
    invite = f"/api/invitations/{raw}"
    assert (await client.get(invite)).json()["google_sso_enabled"] is True
    body = {"full_name": "Invited developer", "password": PASSWORD}
    mismatch = await client.post(f"{invite}/accept", json={**body, "google_id_token": "different-email"})
    assert mismatch.status_code == 409
    assert (await client.get(invite)).json()["is_used"] is False
    accepted = await client.post(f"{invite}/accept", json={**body, "google_id_token": "matching-email"})
    assert accepted.status_code == 201, accepted.text
    assert (await client.get(invite)).json()["is_used"] is True
    session = await client.post("/api/auth/google", json={"id_token": "invited-google-login"})
    assert session.status_code == 200, session.text
    headers = bearer({"access": session.json()["access_token"]})
    profile = (await client.get("/api/auth/me", headers=headers)).json()
    assert profile["email"] == email
    assert profile["role"] == "DEVELOPER" and profile["client_id"] == str(dataset["a"]["client_id"])
    assert (await client.get("/api/auth/security", headers=headers)).json()["google_linked"] is True


async def test_new08_developer_enrolls_in_personal_mfa(client, dataset):
    scope = "/api/auth"
    developer = await login(client, dataset)
    other = await login(client, dataset, label="b")
    dev_headers = bearer(developer)
    assert (await client.post(f"{scope}/mfa/enroll", headers=dev_headers, json={"password": "wrong"})).status_code == 403
    started = await client.post(f"{scope}/mfa/enroll", headers=dev_headers, json={"password": PASSWORD})
    assert started.status_code == 200, started.text
    challenge = started.json()
    assert started.headers["cache-control"] == "no-store" and challenge["recovery_code"]
    code = totp_at(challenge["setup_key"], int(time.time()) // 30)
    payload = {"challenge_id": challenge["challenge_id"], "code": code}
    verify = f"{scope}/mfa/enroll/verify"
    assert (await client.post(verify, headers=bearer(other), json=payload)).status_code == 400
    assert (await client.post(f"{scope}/mfa/verify", json=payload)).status_code == 401
    invalid = await client.post(verify, headers=dev_headers, json={**payload, "code": "not-a-valid-code"})
    assert invalid.status_code == 400 and invalid.json()["code"] == "MFA_INVALID_CODE"
    response = await client.post(verify, headers=dev_headers, json=payload)
    assert response.status_code == 200, response.text
    assert (await client.get(f"{scope}/me", headers=dev_headers)).status_code == 401
    assert (await client.post(f"{scope}/refresh",
                             headers={"X-CSRF-Token": response.cookies["csrf_token"]})).status_code == 200
    settings = (await client.get(f"{scope}/security",
                                 headers=bearer({"access": response.json()["access_token"]}))).json()
    assert settings["mfa_enrolled"] is True and settings["mfa_required"] is False
    next_login = await client.post(f"{scope}/login", json={"email": dataset["a"]["emails"]["DEVELOPER"],
                                                          "password": PASSWORD})
    assert next_login.status_code == 202 and next_login.json()["setup_key"] is None


async def test_new08_password_reset_invalidates_pending_enrollment(client, dataset):
    admin = await login(client, dataset, role="ADMIN")
    scope = "/api/auth"
    email = dataset["a"]["emails"]["DEVELOPER"]
    policy = {"mfa_required": True, "google_sso_enabled": False}
    assert (await client.put(f"{scope}/security", headers=bearer(admin), json=policy)).status_code == 200

    pending = await client.post(f"{scope}/login", json={"email": email, "password": PASSWORD})
    assert pending.status_code == 202
    old_challenge = pending.json()
    new_password = "ChangedContext123!"
    reset = await client.post(
        f"{scope}/password-reset/confirm",
        json={"token": dataset["a"]["reset"], "new_password": new_password},
    )
    assert reset.status_code == 200

    stale = await client.post(f"{scope}/mfa/verify", json={
        "challenge_id": old_challenge["challenge_id"],
        "code": totp_at(old_challenge["setup_key"], int(time.time()) // 30),
    })
    assert stale.status_code == 401 and stale.json()["code"] == "MFA_EXPIRED"

    pending = await client.post(f"{scope}/login", json={"email": email, "password": new_password})
    assert pending.status_code == 202
    new_challenge = pending.json()
    assert new_challenge["challenge_id"] != old_challenge["challenge_id"]
    verified = await client.post(f"{scope}/mfa/verify", json={
        "challenge_id": new_challenge["challenge_id"],
        "code": totp_at(new_challenge["setup_key"], int(time.time()) // 30),
    })
    assert verified.status_code == 200
    profile = await client.get(f"{scope}/me", headers=bearer({"access": verified.json()["access_token"]}))
    assert profile.status_code == 200
    assert profile.json()["role"] == "DEVELOPER"
    assert profile.json()["client_id"] == str(dataset["a"]["client_id"])


async def test_new08_totp_rfc_vector():
    assert totp_at("GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ", 59 // 30, digits=8) == "94287082"


def signed(data):
    settings = get_settings()
    return jwt.encode(data, settings.SECRET_KEY, algorithm=settings.ALGORITHM)


async def test_principal_and_session_are_immutable_and_cannot_mix_legacy_process(dataset):
    principal = dataset["a"]["principal"]
    with pytest.raises(FrozenInstanceError):
        principal.client.id = dataset["b"]["client_id"]
    with pytest.raises(TenantBoundaryError):
        BusinessSession(principal=None)
    with pytest.raises(TenantBoundaryError):
        BusinessSession(principal=dataset["platform"])
    with pytest.raises(TenantBoundaryError):
        importlib.import_module("app.main")
    async with business_session_maker()(principal=principal) as db:
        with pytest.raises(AttributeError):
            db.sync_session.principal = dataset["b"]["principal"]


async def test_all_sixteen_tables_and_identity_lookup_are_scoped(dataset):
    models = {mapper.local_table.name: mapper.class_ for mapper in Base.registry.mappers}
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        db.info["client_id"] = dataset["b"]["client_id"]  # No es una vía de cambio/bypass.
        for table in TENANT_TABLES:
            rows = (await db.scalars(sa.select(models[table]))).all()
            assert rows and all(row.client_id == dataset["a"]["client_id"] for row in rows)
            assert await db.get(models[table], dataset["b"]["ids"][table]) is None


async def test_aliases_joins_relationships_counts_subqueries_and_cte(dataset):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        users = (await db.scalars(sa.select(User).options(selectinload(User.assigned_tickets), selectinload(User.role)))).all()
        assert len(users) == 3 and sum(len(user.assigned_tickets) for user in users) == 1
        alias = aliased(User)
        assert await db.get(User, dataset["b"]["ids"]["users"]) is None
        assert not (await db.scalars(sa.select(alias).where(alias.id == dataset["b"]["ids"]["users"]))).all()
        count = await db.scalar(sa.select(sa.func.count()).select_from(Ticket).join(User, Ticket.assignee_id == User.id))
        assert count == 1
        nested = sa.select(User.id).cte("bounded_users")
        rows = (await db.scalars(sa.select(User).where(User.id.in_(sa.select(nested.c.id))))).all()
        assert len(rows) == 3
        other = aliased(User)
        exists = sa.select(other.id).where(other.email == "b-developer@example.com").exists()
        assert not (await db.scalars(sa.select(User).where(exists))).all()
        assert await db.scalar(sa.select(sa.func.count(User.id)).where(User.id == dataset["b"]["ids"]["users"])) == 0
        with pytest.raises(TenantBoundaryError):
            await db.scalar(sa.select(sa.exists().where(User.id == dataset["b"]["ids"]["users"])))


async def test_concurrent_a_b_commit_rollback_savepoint_and_single_connection_pool(dataset):
    async def cycle(label):
        async with business_session_maker()(principal=dataset[label]["principal"]) as db:
            for _ in range(4):
                assert (await db.scalars(sa.select(Team.id))).all() == [dataset[label]["ids"]["teams"]]
                nested = await db.begin_nested()
                await db.execute(sa.update(Team).values(name=f"temporary-{label}"))
                await nested.rollback()
                assert await db.scalar(sa.select(Team.name)) == "Same team name"
                await db.rollback()
                await asyncio.sleep(0)
            await db.commit()
    await asyncio.gather(cycle("a"), cycle("b"))


async def test_execution_parameters_cannot_override_the_injected_company(dataset):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        rows = (await db.scalars(sa.select(Team), {"client_id_1": dataset["b"]["client_id"]})).all()
        assert rows and all(row.client_id == dataset["a"]["client_id"] for row in rows)
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.select(Team), {"_corestream_client_context": dataset["b"]["client_id"]})
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.select(Team).where(Team.client_id == sa.bindparam("_corestream_client_context", dataset["b"]["client_id"])))


async def test_orm_assignment_changes_and_detached_identity_map_cannot_cross_company(dataset):
    async with business_session_maker()(principal=dataset["b"]["principal"]) as other:
        detached = await other.get(Team, dataset["b"]["ids"]["teams"])
        other.expunge(detached)
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        team = Team(name="New owned team")
        db.add(team)
        await db.commit()
        assert team.client_id == dataset["a"]["client_id"]
        with pytest.raises(TenantBoundaryError):
            db.add(Team(name="Wrong company", client_id=dataset["b"]["client_id"]))
        with pytest.raises(TenantBoundaryError):
            db.add(detached)
        assert await db.get(Team, detached.id) is None
        team.client_id = dataset["b"]["client_id"]
        with pytest.raises(TenantBoundaryError):
            await db.flush()
        await db.rollback()


async def test_bulk_update_and_delete_are_bounded_and_membership_cannot_be_updated(dataset):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        with system_context("tenancy.bulk"):
            result = await db.execute(sa.update(Team).values(name="Changed only A"))
            assert result.rowcount == 1
            await db.commit()
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.update(Team).values(client_id=dataset["b"]["client_id"]))
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.update(Team), [{"id": dataset["b"]["ids"]["teams"], "name": "Wrong"}])
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.update(Team).where(User.email == "b-developer@example.com").values(name="Implicit foreign FROM"))
        result = await db.execute(sa.delete(Team))
        assert result.rowcount == 1
        await db.commit()
    async with business_session_maker()(principal=dataset["b"]["principal"]) as db:
        assert await db.scalar(sa.select(Team.name)) == "Same team name"


async def test_foreign_reference_is_rejected_on_commit_and_context_survives_rollback(dataset):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        ticket = await db.get(Ticket, dataset["a"]["ids"]["tickets"])
        ticket.assignee_id = dataset["b"]["ids"]["users"]
        with pytest.raises(IntegrityError):
            await db.commit()
        await db.rollback()
        assert await db.get(Ticket, dataset["b"]["ids"]["tickets"]) is None
        assert (await db.get(Ticket, dataset["a"]["ids"]["tickets"])).assignee_id == dataset["a"]["ids"]["users"]


@pytest.mark.parametrize("query", [
    lambda: sa.text("SELECT * FROM users"),
    lambda: sa.select(User.__table__),
    lambda: sa.select(User.id, User.__table__.c.email),
    lambda: sa.select(User.id).where(User.id.in_(sa.select(User.__table__.c.id))),
    lambda: sa.select(User).where(sa.exists().where(aliased(User).email == "b-developer@example.com")),
    lambda: sa.select(Role.id).where(User.role_id == Role.id, User.email == "b-developer@example.com"),
    lambda: sa.select(User, User.__table__.alias("raw_other_company")),
    lambda: sa.select(User.id, sa.literal_column("(SELECT count(*) FROM users)")),
    lambda: sa.insert(Team).values(name="Unreviewed insert"),
])
async def test_core_textual_mixed_and_bulk_insert_are_rejected(dataset, query):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        with pytest.raises(TenantBoundaryError):
            await db.execute(query())


async def test_connection_old_bulk_catalog_and_platform_boundaries(dataset):
    async with business_session_maker()(principal=dataset["a"]["principal"]) as db:
        assert len((await db.scalars(sa.select(Role))).all()) == 3
        for query in (sa.select(Client), sa.select(PlatformAccount), sa.update(Role).values(description="Forbidden")):
            with pytest.raises(TenantBoundaryError):
                await db.execute(query)
        with pytest.raises(TenantBoundaryError):
            await db.connection()
        with pytest.raises(TenantBoundaryError):
            db.sync_session.bulk_save_objects([Team(name="Bypass")])
        with pytest.raises(TenantBoundaryError):
            db.add(Role(name="FORBIDDEN"))
    async with platform_session_maker()(principal=dataset["platform"]) as db:
        assert len((await db.scalars(sa.select(Client))).all()) == 2
        with pytest.raises(TenantBoundaryError):
            await db.execute(sa.select(User))


async def test_login_profile_refresh_context_and_mass_assignment(client, dataset):
    tokens = await login(client, dataset)
    assert tokens["response"].json()["client_id"] == str(dataset["a"]["client_id"])
    profile = await client.get("/api/auth/me", headers={**bearer(tokens), "x-client-id": str(dataset["b"]["client_id"])},
                               params={"client_id": str(dataset["b"]["client_id"])})
    assert profile.status_code == 200
    assert profile.json()["client"] == {"id": str(dataset["a"]["client_id"]), "code": "company-a", "name": "Company a"}
    assert "hashed_password" not in profile.json()
    update = await client.put("/api/auth/me", headers=bearer(tokens), json={"client_id": str(dataset["b"]["client_id"])})
    assert update.status_code == 422
    assert (await client.put("/api/auth/me", headers=bearer(tokens), json={"full_name": "New own name"})).status_code == 200
    response = await client.post("/api/auth/refresh", headers={"x-csrf-token": tokens["csrf"]})
    assert response.status_code == 200 and response.json()["client_id"] == str(dataset["a"]["client_id"])
    assert response.cookies["refresh_token"] != tokens["refresh"]


async def test_password_change_preserves_validation_and_own_session(client, dataset):
    tokens = await login(client, dataset)
    denied = await client.post("/api/auth/change-password", headers=bearer(tokens),
                               json={"old_password": "WrongPassword123!", "new_password": "ChangedContext123!"})
    assert denied.status_code == 400
    changed = await client.post("/api/auth/change-password", headers=bearer(tokens),
                                json={"old_password": PASSWORD, "new_password": "ChangedContext123!"})
    assert changed.status_code == 200
    assert (await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"],
                                                      "password": "ChangedContext123!"})).status_code == 200


@pytest.mark.parametrize("role", ["ADMIN", "TEAM_LEADER", "DEVELOPER"])
async def test_business_and_platform_audiences_are_disjoint_for_all_roles(client, dataset, role):
    business = await login(client, dataset, role=role)
    platform = await login(client, dataset, "platform")
    assert (await client.get("/api/platform/auth/me", headers=bearer(business))).status_code == 401
    assert (await client.get("/api/auth/me", headers=bearer(platform))).status_code == 401
    body = jwt.get_unverified_claims(platform["access"])
    assert body["aud"] == PLATFORM_AUDIENCE and "client_id" not in body and "role" not in body
    wrong_password = await client.post("/api/platform/auth/login", json={"email": dataset["platform"].email, "password": PASSWORD})
    assert wrong_password.status_code == 401


@pytest.mark.parametrize("change", [
    {"client_id": None}, {"client_id": "not-a-uuid"}, {"client_id": 7},
    {"client_auth_version": True}, {"client_auth_version": 0}, {"client_auth_version": "1"},
    {"aud": None}, {"aud": [BUSINESS_AUDIENCE, PLATFORM_AUDIENCE]},
    {"type": "refresh"}, {"sub": "not-a-uuid"}, {"exp": "4000000000"},
    {"jti": "not-a-uuid"}, {"role": "PLATFORM_ADMIN"},
])
async def test_malformed_or_wrong_purpose_signed_claims_are_rejected(client, dataset, change):
    tokens = await login(client, dataset)
    payload = jwt.get_unverified_claims(tokens["access"])
    for key, value in change.items():
        if value is None:
            payload.pop(key)
        else:
            payload[key] = value
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {signed(payload)}"})).status_code == 401


async def test_legacy_mismatch_stale_version_inactive_account_and_effective_role(client, dataset, runtime):
    tokens = await login(client, dataset)
    old = create_access_token({"sub": str(dataset["a"]["ids"]["users"]), "role": "ADMIN"})
    assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {old}"})).status_code == 401
    payload = jwt.get_unverified_claims(tokens["access"])
    for change in ({"client_id": str(dataset["b"]["client_id"])}, {"client_auth_version": 99}):
        assert (await client.get("/api/auth/me", headers={"Authorization": f"Bearer {signed({**payload, **change})}"})).status_code == 401
    forged_role = {"Authorization": f"Bearer {signed({**payload, 'role': 'ADMIN'})}"}
    assert (await client.get("/test/admin", headers=forged_role)).status_code == 403
    with runtime[0].begin() as connection:
        connection.execute(User.__table__.update().where(User.id == dataset["a"]["ids"]["users"]).values(is_active=False))
    assert (await client.get("/api/auth/me", headers=bearer(tokens))).status_code == 401


async def test_suspension_blocks_login_refresh_access_and_reactivation_does_not_revive_tokens(client, dataset, runtime):
    tokens = await login(client, dataset)
    with runtime[0].begin() as connection:
        connection.execute(Client.__table__.update().where(Client.id == dataset["a"]["client_id"]).values(status="SUSPENDED", auth_version=2))
    responses = [await client.get("/api/auth/me", headers=bearer(tokens)),
                 await client.post("/api/auth/refresh", headers={"x-csrf-token": tokens["csrf"]}),
                 await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": PASSWORD})]
    assert all(response.status_code == 403 and response.json()["code"] == "CLIENT_SUSPENDED" for response in responses)
    with runtime[0].begin() as connection:
        connection.execute(Client.__table__.update().where(Client.id == dataset["a"]["client_id"]).values(status="ACTIVE"))
    assert (await client.get("/api/auth/me", headers=bearer(tokens))).status_code == 401
    assert (await client.post("/api/auth/refresh", headers={"x-csrf-token": tokens["csrf"]})).status_code == 401
    assert (await login(client, dataset))["access"]


async def test_platform_account_version_and_active_state_are_revalidated(client, dataset, runtime):
    tokens = await login(client, dataset, "platform")
    with runtime[0].begin() as connection:
        connection.execute(PlatformAccount.__table__.update().values(auth_version=2))
    assert (await client.get("/api/platform/auth/me", headers=bearer(tokens))).status_code == 401
    assert (await client.post("/api/platform/auth/refresh", headers={"x-platform-csrf-token": tokens["csrf"]})).status_code == 401
    fresh = await login(client, dataset, "platform")
    with runtime[0].begin() as connection:
        connection.execute(PlatformAccount.__table__.update().values(is_active=False))
    assert (await client.get("/api/platform/auth/me", headers=bearer(fresh))).status_code == 401


async def test_cookies_csrf_rotation_and_logout_are_independent(client, dataset):
    business = await login(client, dataset)
    platform = await login(client, dataset, "platform")
    assert set(client.cookies.keys()) == {"refresh_token", "csrf_token", "platform_refresh_token", "platform_csrf_token"}
    headers = platform["response"].headers.get_list("set-cookie")
    assert any("HttpOnly" in value and "Path=/api/platform/auth" in value for value in headers)
    assert any("platform_csrf_token=" in value and "Path=/;" in value and "HttpOnly" not in value for value in headers)
    assert (await client.post("/api/auth/refresh")).status_code == 403
    assert (await client.post("/api/platform/auth/refresh", headers={"x-platform-csrf-token": business["csrf"]})).status_code == 403
    refreshed = await client.post("/api/platform/auth/refresh", headers={"x-platform-csrf-token": platform["csrf"]})
    assert refreshed.status_code == 200 and client.cookies["refresh_token"] == business["refresh"]
    assert (await client.post("/api/auth/logout", headers=bearer(business))).status_code == 200
    assert (await client.get("/api/auth/me", headers=bearer(business))).status_code == 401
    assert (await client.get("/api/platform/auth/me", headers=bearer(platform))).status_code == 200
    assert "platform_refresh_token" in client.cookies and "refresh_token" not in client.cookies


async def test_platform_logout_preserves_business_credentials(client, dataset):
    business = await login(client, dataset)
    platform = await login(client, dataset, "platform")
    assert (await client.post("/api/platform/auth/logout", headers=bearer(platform))).status_code == 200
    assert (await client.get("/api/platform/auth/me", headers=bearer(platform))).status_code == 401
    assert (await client.get("/api/auth/me", headers=bearer(business))).status_code == 200
    assert "refresh_token" in client.cookies and "platform_refresh_token" not in client.cookies


async def test_refresh_concurrency_is_single_use(client, dataset, runtime):
    tokens = await login(client, dataset)
    async def refresh_once():
        async with AsyncClient(transport=ASGITransport(app=runtime[1]), base_url="http://testserver") as other:
            return await other.post("/api/auth/refresh", headers={"Cookie": f"refresh_token={tokens['refresh']}; csrf_token={tokens['csrf']}",
                                                                "x-csrf-token": tokens["csrf"]})
    results = await asyncio.gather(refresh_once(), refresh_once())
    assert sorted(response.status_code for response in results) == [200, 401]


async def test_logout_mixed_subjects_never_changes_foreign_device(client, dataset, runtime):
    first = await login(client, dataset)
    other = await login(client, dataset, "b")
    result = await client.post("/api/auth/logout", headers={**bearer(first), "Cookie": f"refresh_token={other['refresh']}"},
                               json={"fcm_token": "synthetic-fcm-b"})
    assert result.status_code == 200 and not result.json()["device_deactivated"]
    with runtime[0].connect() as connection:
        assert connection.scalar(sa.select(UserDevice.is_active).where(UserDevice.id == dataset["b"]["ids"]["user_devices"])) is True
    assert (await client.get("/api/auth/me", headers=bearer(other))).status_code == 200
    client.cookies.clear()
    assert (await client.post("/api/auth/refresh", json={"refresh_token": other["refresh"]})).status_code == 401


async def test_unavailable_revocation_state_fails_closed(client, dataset, monkeypatch):
    tokens = await login(client, dataset)
    unavailable = aioredis.from_url("redis://127.0.0.1:6399/15", socket_connect_timeout=0.1)
    async def unavailable_redis():
        return unavailable
    monkeypatch.setattr(auth, "get_redis", unavailable_redis)
    try:
        response = await client.get("/api/auth/me", headers=bearer(tokens))
        assert response.status_code == 503 and response.json()["code"] == "AUTH_STATE_UNAVAILABLE"
        response = await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": PASSWORD})
        assert response.status_code == 503 and not response.headers.get_list("set-cookie")
    finally:
        await unavailable.aclose()


async def test_recovery_is_non_enumerating_and_reset_consumption_is_atomic(client, dataset, runtime, monkeypatch):
    sent = []
    async def fake_email(**kwargs):
        sent.append(kwargs)
        return True
    monkeypatch.setattr(auth, "send_password_reset_email", fake_email)
    valid = await client.post("/api/auth/password-reset/request", json={"email": dataset["a"]["emails"]["DEVELOPER"]})
    missing = await client.post("/api/auth/password-reset/request", json={"email": "missing@example.com"})
    with runtime[0].begin() as connection:
        connection.execute(Client.__table__.update().where(Client.id == dataset["b"]["client_id"]).values(status="SUSPENDED"))
    suspended = await client.post("/api/auth/password-reset/request", json={"email": dataset["b"]["emails"]["DEVELOPER"]})
    assert valid.status_code == missing.status_code == suspended.status_code == 200
    assert valid.json() == missing.json() == suspended.json() and len(sent) == 1
    raw = sent[0]["reset_url"].rsplit("/", 1)[-1]
    async def consume():
        return await client.post("/api/auth/password-reset/confirm", json={"token": raw, "new_password": "NewContext123!"})
    responses = await asyncio.gather(consume(), consume())
    assert sorted(response.status_code for response in responses) == [200, 410]
    assert (await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": "NewContext123!"})).status_code == 200
    assert (await client.post("/api/auth/login", json={"email": dataset["a"]["emails"]["DEVELOPER"], "password": PASSWORD})).status_code == 401
    assert (await client.post("/api/auth/password-reset/confirm", json={"token": dataset["b"]["reset"], "new_password": "NewContext123!"})).status_code == 403
