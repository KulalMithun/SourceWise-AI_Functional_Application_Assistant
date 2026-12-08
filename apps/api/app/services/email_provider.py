"""Email provider abstraction for password recovery and account notifications."""

from __future__ import annotations

import asyncio
import html
import smtplib
from dataclasses import dataclass
from datetime import UTC, datetime
from email.message import EmailMessage as StdEmailMessage
from typing import Protocol

from app.core.config import Settings
from app.core.logging import get_logger

logger = get_logger(__name__)


@dataclass(frozen=True)
class EmailMessage:
    """Outbound transactional email payload."""

    to_email: str
    subject: str
    text_body: str
    html_body: str


class EmailProvider(Protocol):
    """Protocol implemented by SMTP and console email transports."""

    async def send_email(self, message: EmailMessage) -> None:
        """Send an outbound transactional email message."""
        ...


class ConsoleEmailProvider:
    """Development/test transport that records metadata without logging sensitive tokens."""

    def __init__(self, outbox: list[EmailMessage] | None = None) -> None:
        self.outbox: list[EmailMessage] = outbox if outbox is not None else []

    async def send_email(self, message: EmailMessage) -> None:
        self.outbox.append(message)
        logger.info(
            "email_dispatched",
            provider="console",
            recipient_domain=message.to_email.rsplit("@", 1)[-1] if "@" in message.to_email else "",
            subject=message.subject,
        )


class SmtpEmailProvider:
    """SMTP transport supporting STARTTLS and optional authentication (Mailpit or external SMTP)."""

    def __init__(self, settings: Settings) -> None:
        self._from_addr = settings.email_from
        self._host = settings.smtp_host
        self._port = settings.smtp_port
        self._user = settings.smtp_user
        self._password = settings.smtp_password
        self._use_tls = settings.smtp_use_tls
        self._timeout = settings.smtp_timeout_seconds

    def _send_sync(self, message: EmailMessage) -> None:
        mime = StdEmailMessage()
        mime["From"] = self._from_addr
        mime["To"] = message.to_email
        mime["Subject"] = message.subject
        mime.set_content(message.text_body)
        mime.add_alternative(message.html_body, subtype="html")

        if self._use_tls and self._port == 465:
            with smtplib.SMTP_SSL(self._host, self._port, timeout=self._timeout) as client:
                if self._user:
                    client.login(self._user, self._password)
                client.send_message(mime)
            return

        with smtplib.SMTP(self._host, self._port, timeout=self._timeout) as client:
            if self._use_tls:
                client.starttls()
            if self._user:
                client.login(self._user, self._password)
            client.send_message(mime)

    async def send_email(self, message: EmailMessage) -> None:
        await asyncio.to_thread(self._send_sync, message)
        logger.info(
            "email_dispatched",
            provider="smtp",
            recipient_domain=message.to_email.rsplit("@", 1)[-1] if "@" in message.to_email else "",
            subject=message.subject,
        )


def build_email_provider(settings: Settings) -> EmailProvider | None:
    """Build configured EmailProvider, or None when email delivery is disabled."""
    if settings.email_provider == "disabled":
        return None
    if settings.email_provider == "smtp":
        return SmtpEmailProvider(settings)
    return ConsoleEmailProvider()


def build_password_reset_email(
    *,
    to_email: str,
    full_name: str,
    reset_url: str,
    ttl_minutes: int,
    request_ip: str,
    requested_at: datetime | None = None,
) -> EmailMessage:
    """Build plain-text and HTML email for a one-time password reset link."""
    ts = (requested_at or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    safe_name = html.escape(full_name or "SourceWise user")
    safe_url = html.escape(reset_url, quote=True)
    safe_ip = html.escape(request_ip)

    subject = "Reset your SourceWise password"
    text_body = (
        f"Hello {full_name or 'there'},\n\n"
        "A password reset was requested for your SourceWise account.\n"
        f"Open this link to choose a new password (valid for {ttl_minutes} minutes):\n\n"
        f"{reset_url}\n\n"
        f"Requested at: {ts}\n"
        f"Request source: {request_ip}\n\n"
        "If you did not request a password reset, you can ignore this email.\n"
    )
    html_body = (
        "<!doctype html>"
        '<html lang="en"><body style="margin:0;padding:24px;background:#f5f7fb;'
        'font-family:Inter,system-ui,Arial,sans-serif;color:#0f172a;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:12px;padding:24px;">'
        "<tr><td>"
        '<p style="margin:0 0 8px;font-size:13px;font-weight:600;color:#1e4fd8;">SourceWise</p>'
        '<h1 style="margin:0 0 12px;font-size:20px;line-height:1.25;color:#0f172a;">'
        "Reset your password</h1>"
        f'<p style="margin:0 0 16px;font-size:14px;line-height:1.6;color:#475569;">'
        f"Hello {safe_name}, a password reset was requested for your SourceWise account. "
        f"This link expires in {ttl_minutes} minutes.</p>"
        f'<p style="margin:0 0 20px;"><a href="{safe_url}" '
        'style="display:inline-block;background:#1e4fd8;color:#ffffff;text-decoration:none;'
        'font-size:14px;font-weight:600;padding:11px 18px;border-radius:8px;">'
        "Choose a new password</a></p>"
        '<p style="margin:0 0 8px;font-size:12px;line-height:1.5;color:#526075;">'
        f"Requested at: {html.escape(ts)} | Source IP: {safe_ip}</p>"
        '<p style="margin:0;font-size:12px;line-height:1.5;color:#526075;">'
        "If you did not request a password reset, you can ignore this email.</p>"
        "</td></tr></table></body></html>"
    )
    return EmailMessage(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )


def build_password_changed_email(
    *,
    to_email: str,
    full_name: str,
    changed_at: datetime | None = None,
) -> EmailMessage:
    """Build confirmation email sent after a user's password has been reset."""
    ts = (changed_at or datetime.now(UTC)).strftime("%Y-%m-%d %H:%M UTC")
    safe_name = html.escape(full_name or "SourceWise user")
    subject = "Your SourceWise password was changed"
    text_body = (
        f"Hello {full_name or 'there'},\n\n"
        f"Your SourceWise account password was changed on {ts}.\n"
        "All existing sessions have been signed out.\n\n"
        "If you did not make this change, contact your workspace administrator immediately.\n"
    )
    html_body = (
        "<!doctype html>"
        '<html lang="en"><body style="margin:0;padding:24px;background:#f5f7fb;'
        'font-family:Inter,system-ui,Arial,sans-serif;color:#0f172a;">'
        '<table role="presentation" width="100%" cellspacing="0" cellpadding="0" '
        'style="max-width:560px;margin:0 auto;background:#ffffff;border:1px solid #e2e8f0;'
        'border-radius:12px;padding:24px;">'
        "<tr><td>"
        '<p style="margin:0 0 8px;font-size:13px;font-weight:600;color:#1e4fd8;">SourceWise</p>'
        '<h1 style="margin:0 0 12px;font-size:20px;line-height:1.25;color:#0f172a;">'
        "Password changed</h1>"
        f'<p style="margin:0 0 12px;font-size:14px;line-height:1.6;color:#475569;">'
        f"Hello {safe_name}, your SourceWise password was updated on {html.escape(ts)}. "
        "All existing browser sessions have been signed out.</p>"
        '<p style="margin:0;font-size:12px;line-height:1.5;color:#526075;">'
        "If you did not make this change, contact your workspace administrator immediately.</p>"
        "</td></tr></table></body></html>"
    )
    return EmailMessage(
        to_email=to_email,
        subject=subject,
        text_body=text_body,
        html_body=html_body,
    )
