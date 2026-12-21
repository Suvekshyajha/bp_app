"""Sends the "forgot password" e-mail through any SMTP server (Gmail with an app password, Brevo, Mailgun ...).

Settings (backend/orchestrator/.env): SMTP_HOST, SMTP_PORT (587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM (the
sender; default SMTP_USER), SMTP_SECURITY (starttls, the default, or ssl, or none for a local test server).

With no SMTP_HOST nothing is sent: in development the link is written to the terminal so the flow can be
tried; with APP_ENV=production only a warning is written. Never logs an address or a password; the link
(a secret) is logged only in that development mode.
"""

import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

from common import resilience

logger = logging.getLogger(__name__)

SMTP_TIMEOUT_SECONDS = 10


def configured() -> bool:
    return bool(os.getenv("SMTP_HOST", "").strip())


def _is_production() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "production"


def build_message(to: str, link: str, minutes: int) -> EmailMessage:
    message = EmailMessage()  # refuses a header with a line break, so an address cannot inject one
    message["To"] = to
    message["From"] = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USER", "").strip() or "no-reply@localhost"
    message["Subject"] = "Reset your InfoMate password"
    message.set_content(
        "Someone asked to reset the password of your InfoMate account.\n\n"
        f"Open this link to choose a new password (it works once, for {minutes} minutes):\n\n"
        f"{link}\n\n"
        "If this was not you, ignore this e-mail: your password has not changed and nobody can use the link "
        "without the e-mail. Do not forward it.\n"
    )
    return message


def _send(message: EmailMessage) -> None:
    host = os.environ["SMTP_HOST"].strip()
    security = os.getenv("SMTP_SECURITY", "starttls").strip().lower()
    port = int(os.getenv("SMTP_PORT", "465" if security == "ssl" else "587"))
    user = os.getenv("SMTP_USER", "").strip()
    password = os.getenv("SMTP_PASSWORD", "")
    context = ssl.create_default_context()

    if security == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=SMTP_TIMEOUT_SECONDS, context=context)
    else:
        server = smtplib.SMTP(host, port, timeout=SMTP_TIMEOUT_SECONDS)

    with server:
        if security == "starttls":
            server.starttls(context=context)  # never send a password over an unencrypted connection

        if user:
            server.login(user, password)

        server.send_message(message)


def send_reset(to: str, link: str, minutes: int) -> bool:
    """Send (or, in development, print) the reset mail. Returns whether a mail was handed to the server.
    Never raises: a failure is one log line, and the caller's answer is the same either way."""

    if not configured():
        if _is_production():
            logger.warning("Password reset mail not sent: SMTP_HOST is not set.")
        else:
            logger.info("Password reset link (development, no SMTP_HOST set): %s", link)

        return False

    try:
        with resilience.provider("email").call_sync("send"):
            _send(build_message(to, link, minutes))
    except Exception as error:  # a mail failure must not break the request, and must not show the address
        logger.warning("Password reset mail failed: %s", type(error).__name__)
        return False

    logger.info("Password reset mail sent.")
    return True
