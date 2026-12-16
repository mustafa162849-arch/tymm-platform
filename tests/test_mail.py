import json

import pytest

from tymm.mail import (
    BrevoSender,
    ConsoleSender,
    Mail,
    MailConfigError,
    QueuedSender,
    ResendSender,
    SmtpSender,
    sender_from_env,
)

M = Mail("ogr@example.com", "Konu ğüşiöç", "Gövde https://x/app/#/eposta-dogrula?t=abc")


class Net:
    def __init__(self, *statuses):
        self.statuses, self.calls = list(statuses), []

    def __call__(self, url, headers, payload):
        self.calls.append((url, headers, json.loads(payload)))
        s = self.statuses.pop(0)
        if isinstance(s, Exception):
            raise s
        return s


def test_resend_request_shape():
    n = Net(200)
    ResendSender("rk", "TYMM <no-reply@tymm.app>", n).send(M)
    url, h, body = n.calls[0]
    assert url == "https://api.resend.com/emails" and h["Authorization"] == "Bearer rk"
    assert body == {"from": "TYMM <no-reply@tymm.app>", "to": ["ogr@example.com"], "subject": M.subject, "text": M.body}


def test_brevo_request_shape():
    n = Net(201)
    BrevoSender("bk", "TYMM <no-reply@tymm.app>", n).send(M)
    url, h, body = n.calls[0]
    assert url.endswith("/v3/smtp/email") and h["api-key"] == "bk"
    assert body["sender"] == {"email": "no-reply@tymm.app", "name": "TYMM"} and body["to"] == [{"email": "ogr@example.com"}]


def test_retries_on_5xx_429_and_network_then_succeeds():
    sleeps = []
    n = Net(503, OSError("ağ"), 200)
    ResendSender("k", "a@b.co", n, sleep=sleeps.append).send(M)
    assert len(n.calls) == 3 and sleeps == [1, 2]


def test_no_retry_on_client_error_and_gives_up_quietly(caplog):
    n = Net(422)
    ResendSender("k", "a@b.co", n, sleep=lambda s: None).send(M)          # yanlış alan: tekrar denemek anlamsız
    assert len(n.calls) == 1 and "HTTP 422" in caplog.text
    n2 = Net(500, 500, 500)
    ResendSender("k", "a@b.co", n2, sleep=lambda s: None).send(M)        # istisna fırlatmaz: kullanıcı akışı bozulmaz
    assert len(n2.calls) == 3


@pytest.mark.parametrize("key,frm", [("", "a@b.co"), ("k", ""), ("k", "yanlis")])
def test_config_errors(key, frm):
    with pytest.raises(MailConfigError):
        ResendSender(key, frm)


def test_queued_sender_does_not_block_and_survives_errors():
    got = []

    class Inner:
        def send(self, mail):
            if mail.subject == "boom":
                raise RuntimeError("x")
            got.append(mail)

    q = QueuedSender(Inner())
    q.send(Mail("a@b.co", "boom", "x"))
    q.send(M)
    q.drain()
    assert got == [M]


def test_provider_selection_from_env():
    assert isinstance(sender_from_env({}), ConsoleSender)
    assert isinstance(sender_from_env({"TYMM_SMTP_HOST": "h"}), SmtpSender)
    q = sender_from_env({"RESEND_API_KEY": "k", "TYMM_MAIL_FROM": "a@b.co"})
    assert isinstance(q, QueuedSender) and isinstance(q._inner, ResendSender)
    q = sender_from_env({"BREVO_API_KEY": "k", "TYMM_MAIL_FROM": "a@b.co"})
    assert isinstance(q._inner, BrevoSender)
    assert isinstance(sender_from_env({"RESEND_API_KEY": "k", "BREVO_API_KEY": "b", "TYMM_MAIL_FROM": "a@b.co",
                                       "TYMM_MAIL_PROVIDER": "brevo"})._inner, BrevoSender)
    with pytest.raises(MailConfigError):
        sender_from_env({"RESEND_API_KEY": "k"})                          # gönderen yok: açılışta hata, sessiz kayıp yok
    with pytest.raises(MailConfigError):
        sender_from_env({"TYMM_MAIL_PROVIDER": "posta-kutusu"})
