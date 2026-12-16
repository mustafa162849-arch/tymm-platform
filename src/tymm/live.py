"""Canlı ders: katılım penceresi ve oda adresi (sağlayıcı değiştirilebilir; varsayılan Jitsi).

Oda adı tahmin edilemez: HMAC(secret, ders kimliği). Adresi yalnız yetkili (sınıf üyesi/sahibi) alır,
pencere dışında verilmez. Kendi Jitsi sunucunuz için TYMM_LIVE_HOST.
"""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta

EARLY = timedelta(minutes=10)      # derse bu kadar önce girilebilir
GRACE = timedelta(minutes=30)      # bitişten sonra bu kadar süre açık


def room_url(host: str, secret: bytes, lesson_id: str) -> str:
    tag = hmac.new(secret, f"live:{lesson_id}".encode(), hashlib.sha256).hexdigest()[:20]
    return f"https://{host}/tymm-{tag}"


def window(starts_at: datetime, duration_min: int) -> tuple[datetime, datetime]:
    return starts_at - EARLY, starts_at + timedelta(minutes=duration_min) + GRACE


def status(now: datetime, starts_at: datetime, duration_min: int, cancelled: bool) -> str:
    if cancelled:
        return "iptal"
    opens, closes = window(starts_at, duration_min)
    if now < opens:
        return "planli"
    if now <= closes:
        return "acik"
    return "bitti"
