"""E-posta gönderimi arkasındaki arayüz.

- ConsoleSender: geliştirme; iletiyi loga yazar (bağlantı terminalde görünür). Üretimde SMTP yapılandırılmadıysa da
  bu kullanılır ve açıkça uyarı verilir: kullanıcılar e-posta almaz.
- SmtpSender: TYMM_SMTP_HOST/PORT/USER/PASSWORD/FROM ile (STARTTLS). Gönderim hatası istek akışını bozmaz.
- OutboxSender: testler için bellekte biriktirir.
"""
from __future__ import annotations

import logging
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol

log = logging.getLogger("tymm.mail")


@dataclass(frozen=True)
class Mail:
    to: str
    subject: str
    body: str


class MailSender(Protocol):
    def send(self, mail: Mail) -> None: ...


class ConsoleSender:
    def send(self, mail: Mail) -> None:
        log.warning("E-POSTA (konsol sağlayıcı) -> %s | %s\n%s", mail.to, mail.subject, mail.body)


class OutboxSender:
    def __init__(self) -> None:
        self.sent: list[Mail] = []

    def send(self, mail: Mail) -> None:
        self.sent.append(mail)


class SmtpSender:
    def __init__(self, host: str, port: int, user: str, password: str, sender: str) -> None:
        self._h, self._p, self._u, self._pw, self._from = host, port, user, password, sender

    def send(self, mail: Mail) -> None:
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = self._from, mail.to, mail.subject
        msg.set_content(mail.body)
        try:
            with smtplib.SMTP(self._h, self._p, timeout=10) as s:
                if self._p != 25:
                    s.starttls(context=ssl.create_default_context())
                if self._u:
                    s.login(self._u, self._pw)
                s.send_message(msg)
        except (OSError, smtplib.SMTPException):
            log.exception("e-posta gönderilemedi: %s", mail.to)      # kullanıcı akışı bozulmaz


def sender_from_env() -> MailSender:
    host = os.environ.get("TYMM_SMTP_HOST")
    if not host:
        return ConsoleSender()
    return SmtpSender(host, int(os.environ.get("TYMM_SMTP_PORT", "587")), os.environ.get("TYMM_SMTP_USER", ""),
                      os.environ.get("TYMM_SMTP_PASSWORD", ""), os.environ.get("TYMM_SMTP_FROM", "no-reply@localhost"))
