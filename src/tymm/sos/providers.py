"""Dış servis arayüzleri: görselden metin (OCR) ve gerçek zamanlı ses/tahta odası. Varsayılanlar sahtedir."""
from __future__ import annotations

import hashlib
from typing import Protocol


class ProviderUnavailable(RuntimeError):
    pass


class OcrProvider(Protocol):
    def read(self, image: bytes, mime: str) -> str: ...


class RealtimeProvider(Protocol):
    def create_room(self, session_id: str, tutor_id: str) -> str:
        """Öğrenci ve öğretmenin katılacağı oda kimliği/jetonu (WebRTC SFU)."""
        ...


class NoOcr:
    """Yapılandırılmış OCR yokken dürüst hata: öğrenci soruyu yazarak gönderir."""

    def read(self, image: bytes, mime: str) -> str:
        raise ProviderUnavailable("görselden okuma şu an kapalı; soruyu yazarak gönder")


class FixedOcr:
    """Testler için: her görsel için verilen metni döndürür."""

    def __init__(self, text: str) -> None:
        self.text = text

    def read(self, image: bytes, mime: str) -> str:
        return self.text


class MockRealtime:
    """Gerçek oda yok: deterministik oda kimliği üretir (SFU entegrasyonu Faz 4)."""

    def create_room(self, session_id: str, tutor_id: str) -> str:
        return "mock-room-" + hashlib.sha256(f"{session_id}:{tutor_id}".encode()).hexdigest()[:16]
