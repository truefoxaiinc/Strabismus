import asyncio
import logging
import smtplib
from email.message import EmailMessage
from urllib.parse import urlencode

from app.core.config import settings

logger = logging.getLogger(__name__)


async def send_password_reset(email: str, token: str) -> None:
    if not settings.smtp_host:
        logger.warning("SMTP is not configured; password reset email for %s was not sent", email)
        return

    query = urlencode({"token": token})
    message = EmailMessage()
    message["Subject"] = "Reset your Eye Alignment Check password"
    message["From"] = settings.smtp_from_email
    message["To"] = email
    message.set_content(
        "A password reset was requested for your account.\n\n"
        f"Open this link to continue: {settings.frontend_reset_url}?{query}\n\n"
        f"This link expires in {settings.password_reset_minutes} minutes. "
        "If you did not request it, you can ignore this message."
    )

    def send() -> None:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
            if settings.smtp_use_tls:
                smtp.starttls()
            if settings.smtp_username and settings.smtp_password:
                smtp.login(settings.smtp_username, settings.smtp_password)
            smtp.send_message(message)

    await asyncio.to_thread(send)
