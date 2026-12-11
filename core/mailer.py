"""Outgoing email for the `notify` action. Locally: the Mailpit sandbox, never a real inbox.

With SMTP_USERNAME set (a relay such as Brevo), the connection is upgraded with STARTTLS before logging in.
"""

import asyncio
import smtplib
import ssl
from email.message import EmailMessage

from core.config import get_settings
from core.errors import NotConfigured

TIMEOUT_SECONDS = 10


def _send(message: EmailMessage, host: str, port: int, login: tuple[str, str] | None) -> None:
    with smtplib.SMTP(host, port, timeout=TIMEOUT_SECONDS) as smtp:
        if login:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(*login)
        smtp.send_message(message)


async def send_email(to: list[str], subject: str, body: str, message_id: str) -> None:
    """`message_id` comes from the proposal, so a resend after a crash is recognisable as the same mail."""
    settings = get_settings()
    if not settings.smtp_host:
        raise NotConfigured("SMTP_HOST is not set (run Mailpit locally: `make up` starts it)")
    login = None
    if settings.smtp_username:
        if not settings.smtp_password:
            raise NotConfigured("SMTP_USERNAME is set but SMTP_PASSWORD is empty")
        login = (settings.smtp_username, settings.smtp_password.get_secret_value())
    message = EmailMessage()
    message["From"] = settings.smtp_from
    message["To"] = ", ".join(to)
    message["Subject"] = subject
    message["Message-ID"] = message_id
    message.set_content(body)
    await asyncio.to_thread(_send, message, settings.smtp_host, settings.smtp_port, login)
