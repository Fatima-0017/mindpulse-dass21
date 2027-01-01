"""Sends email from the Gmail account named in the app's secrets."""
import logging
import smtplib
import ssl
from email.message import EmailMessage

from settings import setting


class MailError(Exception):
    """The email could not be sent."""


def is_set_up() -> bool:
    return bool(setting("GMAIL_ADDRESS") and setting("GMAIL_APP_PASSWORD"))


def send(to: str, subject: str, body: str) -> None:
    sender = setting("GMAIL_ADDRESS")
    message = EmailMessage()
    try:
        message["From"] = f"MindPulse <{sender}>"
        message["To"] = to
        message["Subject"] = subject
        message.set_content(body)
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as server:
            server.starttls(context=ssl.create_default_context())
            # Google shows app passwords in groups of four, separated by spaces.
            server.login(sender, "".join(setting("GMAIL_APP_PASSWORD").split()))
            server.send_message(message)
    except (OSError, smtplib.SMTPException, ValueError) as problem:
        # The type is enough to diagnose this, and leaves the address out of the logs.
        logging.getLogger(__name__).error("Email not sent: %s", type(problem).__name__)
        raise MailError from problem
