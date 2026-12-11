"""Confirmation emails for data operations (GDPR module, see docs/gdpr.md)."""

import logging

from django.core.mail import send_mail

logger = logging.getLogger(__name__)

DATA_EXPORTED = (
    "Battleship: your data was downloaded",
    "Hello {username},\n\n"
    "A copy of your personal data was just downloaded from your Battleship account.\n\n"
    "If it was not you, change your password and turn on two-step verification.\n",
)

ACCOUNT_DELETED = (
    "Battleship: your account was deleted",
    "Hello {username},\n\n"
    "Your Battleship account and your matches have been deleted, as you asked.\n"
    "Request logs are kept for 7 days and database backups until they are rotated.\n",
)


def send_confirmation(template, email, username):
    """Never raises: a mail problem must not break the data operation."""
    subject, body = template
    try:
        send_mail(subject, body.format(username=username), None, [email])
    except Exception:
        logger.exception("Confirmation email could not be sent")
