"""E-posta gönderimi arkasındaki arayüz.

- ConsoleSender: geliştirme; iletiyi loga yazar (bağlantı terminalde görünür). Üretimde SMTP yapılandırılmadıysa da
  bu kullanılır ve açıkça uyarı verilir: kullanıcılar e-posta almaz.
- SmtpSender: TYMM_SMTP_HOST/PORT/USER/PASSWORD/FROM ile (STARTTLS). Gönderim hatası istek akışını bozmaz.
- ResendSender / BrevoSender: HTTPS API sağlayıcıları (RESEND_API_KEY / BREVO_API_KEY + TYMM_MAIL_FROM). İstek akışını
  bekletmemek için QueuedSender arkasında arka plan iş parçacığında, 429/5xx/ağ hatasında yeniden denemeyle gönderilir.
- OutboxSender: testler için bellekte biriktirir.
"""
from __future__ import annotations

import json
import logging
import os
import queue
import smtplib
import ssl
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import parseaddr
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


class MailConfigError(ValueError):
    pass


Transport = Callable[[str, dict[str, str], bytes], int]


def _urllib_post(url: str, headers: dict[str, str], payload: bytes) -> int:
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return int(r.status)
    except urllib.error.HTTPError as e:
        return int(e.code)


class ApiSender:
    """Ortak: JSON POST + yeniden deneme. Alt sınıflar yalnız adres/başlık/gövde üretir."""

    url = ""
    RETRIES = 3

    def __init__(self, api_key: str, sender: str, transport: Transport | None = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        if not api_key or "@" not in parseaddr(sender)[1]:
            raise MailConfigError("API anahtarı ve geçerli bir gönderen adresi (TYMM_MAIL_FROM) gerekli")
        self._key, self._from = api_key, sender
        self._post, self._sleep = transport or _urllib_post, sleep

    def _headers(self) -> dict[str, str]:
        raise NotImplementedError

    def _body(self, mail: Mail) -> dict[str, object]:
        raise NotImplementedError

    def send(self, mail: Mail) -> None:
        payload = json.dumps(self._body(mail)).encode()
        headers = {"Content-Type": "application/json", **self._headers()}
        for attempt in range(self.RETRIES):
            try:
                status = self._post(self.url, headers, payload)
            except OSError:
                status = 599
            if 200 <= status < 300:
                return
            retryable = status in (408, 429) or status >= 500
            if not retryable or attempt == self.RETRIES - 1:
                log.error("e-posta gönderilemedi (%s): HTTP %s -> %s", type(self).__name__, status, mail.to)
                return
            self._sleep(2 ** attempt)


class ResendSender(ApiSender):
    url = "https://api.resend.com/emails"

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._key}"}

    def _body(self, mail: Mail) -> dict[str, object]:
        return {"from": self._from, "to": [mail.to], "subject": mail.subject, "text": mail.body}


class BrevoSender(ApiSender):
    url = "https://api.brevo.com/v3/smtp/email"

    def _headers(self) -> dict[str, str]:
        return {"api-key": self._key}

    def _body(self, mail: Mail) -> dict[str, object]:
        name, addr = parseaddr(self._from)
        return {"sender": {"email": addr, **({"name": name} if name else {})}, "to": [{"email": mail.to}],
                "subject": mail.subject, "textContent": mail.body}


class QueuedSender:
    """İstek iş parçacığını bloke etmez: iletiyi kuyruğa atar, tek arka plan işçisi gönderir."""

    def __init__(self, inner: MailSender, maxsize: int = 1000) -> None:
        self._inner = inner
        self._q: queue.Queue[Mail] = queue.Queue(maxsize)
        threading.Thread(target=self._run, name="tymm-mail", daemon=True).start()

    def send(self, mail: Mail) -> None:
        try:
            self._q.put_nowait(mail)
        except queue.Full:
            log.error("e-posta kuyruğu dolu, ileti atıldı: %s", mail.to)

    def _run(self) -> None:
        while True:
            m = self._q.get()
            try:
                self._inner.send(m)
            except Exception:
                log.exception("e-posta işçisi hatası: %s", m.to)
            finally:
                self._q.task_done()

    def drain(self) -> None:
        self._q.join()


def sender_from_env(env: dict[str, str] | None = None) -> MailSender:
    e = dict(os.environ if env is None else env)
    provider = e.get("TYMM_MAIL_PROVIDER", "").lower() or (
        "resend" if e.get("RESEND_API_KEY") else "brevo" if e.get("BREVO_API_KEY")
        else "smtp" if e.get("TYMM_SMTP_HOST") else "console")
    sender = e.get("TYMM_MAIL_FROM") or e.get("TYMM_SMTP_FROM", "")
    if provider == "resend":
        return QueuedSender(ResendSender(e.get("RESEND_API_KEY", ""), sender))
    if provider == "brevo":
        return QueuedSender(BrevoSender(e.get("BREVO_API_KEY", ""), sender))
    if provider == "smtp":
        return SmtpSender(e.get("TYMM_SMTP_HOST", ""), int(e.get("TYMM_SMTP_PORT", "587")), e.get("TYMM_SMTP_USER", ""),
                          e.get("TYMM_SMTP_PASSWORD", ""), sender or "no-reply@localhost")
    if provider != "console":
        raise MailConfigError(f"bilinmeyen TYMM_MAIL_PROVIDER: {provider}")
    return ConsoleSender()
