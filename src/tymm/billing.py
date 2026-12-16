"""Abonelik planları ve PayTR iFrame API istemcisi (jeton, bildirim doğrulama).

Belge: https://dev.paytr.com/iframe-api — token = base64(HMAC-SHA256(anahtar=merchant_key,
  merchant_id+user_ip+merchant_oid+email+payment_amount+user_basket+no_installment+max_installment+currency+test_mode
  + merchant_salt)); bildirim hash = base64(HMAC-SHA256(merchant_key, merchant_oid+merchant_salt+status+total_amount)).
Tutarlar kuruş (TL*100) tamsayıdır; kayan nokta kullanılmaz.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta

GET_TOKEN_URL = "https://www.paytr.com/odeme/api/get-token"
IFRAME_URL = "https://www.paytr.com/odeme/guvenli/"


class PaymentError(RuntimeError):
    pass


class PaymentNotConfigured(PaymentError):
    pass


@dataclass(frozen=True)
class Plan:
    code: str
    name: str
    amount_kurus: int
    days: int


# Varsayılan fiyatlar yer tutucudur; TYMM_PLANS ile (JSON) değiştirilir: [{"code","name","tl","days"}]
DEFAULT_PLANS = (Plan("aylik", "TYMM Plus (aylık)", 14900, 31), Plan("yillik", "TYMM Plus (yıllık)", 129900, 366))


def plans_from_env(raw: str | None = None) -> dict[str, Plan]:
    raw = os.environ.get("TYMM_PLANS", "") if raw is None else raw
    if not raw.strip():
        return {p.code: p for p in DEFAULT_PLANS}
    out: dict[str, Plan] = {}
    for x in json.loads(raw):
        tl = str(x["tl"])
        whole, _, frac = tl.partition(".")
        kurus = int(whole) * 100 + int((frac + "00")[:2])
        p = Plan(str(x["code"]), str(x["name"]), kurus, int(x["days"]))
        if kurus <= 0 or p.days <= 0 or not p.code.isalnum():
            raise ValueError(f"geçersiz plan: {x}")
        out[p.code] = p
    return out


def tl(kurus: int) -> str:
    return f"{kurus // 100}.{kurus % 100:02d}"


def _b64hmac(key: str, msg: str) -> str:
    return base64.b64encode(hmac.new(key.encode(), msg.encode(), hashlib.sha256).digest()).decode()


@dataclass(frozen=True)
class PayTRConfig:
    merchant_id: str
    merchant_key: str
    merchant_salt: str
    test_mode: bool = True

    @staticmethod
    def from_env(env: dict[str, str] | None = None) -> PayTRConfig | None:
        e = dict(os.environ if env is None else env)
        mid, key, salt = e.get("PAYTR_MERCHANT_ID", ""), e.get("PAYTR_MERCHANT_KEY", ""), e.get("PAYTR_MERCHANT_SALT", "")
        if not (mid and key and salt):
            return None
        return PayTRConfig(mid, key, salt, e.get("TYMM_PAYTR_TEST", "1") != "0")     # canlıya geçiş: TYMM_PAYTR_TEST=0


Post = Callable[[str, dict[str, str]], dict[str, object]]


def _urllib_form_post(url: str, data: dict[str, str]) -> dict[str, object]:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            parsed = json.loads(r.read().decode())
    except (OSError, ValueError) as e:
        raise PaymentError(f"PayTR'a ulaşılamadı: {e}") from e
    if not isinstance(parsed, dict):
        raise PaymentError("PayTR yanıtı beklenen biçimde değil")
    return parsed


class PayTR:
    def __init__(self, cfg: PayTRConfig, post: Post = _urllib_form_post) -> None:
        self.cfg, self._post = cfg, post

    def checkout_token(self, *, oid: str, email: str, amount_kurus: int, plan_name: str, ip: str, name: str, phone: str,
                       address: str, ok_url: str, fail_url: str) -> str:
        c = self.cfg
        basket = base64.b64encode(json.dumps([[plan_name, tl(amount_kurus), 1]]).encode()).decode()
        test, noinst, maxinst, cur, amount = ("1" if c.test_mode else "0"), "1", "0", "TL", str(amount_kurus)
        raw = c.merchant_id + ip + oid + email + amount + basket + noinst + maxinst + cur + test
        data = {"merchant_id": c.merchant_id, "user_ip": ip, "merchant_oid": oid, "email": email, "payment_amount": amount,
                "paytr_token": _b64hmac(c.merchant_key, raw + c.merchant_salt), "user_basket": basket, "debug_on": "0",
                "no_installment": noinst, "max_installment": maxinst, "user_name": name, "user_address": address,
                "user_phone": phone, "merchant_ok_url": ok_url, "merchant_fail_url": fail_url, "timeout_limit": "30",
                "currency": cur, "test_mode": test, "lang": "tr"}
        res = self._post(GET_TOKEN_URL, data)
        token = res.get("token") or res.get("iframe_token")
        if res.get("status") != "success" or not isinstance(token, str) or not token:
            raise PaymentError(f"PayTR jeton vermedi: {res.get('reason', 'bilinmeyen neden')}")
        return IFRAME_URL + token

    def valid_callback(self, oid: str, status: str, total_amount: str, given_hash: str) -> bool:
        expected = _b64hmac(self.cfg.merchant_key, oid + self.cfg.merchant_salt + status + total_amount)
        return hmac.compare_digest(expected, given_hash)


def entitlement_end(now: datetime, current: datetime | None, days: int) -> datetime:
    """Süre kalan haktan devam eder (erken yenileme gün kaybettirmez)."""
    base = current if current is not None and current > now else now
    return base + timedelta(days=days)
