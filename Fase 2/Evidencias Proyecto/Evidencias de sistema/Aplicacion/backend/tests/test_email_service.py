"""
Unit tests for the invitation email builder. smtplib is mocked — no real
network or SMTP credentials are touched.
"""

from unittest.mock import MagicMock, patch

import pytest

from app.services import email_service


@pytest.mark.asyncio
async def test_no_smtp_configured_is_noop():
    with patch("app.services.email_service.get_settings") as mock_settings:
        mock_settings.return_value = MagicMock(SMTP_HOST="", MAIL_FROM="")
        sent = await email_service.send_invitation_email(
            to_email="dev@example.com", role="DEVELOPER", invite_url="https://x/invite/tok"
        )
    assert sent is False


def test_message_has_date_and_message_id():
    """
    Date and Message-ID are not added by EmailMessage on its own. Missing
    them is a spam signal for strict filters that can accept-then-drop a
    message with no error on our side (the actual production bug).
    """
    settings = MagicMock(
        SMTP_HOST="smtp.example.com",
        SMTP_PORT=587,
        SMTP_USER="user@example.com",
        SMTP_PASSWORD="secret",
        SMTP_USE_SSL=False,
        MAIL_FROM="welcome@example.com",
        MAIL_FROM_NAME="CoreStream",
    )

    sent_messages = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            pass

        def login(self, *args, **kwargs):
            pass

        def send_message(self, message):
            sent_messages.append(message)

    with patch("app.services.email_service.get_settings", return_value=settings), \
            patch("app.services.email_service.smtplib.SMTP", FakeSMTP):
        email_service._send_sync("dev@example.com", "Subject", "<p>html</p>", "text")

    assert len(sent_messages) == 1
    message = sent_messages[0]
    assert message["Date"] is not None
    assert message["Message-ID"] is not None
    assert "example.com" in message["Message-ID"]


def _settings(**overrides):
    values = dict(
        SMTP_HOST="mailpit", SMTP_PORT=1025, SMTP_USER="", SMTP_PASSWORD="", SMTP_USE_SSL=False,
        SMTP_STARTTLS=False, MAIL_FROM="no-responder@corestream.local", MAIL_FROM_NAME="CoreStream",
        PUBLIC_APP_URL="", ALLOWED_ORIGINS=["http://localhost:7358"],
    )
    values.update(overrides)
    return MagicMock(**values)


def test_buzon_de_desarrollo_no_usa_tls_ni_login():
    calls = []

    class FakeSMTP:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def starttls(self):
            calls.append("starttls")

        def login(self, *args, **kwargs):
            calls.append("login")

        def send_message(self, message):
            calls.append("send")

    with patch("app.services.email_service.get_settings", return_value=_settings()), \
            patch("app.services.email_service.smtplib.SMTP", FakeSMTP):
        email_service._send_sync("dev@example.com", "Asunto", "<p>html</p>", "texto")

    assert calls == ["send"]


def test_build_app_url_prefiere_public_app_url_y_cae_al_primer_origen():
    with patch("app.services.email_service.get_settings", return_value=_settings(PUBLIC_APP_URL="https://app.ejemplo.cl/")):
        assert email_service.build_app_url("/#/invite/tok") == "https://app.ejemplo.cl/#/invite/tok"
    with patch("app.services.email_service.get_settings", return_value=_settings()):
        assert email_service.build_app_url("/#/invite/tok") == "http://localhost:7358/#/invite/tok"


@pytest.mark.asyncio
async def test_invitacion_nombra_la_empresa_el_rol_y_escapa_html():
    sent = {}

    async def fake_send(**kwargs):
        sent.update(kwargs)
        return True

    with patch("app.services.email_service._send", new=fake_send):
        ok = await email_service.send_invitation_email(
            to_email="nuevo@example.com", role="DEVELOPER", invite_url="https://x/#/invite/a&b",
            company_name="Acme <Chile>",
        )

    assert ok is True
    assert "Acme <Chile>" in sent["subject"]
    assert "Desarrollador" in sent["text_body"]
    assert "Acme &lt;Chile&gt;" in sent["html_body"]
    assert "a&amp;b" in sent["html_body"]
    assert "Aceptá" not in sent["text_body"]


@pytest.mark.asyncio
async def test_invitacion_tiene_boton_secciones_y_alternativa_en_texto():
    sent = {}

    async def fake_send(**kwargs):
        sent.update(kwargs)
        return True

    with patch("app.services.email_service._send", new=fake_send):
        await email_service.send_invitation_email(
            to_email="nuevo@example.com", role="TEAM_LEADER", invite_url="https://app.ejemplo.cl/#/invite/tok",
            company_name="Acme",
        )

    html = sent["html_body"]
    assert 'href="https://app.ejemplo.cl/#/invite/tok"' in html
    assert ">Crear mi cuenta</a>" in html
    for label in ("Empresa", "Correo", "Rol", "Vigencia"):
        assert f">{label}</td>" in html
    assert "Líder de equipo" in html
    assert 'lang="es"' in html and "<title>" in html
    text = sent["text_body"]
    assert "Empresa: Acme" in text and "https://app.ejemplo.cl/#/invite/tok" in text
    assert "—" not in html and "—" not in text


@pytest.mark.asyncio
async def test_reset_tiene_boton_y_no_menciona_empresa():
    sent = {}

    async def fake_send(**kwargs):
        sent.update(kwargs)
        return True

    with patch("app.services.email_service._send", new=fake_send):
        await email_service.send_password_reset_email(to_email="a@example.com", reset_url="https://x/#/reset-password/t")

    assert 'href="https://x/#/reset-password/t"' in sent["html_body"]
    assert ">Elegir contraseña nueva</a>" in sent["html_body"]
    assert "Si no lo pediste tú" in sent["text_body"]
