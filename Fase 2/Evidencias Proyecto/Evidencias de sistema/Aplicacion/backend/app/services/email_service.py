"""
Email sending service (plan 3.7.1).

Used by the invitation flow (app/routers/invitations.py) to send the
invitee their invite link, and by self-service password reset
(app/routers/auth.py) to send the recovery link.

Uses smtplib (stdlib) instead of adding a new dependency — sending is
occasional (one invitation every so often), not enough to justify a
dedicated async client. smtplib blocks, so it runs in a threadpool via
asyncio.to_thread to avoid blocking FastAPI's event loop.

If SMTP_HOST isn't configured, sending is a noop and returns False — so
the dev environment keeps working without SMTP.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from html import escape

from app.config import get_settings

logger = logging.getLogger("corestream.email")

ROLE_LABELS = {
    "ADMIN": "Administrador",
    "TEAM_LEADER": "Líder de equipo",
    "DEVELOPER": "Desarrollador",
}


def build_app_url(path: str) -> str:
    """Enlace absoluto a la app web: PUBLIC_APP_URL o, si falta, el primer origen CORS."""
    settings = get_settings()
    origin = settings.PUBLIC_APP_URL.strip() or (settings.ALLOWED_ORIGINS[0] if settings.ALLOWED_ORIGINS else "")
    return f"{origin.rstrip('/')}{path}"


def _send_sync(to_email: str, subject: str, html_body: str, text_body: str) -> None:
    settings = get_settings()

    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = f"{settings.MAIL_FROM_NAME} <{settings.MAIL_FROM}>"
    message["To"] = to_email
    # EmailMessage does not set these on its own. Missing Date/Message-ID is a
    # spam signal for strict filters (Google/Microsoft, common on university
    # domains) — they can accept the message at our SMTP hop and drop it
    # downstream with no error on our side.
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain=settings.MAIL_FROM.split("@")[-1])
    message.set_content(text_body)
    message.add_alternative(html_body, subtype="html")

    if settings.SMTP_USE_SSL:
        with smtplib.SMTP_SSL(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(message)
    else:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as server:
            if settings.SMTP_STARTTLS:
                server.starttls()
            if settings.SMTP_USER:
                server.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            server.send_message(message)


async def _send(*, to_email: str, subject: str, html_body: str, text_body: str, log_label: str) -> bool:
    """
    Never raises on send failure — only logs it — so an SMTP problem never
    breaks the operation that triggered it (the invitation or reset token
    are already saved regardless of the email).

    Returns True if sent, False if SMTP isn't configured or it failed.
    """
    settings = get_settings()
    if not settings.SMTP_HOST or not settings.MAIL_FROM:
        logger.info("SMTP no configurado — no se envía %s a %s", log_label, to_email)
        return False

    try:
        await asyncio.to_thread(_send_sync, to_email, subject, html_body, text_body)
        return True
    except Exception:
        logger.exception("Falló el envío de %s a %s", log_label, to_email)
        return False


_INK = "#17202F"
_MUTED = "#5D6980"
_LINE = "#DFE5F0"
_PAGE = "#F2F5FA"
_ACCENT = "#2A62D6"  # 5,5:1 con texto blanco


def _layout(
    *, preheader: str, title: str, intro: str, rows: list[tuple[str, str]],
    button_label: str, url: str, note: str, footer: str,
) -> str:
    """Correo transaccional: tablas e inline CSS, que es lo que soportan los clientes de correo."""
    detail_rows = "".join(
        f'<tr><td style="padding:10px 0;border-top:1px solid {_LINE};color:{_MUTED};font-size:13px;width:34%;'
        f'vertical-align:top;">{escape(label)}</td>'
        f'<td style="padding:10px 0;border-top:1px solid {_LINE};color:{_INK};font-size:14px;font-weight:600;'
        f'vertical-align:top;word-break:break-word;">{escape(value)}</td></tr>'
        for label, value in rows
    )
    details = (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:24px 0 0 0;'
        f'border-bottom:1px solid {_LINE};">{detail_rows}</table>'
        if rows else ""
    )
    safe_url = escape(url, quote=True)
    return f"""<!doctype html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="color-scheme" content="light">
<title>{escape(title)}</title>
</head>
<body style="margin:0;padding:0;background:{_PAGE};">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:{_PAGE};">{escape(preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="background:{_PAGE};">
<tr><td align="center" style="padding:32px 16px;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:560px;">
    <tr><td style="padding:0 4px 16px 4px;font-family:Segoe UI,Helvetica,Arial,sans-serif;font-size:18px;font-weight:700;color:{_INK};letter-spacing:-0.2px;">CoreStream</td></tr>
    <tr><td style="background:#FFFFFF;border:1px solid {_LINE};border-radius:12px;padding:32px 28px;font-family:Segoe UI,Helvetica,Arial,sans-serif;color:{_INK};">
      <h1 style="margin:0 0 12px 0;font-size:22px;line-height:1.3;font-weight:700;color:{_INK};">{escape(title)}</h1>
      <p style="margin:0;font-size:15px;line-height:1.6;color:{_INK};">{escape(intro)}</p>
      {details}
      <table role="presentation" cellpadding="0" cellspacing="0" style="margin:28px 0 8px 0;"><tr>
        <td align="center" bgcolor="{_ACCENT}" style="border-radius:8px;">
          <a href="{safe_url}" style="display:inline-block;padding:14px 28px;font-family:Segoe UI,Helvetica,Arial,sans-serif;font-size:15px;font-weight:600;color:#FFFFFF;text-decoration:none;border-radius:8px;">{escape(button_label)}</a>
        </td>
      </tr></table>
      <p style="margin:16px 0 0 0;font-size:13px;line-height:1.6;color:{_MUTED};">{escape(note)}</p>
      <p style="margin:20px 0 0 0;padding-top:16px;border-top:1px solid {_LINE};font-size:12px;line-height:1.6;color:{_MUTED};">
        Si el botón no funciona, copia esta dirección en tu navegador:<br>
        <a href="{safe_url}" style="color:{_ACCENT};word-break:break-all;">{escape(url)}</a>
      </p>
    </td></tr>
    <tr><td style="padding:16px 4px 0 4px;font-family:Segoe UI,Helvetica,Arial,sans-serif;font-size:12px;line-height:1.6;color:{_MUTED};">{escape(footer)}</td></tr>
  </table>
</td></tr>
</table>
</body>
</html>"""


async def send_invitation_email(
    *, to_email: str, role: str, invite_url: str, company_name: str | None = None,
) -> bool:
    role_label = ROLE_LABELS.get(role, role)
    company = company_name or "CoreStream"
    subject = f"Invitación a {company_name} en CoreStream" if company_name else "Invitación a CoreStream"
    title = f"Te invitaron a {company}"
    intro = "Crea tu cuenta de CoreStream para empezar a trabajar con tu equipo."
    rows = [("Correo", to_email), ("Rol", role_label)]
    if company_name:
        rows.insert(0, ("Empresa", company_name))
    rows.append(("Vigencia", "7 días, de un solo uso"))
    note = "Elegirás tu contraseña al crear la cuenta. Si no esperabas esta invitación, ignora este correo."
    text_body = (
        f"{title}\n\n{intro}\n\n"
        + "\n".join(f"{label}: {value}" for label, value in rows)
        + f"\n\nCrear mi cuenta:\n{invite_url}\n\n{note}\n"
    )
    html_body = _layout(
        preheader=f"{company} te invitó a CoreStream como {role_label}.", title=title, intro=intro, rows=rows,
        button_label="Crear mi cuenta", url=invite_url, note=note,
        footer="Este mensaje se envió automáticamente. No respondas a este correo.",
    )
    return await _send(
        to_email=to_email, subject=subject, html_body=html_body, text_body=text_body,
        log_label="correo de invitación",
    )


async def send_password_reset_email(*, to_email: str, reset_url: str) -> bool:
    subject = "Restablecer contraseña de CoreStream"
    title = "Restablece tu contraseña"
    intro = "Recibimos una solicitud para elegir una contraseña nueva en tu cuenta de CoreStream."
    rows = [("Cuenta", to_email), ("Vigencia", "1 hora, de un solo uso")]
    note = "Si no lo pediste tú, ignora este correo: tu contraseña actual sigue funcionando."
    text_body = (
        f"{title}\n\n{intro}\n\n"
        + "\n".join(f"{label}: {value}" for label, value in rows)
        + f"\n\nElegir una contraseña nueva:\n{reset_url}\n\n{note}\n"
    )
    html_body = _layout(
        preheader="Elige una contraseña nueva para tu cuenta de CoreStream.", title=title, intro=intro, rows=rows,
        button_label="Elegir contraseña nueva", url=reset_url, note=note,
        footer="Este mensaje se envió automáticamente. No respondas a este correo.",
    )
    return await _send(
        to_email=to_email, subject=subject, html_body=html_body, text_body=text_body,
        log_label="correo de reset de contraseña",
    )
