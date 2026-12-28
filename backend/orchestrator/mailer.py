"""Sends the app's e-mails (forgot password, confirm your address, security notices) through any SMTP server (Gmail with an app password, Brevo, Mailgun ...).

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


def is_production() -> bool:
    return os.getenv("APP_ENV", "").strip().lower() == "production"


def _message(to: str, subject: str, text: str) -> EmailMessage:
    message = EmailMessage()  # refuses a header with a line break, so an address cannot inject one
    message["To"] = to
    message["From"] = os.getenv("SMTP_FROM", "").strip() or os.getenv("SMTP_USER", "").strip() or "no-reply@localhost"
    message["Subject"] = subject
    message.set_content(text)
    return message


def build_message(to: str, link: str, minutes: int) -> EmailMessage:
    return _message(
        to,
        "Reset your InfoMate password",
        "Someone asked to reset the password of your InfoMate account.\n\n"
        f"Open this link to choose a new password (it works once, for {minutes} minutes):\n\n"
        f"{link}\n\n"
        "If this was not you, ignore this e-mail: your password has not changed and nobody can use the link "
        "without the e-mail. Do not forward it.\n",
    )


def build_verification(to: str, link: str, hours: int) -> EmailMessage:
    return _message(
        to,
        "Confirm your InfoMate email address",
        "An InfoMate account was made with this email address.\n\n"
        f"Open this link and press the button to confirm that it is yours (it works once, for {hours} hours):\n\n"
        f"{link}\n\n"
        "If this was not you, ignore this e-mail: without the link the account cannot be used.\n",
    )


# What a security notice says. It never holds a link: a mail that asks people to click is what a forger would send
NOTICES = {
    "new_device": ("New login to your InfoMate account", "Someone logged in to your account on a device we have not seen before."),
    "password_changed": ("Your InfoMate password was changed", "The password of your account was changed, and every other device was logged out."),
    "password_reset": ("Your InfoMate password was reset", "The password of your account was changed with a link sent to this address, and every device was logged out."),
    "data_downloaded": ("Your InfoMate data was downloaded", "Someone who knows your password downloaded a copy of everything in your account."),
}


def build_notice(to: str, kind: str, device: str, when: str) -> EmailMessage:
    subject, what = NOTICES[kind]

    return _message(
        to,
        subject,
        f"{what}\n\nDevice: {device}\nTime: {when}\n\n"
        "If this was you, there is nothing to do.\n\n"
        "If it was not, open InfoMate yourself (this mail has no link on purpose), choose \"Forgot your password?\" "
        "on the login page and set a new password. That logs every device out.\n",
    )


def build_deleted(to: str, when: str) -> EmailMessage:
    return _message(
        to,
        "Your InfoMate account was deleted",
        "Your InfoMate account and everything in it was deleted, as someone who knows your password asked.\n\n"
        f"Time: {when}\n\n"
        "This cannot be undone. If it was not you, someone else knows this password: change it wherever you use it.\n",
    )


def build_reminder(to: str, text: str, late: bool) -> EmailMessage:
    # The text stands in the body only: a subject is shown on locked phones and in lists
    return _message(
        to,
        "Your InfoMate reminder",
        f"You asked InfoMate to remind you:\n\n{text}\n\n"
        + ("This is late: InfoMate was not running at the time you chose.\n\n" if late else "")
        + "To change or stop it, open InfoMate and press the bell.\n",
    )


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


def _deliver(what: str, build, link: str = "") -> bool:
    """Send one mail. Returns whether it was handed to the server. Never raises: a failure is one log line, and
    the caller's answer is the same either way."""

    if not configured():
        if link and not is_production():
            logger.info("%s link (development, no SMTP_HOST set): %s", what, link)
        else:
            logger.warning("%s mail not sent: SMTP_HOST is not set.", what)

        return False

    try:
        with resilience.provider("email").call_sync("send"):
            _send(build())
    except Exception as error:  # a mail failure must not break the request, and must not show the address
        logger.warning("%s mail failed: %s", what, type(error).__name__)
        return False

    logger.info("%s mail sent.", what)
    return True


def send_reset(to: str, link: str, minutes: int) -> bool:
    return _deliver("Password reset", lambda: build_message(to, link, minutes), link)


def send_verification(to: str, link: str, hours: int) -> bool:
    return _deliver("Email confirmation", lambda: build_verification(to, link, hours), link)


def send_notice(to: str, kind: str, device: str, when: str) -> bool:
    return _deliver("Security notice", lambda: build_notice(to, kind, device, when))


def send_reminder(to: str, text: str, late: bool) -> bool:
    return _deliver("Reminder", lambda: build_reminder(to, text, late))


def send_deleted(to: str, when: str) -> bool:
    return _deliver("Account deleted", lambda: build_deleted(to, when))
