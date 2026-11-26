"""Outreach email, sent only to a local sandbox (Mailpit).

The guard is code, not settings: an email is refused before any connection
unless the SMTP host is this machine and the sender and recipient are on the
reserved `.example` domain. So no configuration can send to a real person.

Every email ends with an opt-out line and carries a List-Unsubscribe header,
added here so no draft or edit can leave them out (slice 33; the ICO advises
honouring B2B opt-outs).

Traces and logs carry the recipient's domain and the outcome only, never the
address, subject or body. SMTP errors are reported by type, since their text
can echo the address.
"""

import asyncio
import logging
import smtplib
from email.message import EmailMessage
from email.utils import make_msgid

from app.config import get_settings
from app.tracing import set_tool_result, tool_span

logger = logging.getLogger(__name__)

LOCAL_HOSTS = ("localhost", "127.0.0.1", "::1")
SANDBOX_SUFFIX = ".example"
MESSAGE_ID_DOMAIN = "hiringradar.example"
OPT_OUT = (
    "If you would rather not hear from me, reply 'unsubscribe' and I will not "
    "email you again."
)


def domain_of(address: str) -> str:
    return address.rpartition("@")[2].lower()


def refusal(host: str, sender: str, to: str) -> str | None:
    # Why this email may not be sent, or None when it may.
    if host.lower() not in LOCAL_HOSTS:
        return "Email only goes to the local sandbox on this machine"
    for address in (sender, to):
        if "@" not in address or not domain_of(address).endswith(SANDBOX_SUFFIX):
            return "Email only goes to fictional .example addresses"
    return None


def build_message(
    sender: str, to: str, subject: str, body: str, headers: dict[str, str]
) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Reply-To"] = sender
    msg["Subject"] = subject
    msg["Message-ID"] = make_msgid(domain=MESSAGE_ID_DOMAIN)
    msg["List-Unsubscribe"] = f"<mailto:{sender}?subject=unsubscribe>"
    for name, value in headers.items():
        msg[name] = value
    msg.set_content(f"{body.rstrip()}\n\n--\n{OPT_OUT}\n")
    return msg


def deliver(host: str, port: int, timeout: float, msg: EmailMessage) -> None:
    with smtplib.SMTP(host, port, timeout=timeout) as smtp:
        smtp.send_message(msg)


async def send_email(
    to: str, subject: str, body: str, headers: dict[str, str] | None = None
) -> str:
    # Sends one email and returns its Message-ID. Raises ValueError when the
    # guard refuses it, RuntimeError when the mail server cannot take it.
    settings = get_settings()
    host, port, sender = settings.smtp_host, settings.smtp_port, settings.outreach_from
    reason = refusal(host, sender, to)
    if reason:
        logger.warning("Email refused by the sandbox guard")
        raise ValueError(reason)
    msg = build_message(sender, to, subject, body, headers or {})
    to_domain = domain_of(to)
    with tool_span("mail.send", f"to an address at {to_domain}") as span:
        span.set_attribute("mail.host", host)
        span.set_attribute("mail.port", port)
        span.set_attribute("mail.to_domain", to_domain)
        try:
            await asyncio.to_thread(
                deliver, host, port, settings.smtp_timeout_seconds, msg
            )
        except (OSError, smtplib.SMTPException) as exc:
            kind = type(exc).__name__
            set_tool_result(span, 0, {"error": kind, "to_domain": to_domain})
            logger.warning("Email send failed: %s", kind)
            raise RuntimeError(
                f"The mail server did not take the email ({kind})"
            ) from None
        set_tool_result(span, 1, {"to_domain": to_domain, "host": host})
    logger.info("Email sent to an address at %s", to_domain)
    return str(msg["Message-ID"])
