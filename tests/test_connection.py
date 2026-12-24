from __future__ import annotations

import ssl
from unittest import mock

import pytest
from flask import Flask

from flask_mail import BadHeaderError
from flask_mail import Mail
from flask_mail import Message


def test_send_message(app: Flask, mail: Mail) -> None:
    with mail.record_messages() as outbox:
        with mail.connect() as conn:
            conn.send_message(
                subject="testing", recipients=["to@example.com"], body="testing"
            )
        assert len(outbox) == 1
        sent_msg = outbox[0]
        assert sent_msg.sender == app.extensions["mail"].default_sender


def test_send_single(app: Flask, mail: Mail) -> None:
    with mail.record_messages() as outbox:
        with mail.connect() as conn:
            msg = Message(
                subject="testing", recipients=["to@example.com"], body="testing"
            )
            conn.send(msg)
        assert len(outbox) == 1
        sent_msg = outbox[0]
        assert sent_msg.subject == "testing"
        assert sent_msg.recipients == ["to@example.com"]
        assert sent_msg.body == "testing"
        assert sent_msg.sender == app.extensions["mail"].default_sender


def test_send_many(app: Flask, mail: Mail) -> None:
    with mail.record_messages() as outbox:
        with mail.connect() as conn:
            for _i in range(100):
                msg = Message(
                    subject="testing", recipients=["to@example.com"], body="testing"
                )
                conn.send(msg)
        assert len(outbox) == 100
        sent_msg = outbox[0]
        assert sent_msg.sender == app.extensions["mail"].default_sender


def test_send_without_sender(app: Flask, mail: Mail) -> None:
    app.extensions["mail"].default_sender = None
    msg = Message(subject="testing", recipients=["to@example.com"], body="testing")
    with mail.connect() as conn:
        with pytest.raises(AssertionError):
            conn.send(msg)


def test_send_without_recipients(mail: Mail) -> None:
    msg = Message(subject="testing", recipients=[], body="testing")
    with mail.connect() as conn:
        with pytest.raises(AssertionError):
            conn.send(msg)


def test_bad_header_subject(mail: Mail) -> None:
    msg = Message(subject="testing\n\r", body="testing", recipients=["to@example.com"])
    with mail.connect() as conn:
        with pytest.raises(BadHeaderError):
            conn.send(msg)


def test_sendmail_with_ascii_recipient(mail: Mail) -> None:
    with mail.connect() as conn:
        with mock.patch.object(conn, "host") as host:
            msg = Message(
                subject="testing",
                sender="from@example.com",
                recipients=["to@example.com"],
                body="testing",
            )
            conn.send(msg)

            host.sendmail.assert_called_once_with(
                "from@example.com",
                ["to@example.com"],
                msg.as_bytes(),
                msg.mail_options,
                msg.rcpt_options,
            )


def test_sendmail_with_non_ascii_recipient(mail: Mail) -> None:
    with mail.connect() as conn:
        with mock.patch.object(conn, "host") as host:
            msg = Message(
                subject="testing",
                sender="from@example.com",
                recipients=["ÄÜÖ → ✓ <to@example.com>"],
                body="testing",
            )
            conn.send(msg)

            host.sendmail.assert_called_once_with(
                "from@example.com",
                ["=?utf-8?b?w4TDnMOWIOKGkiDinJM=?= <to@example.com>"],
                msg.as_bytes(),
                msg.mail_options,
                msg.rcpt_options,
            )


def test_sendmail_with_ascii_body(mail: Mail) -> None:
    with mail.connect() as conn:
        with mock.patch.object(conn, "host") as host:
            msg = Message(
                subject="testing",
                sender="from@example.com",
                recipients=["to@example.com"],
                body="body",
            )
            conn.send(msg)

            host.sendmail.assert_called_once_with(
                "from@example.com",
                ["to@example.com"],
                msg.as_bytes(),
                msg.mail_options,
                msg.rcpt_options,
            )


def test_sendmail_with_non_ascii_body(mail: Mail) -> None:
    with mail.connect() as conn:
        with mock.patch.object(conn, "host") as host:
            msg = Message(
                subject="testing",
                sender="from@example.com",
                recipients=["to@example.com"],
                body="Öö",
            )

            conn.send(msg)

            host.sendmail.assert_called_once_with(
                "from@example.com",
                ["to@example.com"],
                msg.as_bytes(),
                msg.mail_options,
                msg.rcpt_options,
            )


def _secure_app(**config: object) -> Flask:
    app = Flask(__name__)
    app.config.update(
        {
            "MAIL_SERVER": "mail.example.com",
            "MAIL_DEFAULT_SENDER": "support@example.com",
            **config,
        }
    )
    Mail(app)
    return app


def _assert_verifies(context: ssl.SSLContext) -> None:
    assert isinstance(context, ssl.SSLContext)
    assert context.verify_mode is ssl.CERT_REQUIRED
    assert context.check_hostname is True


def test_ssl_verifies_certificate() -> None:
    app = _secure_app(MAIL_USE_SSL=True, MAIL_PORT=465)

    with app.app_context(), mock.patch("smtplib.SMTP_SSL") as smtp_ssl:
        with app.extensions["mail"].connect():
            pass

    smtp_ssl.assert_called_once()
    assert smtp_ssl.call_args.args == ("mail.example.com", 465)
    _assert_verifies(smtp_ssl.call_args.kwargs["context"])


def test_starttls_verifies_certificate() -> None:
    app = _secure_app(MAIL_USE_TLS=True, MAIL_PORT=587)

    with app.app_context(), mock.patch("smtplib.SMTP") as smtp:
        with app.extensions["mail"].connect():
            pass

    starttls = smtp.return_value.starttls
    starttls.assert_called_once()
    _assert_verifies(starttls.call_args.kwargs["context"])


def test_starttls_before_login() -> None:
    app = _secure_app(MAIL_USE_TLS=True, MAIL_USERNAME="user", MAIL_PASSWORD="password")

    with app.app_context(), mock.patch("smtplib.SMTP") as smtp:
        with app.extensions["mail"].connect():
            pass

    names = [call[0] for call in smtp.return_value.method_calls]
    assert names.index("starttls") < names.index("login")


@pytest.mark.parametrize("option", ["MAIL_USE_SSL", "MAIL_USE_TLS"])
def test_custom_ssl_context(option: str) -> None:
    context = ssl.create_default_context()
    app = _secure_app(**{option: True, "MAIL_SSL_CONTEXT": context})

    with app.app_context():
        with mock.patch("smtplib.SMTP_SSL") as smtp_ssl:
            with mock.patch("smtplib.SMTP") as smtp:
                with app.extensions["mail"].connect():
                    pass

    if option == "MAIL_USE_SSL":
        assert smtp_ssl.call_args.kwargs["context"] is context
    else:
        assert smtp.return_value.starttls.call_args.kwargs["context"] is context


def test_no_tls_by_default() -> None:
    app = _secure_app()

    with app.app_context(), mock.patch("smtplib.SMTP") as smtp:
        with app.extensions["mail"].connect():
            pass

    smtp.return_value.starttls.assert_not_called()
