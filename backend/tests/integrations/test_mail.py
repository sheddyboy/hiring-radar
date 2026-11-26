import json
import logging
import smtplib

import pytest

from app.config import get_settings
from app.integrations import mail

TO = "isolde@brightvault.example"
SUBJECT = "A COO who has launched ISAs before"
BODY = "Hello Isolde,\n\nI am working with a COO."


class FakeSMTP:
    """Stands in for smtplib.SMTP: records each connection and message."""

    sent: list = []
    connected: list = []
    fail_with: Exception | None = None

    def __init__(self, host: str, port: int, timeout: float) -> None:
        if FakeSMTP.fail_with:
            raise FakeSMTP.fail_with
        FakeSMTP.connected.append((host, port, timeout))

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def send_message(self, msg) -> None:
        FakeSMTP.sent.append(msg)


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeSMTP.sent, FakeSMTP.connected, FakeSMTP.fail_with = [], [], None
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)


@pytest.mark.parametrize(
    ("host", "sender", "to", "ok"),
    [
        ("localhost", "out@hiringradar.example", TO, True),
        ("LOCALHOST", "out@hiringradar.example", TO, True),
        ("127.0.0.1", "out@hiringradar.example", TO, True),
        ("::1", "out@hiringradar.example", TO, True),
        ("smtp.gmail.com", "out@hiringradar.example", TO, False),
        ("10.0.0.5", "out@hiringradar.example", TO, False),
        ("localhost", "out@hiringradar.example", "isolde@gmail.com", False),
        ("localhost", "out@hiringradar.example", "isolde@acme.example.com", False),
        ("localhost", "out@realfirm.co.uk", TO, False),
        ("localhost", "out@hiringradar.example", "not-an-address", False),
    ],
)
def test_the_guard(host: str, sender: str, to: str, ok: bool) -> None:
    assert (mail.refusal(host, sender, to) is None) is ok


async def test_sends_to_the_sandbox(spans, caplog) -> None:
    with caplog.at_level(logging.DEBUG):
        message_id = await mail.send_email(
            TO, SUBJECT, BODY, {"X-Hiring-Radar-Opportunity": "o1"}
        )
    settings = get_settings()
    assert FakeSMTP.connected == [("localhost", 1025, settings.smtp_timeout_seconds)]
    [msg] = FakeSMTP.sent
    assert msg["To"] == TO and msg["From"] == settings.outreach_from
    assert msg["Reply-To"] == settings.outreach_from
    assert msg["Subject"] == SUBJECT and msg["X-Hiring-Radar-Opportunity"] == "o1"
    assert msg.get_content().startswith(BODY)
    assert msg.get_content().strip().endswith(mail.OPT_OUT)
    assert (
        msg["List-Unsubscribe"]
        == f"<mailto:{settings.outreach_from}?subject=unsubscribe>"
    )
    assert message_id == msg["Message-ID"] and message_id.endswith(
        "@hiringradar.example>"
    )
    [span] = spans.get_finished_spans()
    assert (
        span.name == "mail.send"
        and span.attributes["mail.to_domain"] == "brightvault.example"
    )
    traced = json.dumps(dict(span.attributes))
    for secret in ("isolde@", "Isolde", SUBJECT, "COO"):
        assert secret not in traced
        assert secret not in caplog.text


async def test_a_real_host_is_refused_before_connecting(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(get_settings(), "smtp_host", "smtp.office365.com")
    with pytest.raises(ValueError, match="local sandbox"):
        await mail.send_email(TO, SUBJECT, BODY)
    assert FakeSMTP.connected == [] and FakeSMTP.sent == []


async def test_a_real_recipient_is_refused_before_connecting() -> None:
    with pytest.raises(ValueError, match=".example"):
        await mail.send_email("someone@realcompany.com", SUBJECT, BODY)
    assert FakeSMTP.connected == []


@pytest.mark.parametrize(
    "error",
    [
        ConnectionRefusedError(61, "refused"),
        smtplib.SMTPRecipientsRefused({TO: (550, b"no")}),
    ],
)
async def test_a_failed_send_reports_only_the_error_type(
    error: Exception, caplog
) -> None:
    FakeSMTP.fail_with = error
    with caplog.at_level(logging.DEBUG), pytest.raises(RuntimeError) as raised:
        await mail.send_email(TO, SUBJECT, BODY)
    assert type(error).__name__ in str(raised.value)
    assert "isolde@" not in str(raised.value) and "isolde@" not in caplog.text
