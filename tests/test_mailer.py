"""A relay with a login (Brevo and similar) gets STARTTLS before the password; Mailpit gets neither."""

import smtplib
from email.message import EmailMessage
from typing import Any, ClassVar

import pytest
from pydantic import SecretStr

from core import mailer
from core.config import get_settings
from core.errors import NotConfigured


class FakeSMTP:
    calls: ClassVar[list[tuple[str, Any]]] = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        FakeSMTP.calls = [("connect", (host, port))]

    def __enter__(self) -> "FakeSMTP":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, context: Any) -> None:
        FakeSMTP.calls.append(("starttls", None))

    def login(self, user: str, password: str) -> None:
        FakeSMTP.calls.append(("login", (user, password)))

    def send_message(self, message: EmailMessage) -> None:
        FakeSMTP.calls.append(("send", message["To"]))


@pytest.fixture
def relay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp-relay.example")
    monkeypatch.setattr(get_settings(), "smtp_port", 2525)


async def test_relay_with_login_uses_starttls_first(relay: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "smtp_username", "sender@example.com")
    monkeypatch.setattr(get_settings(), "smtp_password", SecretStr("smtp-key"))
    await mailer.send_email(["a@example.com"], "Subject", "Body", "<p1@daelys>")
    assert [name for name, _ in FakeSMTP.calls] == ["connect", "starttls", "login", "send"]
    assert FakeSMTP.calls[2][1] == ("sender@example.com", "smtp-key")


async def test_no_login_sends_plainly(relay: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "smtp_username", None)
    await mailer.send_email(["a@example.com"], "Subject", "Body", "<p2@daelys>")
    assert [name for name, _ in FakeSMTP.calls] == ["connect", "send"]


async def test_username_without_password_refused(relay: None, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "smtp_username", "sender@example.com")
    monkeypatch.setattr(get_settings(), "smtp_password", None)
    with pytest.raises(NotConfigured):
        await mailer.send_email(["a@example.com"], "Subject", "Body", "<p3@daelys>")
