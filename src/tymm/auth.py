"""Kimlik doğrulama yardımcıları (depo ve HTTP'den bağımsız).

- Parola: scrypt (bellek-zor), tuzlu, sabit zamanlı karşılaştırma. Bilinmeyen e-postada da aynı maliyet ödenir
  (zamanlamayla hesap var/yok sızdırılmaz).
- Oturum ve bağlantı kodları: HMAC-SHA256 imzalı, süreli, amaçlı jetonlar. Sunucuda durum tutulmaz; amaç alanı
  bir jetonun başka yerde kullanılmasını engeller (oturum jetonu veli bağlantı kodu yerine geçmez).
- Giriş denemesi sınırı: e-posta başına süreç içi pencere. Çok süreçli kurulumda ters vekil/WAF sınırı da gerekir.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import secrets
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

_N, _R, _P, _DKLEN = 2**14, 8, 1, 32
MIN_PASSWORD, MAX_PASSWORD = 10, 128
SESSION_TTL = 12 * 3600
LINK_TTL = 7 * 24 * 3600
VERIFY_TTL = 2 * 24 * 3600
RESET_TTL = 3600
MAX_FAILS, FAIL_WINDOW = 5, 15 * 60


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _unb64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=_DKLEN)
    return f"scrypt${_N}${_R}${_P}${_b64(salt)}${_b64(h)}"


_DUMMY = hash_password("kimse-bu-parolayi-kullanmaz")


def verify_password(password: str, stored: str | None) -> bool:
    """stored None ise (hesap yok) sahte hash ile aynı işi yapıp False döner."""
    try:
        _, n, r, p, salt, want = (stored or _DUMMY).split("$")
        got = hashlib.scrypt(password.encode(), salt=_unb64(salt), n=int(n), r=int(r), p=int(p), dklen=_DKLEN)
        return hmac.compare_digest(got, _unb64(want)) and stored is not None
    except (ValueError, binascii.Error):
        return False


def password_problem(password: str) -> str | None:
    if len(password) < MIN_PASSWORD:
        return f"Parola en az {MIN_PASSWORD} karakter olmalı."
    if len(password) > MAX_PASSWORD:
        return "Parola çok uzun."
    if password.isdigit() or len(set(password)) < 4:
        return "Parola çok tahmin edilebilir."
    return None


@dataclass(frozen=True)
class Claims:
    sub: str
    role: str
    purpose: str
    exp: int
    ver: int = 0       # hesabın auth_epoch değeri: artınca eski jetonlar geçersiz olur


class TokenError(ValueError):
    pass


class Signer:
    def __init__(self, secret: bytes, clock: Callable[[], float] = time.time) -> None:
        if len(secret) < 16:
            raise ValueError("gizli anahtar en az 16 bayt olmalı")
        self._k, self._clock = secret, clock

    def issue(self, sub: str, role: str, purpose: str, ttl: int, ver: int = 0) -> str:
        body = _b64(json.dumps({"s": sub, "r": role, "p": purpose, "e": int(self._clock()) + ttl, "v": ver},
                               separators=(",", ":")).encode())
        sig = _b64(hmac.new(self._k, body.encode(), hashlib.sha256).digest())
        return f"{body}.{sig}"

    def verify(self, token: str, purpose: str) -> Claims:
        try:
            body, sig = token.split(".")
            want = _b64(hmac.new(self._k, body.encode(), hashlib.sha256).digest())
            if not hmac.compare_digest(sig, want):
                raise TokenError("imza geçersiz")
            d = json.loads(_unb64(body))
            c = Claims(str(d["s"]), str(d["r"]), str(d["p"]), int(d["e"]), int(d.get("v", 0)))
        except (ValueError, KeyError, TypeError, binascii.Error) as exc:
            raise TokenError("jeton geçersiz") from exc
        if c.purpose != purpose:
            raise TokenError("jeton bu iş için değil")
        if c.exp < self._clock():
            raise TokenError("jetonun süresi dolmuş")
        return c


class LoginLimiter:
    """Başarısız denemeleri pencerede sayar; sınırı aşan anahtar pencere bitene kadar kilitli."""

    def __init__(self, clock: Callable[[], float] = time.time, *, max_fails: int = MAX_FAILS,
                 window: float = FAIL_WINDOW) -> None:
        self._clock, self._lock = clock, threading.Lock()
        self._max, self._window = max_fails, window
        self._fails: dict[str, deque[float]] = {}

    def blocked(self, key: str) -> bool:
        with self._lock:
            q = self._fails.get(key)
            if q is None:
                return False
            now = self._clock()
            while q and q[0] < now - self._window:
                q.popleft()
            if not q:
                del self._fails[key]
                return False
            return len(q) >= self._max

    def fail(self, key: str) -> None:
        with self._lock:
            self._fails.setdefault(key, deque()).append(self._clock())
            if len(self._fails) > 10_000:           # bellek sınırı: en eski anahtarları at
                for k in list(self._fails)[:1000]:
                    del self._fails[k]

    def ok(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)
