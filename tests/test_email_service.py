from app.core.config import settings
from app.services.email import send_password_reset


async def test_password_reset_email_uses_tls_and_authentication(monkeypatch):
    events: list[object] = []

    class FakeSmtp:
        def __init__(self, host, port, timeout):
            events.append(("connect", host, port, timeout))

        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            events.append("close")

        def starttls(self):
            events.append("tls")

        def login(self, username, password):
            events.append(("login", username, password))

        def send_message(self, message):
            events.append(("message", message))

    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_port", 587)
    monkeypatch.setattr(settings, "smtp_username", "api-user")
    monkeypatch.setattr(settings, "smtp_password", "api-password")
    monkeypatch.setattr(settings, "smtp_use_tls", True)
    monkeypatch.setattr("app.services.email.smtplib.SMTP", FakeSmtp)

    await send_password_reset("user@example.com", "secret-reset-token")

    assert events[0] == ("connect", "smtp.example.com", 587, 15)
    assert "tls" in events
    assert ("login", "api-user", "api-password") in events
    message = next(event[1] for event in events if isinstance(event, tuple) and event[0] == "message")
    assert message["To"] == "user@example.com"
    assert "secret-reset-token" in message.get_content()
