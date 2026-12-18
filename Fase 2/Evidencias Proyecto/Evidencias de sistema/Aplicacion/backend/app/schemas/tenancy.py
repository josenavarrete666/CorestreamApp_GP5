"""DTO candidatos: empresa obligatoria, audiencias separadas y sin mass assignment."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, StrictBool, StrictInt, field_validator

from app.schemas.user import (
    LogoutRequest,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    RefreshRequest,
    TokenResponse,
    UserLogin,
    UserResponse,
    UserUpdate,
)


class _Claims(BaseModel):
    sub: UUID
    exp: StrictInt
    type: Literal["access", "refresh"]
    jti: str = Field(strict=True, min_length=1, max_length=64)

    model_config = {"extra": "forbid", "frozen": True}

    @field_validator("sub", "jti", mode="before")
    @classmethod
    def validate_identifier(cls, value):
        if not isinstance(value, str) or not UUID(value).int:
            raise ValueError("Identificador JWT inválido")
        return value


class BusinessClaims(_Claims):
    aud: Literal["corestream-business"]
    role: Literal["ADMIN", "TEAM_LEADER", "DEVELOPER"]
    client_id: UUID
    client_auth_version: StrictInt = Field(ge=1)
    mfa_verified: StrictBool = False

    @field_validator("client_id", mode="before")
    @classmethod
    def validate_client(cls, value):
        return cls.validate_identifier(value)


class PlatformClaims(_Claims):
    aud: Literal["corestream-platform"]
    platform_auth_version: StrictInt = Field(ge=1)


class ClientSummary(BaseModel):
    id: UUID
    code: str
    name: str


class BusinessTokenResponse(TokenResponse):
    client_id: UUID


class SecurityPolicy(BaseModel):
    mfa_required: StrictBool
    google_sso_enabled: StrictBool

    model_config = {"extra": "forbid"}


class SecuritySettings(SecurityPolicy):
    google_available: bool
    google_linked: bool
    mfa_enrolled: bool


class MfaRequired(BaseModel):
    challenge_id: str
    setup_key: str | None = None
    recovery_code: str | None = None


class MfaVerification(BaseModel):
    challenge_id: str = Field(pattern=r"^[A-Za-z0-9_-]{43}$")
    code: str = Field(min_length=6, max_length=64)

    model_config = {"extra": "forbid"}


class MfaEnrollment(BaseModel):
    password: str = Field(min_length=1, max_length=1024, repr=False)

    model_config = {"extra": "forbid"}


class GoogleCredential(BaseModel):
    id_token: str = Field(min_length=1, max_length=8192, repr=False)

    model_config = {"extra": "forbid"}


class GoogleLink(GoogleCredential):
    password: str = Field(min_length=1, max_length=1024, repr=False)


class ClientPlan(BaseModel):
    code: Literal["BASIC", "PROFESSIONAL"]
    features: list[str]
    audit_retention_days: int = Field(ge=1)  # TRV-08: plazo del plan comercial


class BusinessUserResponse(UserResponse):
    client_id: UUID
    client: ClientSummary
    plan: ClientPlan


class PlatformTokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_in: int


class PlatformProfile(BaseModel):
    id: UUID
    email: str
    full_name: str


class PlatformClient(BaseModel):
    """Solo metadatos administrativos: sin directorio, contenido ni métricas de trabajo."""

    id: UUID
    code: str
    name: str
    status: Literal["ACTIVE", "SUSPENDED"]
    plan: Literal["BASIC", "PROFESSIONAL"]
    created_at: datetime
    updated_at: datetime
    onboarding_status: Literal["pending", "ready"]


class PlatformClientList(BaseModel):
    items: list[PlatformClient]
    total: int


class PlatformClientUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=255)

    model_config = {"extra": "forbid"}

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Nombre requerido")
        return value


class PlatformClientCreate(PlatformClientUpdate):
    code: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{2,62}$")
    admin_email: EmailStr
    plan: Literal["BASIC", "PROFESSIONAL"]


class PlatformClientPlanUpdate(BaseModel):
    plan: Literal["BASIC", "PROFESSIONAL"]

    model_config = {"extra": "forbid"}


class PlatformInvitation(BaseModel):
    """Se entrega una sola vez; no se puede volver a consultar en listados."""

    token: str
    invite_path: str
    expires_at: datetime
    email_sent: bool


class PlatformClientWithInvitation(BaseModel):
    client: PlatformClient
    invitation: PlatformInvitation


class ScopedLogin(UserLogin):
    model_config = {"extra": "forbid"}


class ScopedUserUpdate(UserUpdate):
    model_config = {"extra": "forbid"}


class ScopedLogout(LogoutRequest):
    model_config = {"extra": "forbid"}


class ScopedRefresh(RefreshRequest):
    model_config = {"extra": "forbid"}


class ScopedPasswordChange(PasswordChange):
    model_config = {"extra": "forbid"}


class ScopedResetRequest(PasswordResetRequest):
    model_config = {"extra": "forbid"}


class ScopedResetConfirm(PasswordResetConfirm):
    model_config = {"extra": "forbid"}
