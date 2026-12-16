"""Depolama sözleşmesi. API yalnız bu arayüzü bilir; bellek içi ve PostgreSQL uygulamaları aynı testleri geçer.

Değiştiren işlemler (imza, geçiş, cevap, bildirim) geri çağırım alır: depo kaydı kilitler, alan mantığını
çalıştırır ve sonucu tek işlemde yazar. Böylece eşzamanlı isteklerde kayıp güncelleme olmaz.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import TYPE_CHECKING, Protocol, TypeVar

from ..graph import CurriculumGraph
from ..learner import bkt
from ..learner.notify import Notification
from ..model import Item
from ..pipeline import ContentRecord

if TYPE_CHECKING:
    from ..feynman.session import FeynmanSession

T = TypeVar("T")


class NotFound(LookupError):
    pass


class InvalidChoice(ValueError):
    pass


class ConsentRequired(PermissionError):
    """18 yaş altı öğrenci için onaylı veli bağlantısı yok."""


@dataclass
class Mastery:
    p: float = bkt.BKTParams().prior
    stability: float = 1.0
    last: datetime | None = None


@dataclass
class ErrorEntry:
    item_id: str
    node_id: str
    misconception: str | None
    closed: bool = False


@dataclass
class Learner:
    id: str
    name: str
    grade: int
    birth_year: int
    guardian_approved: bool
    mastery: dict[str, Mastery] = field(default_factory=dict)
    errors: list[ErrorEntry] = field(default_factory=list)
    last_activity: datetime | None = None

    def age(self, now: datetime) -> int:
        return now.year - self.birth_year

    @property
    def active(self) -> bool:
        return self.guardian_approved


@dataclass(frozen=True)
class AttemptOutcome:
    node_id: str
    correct: bool
    mastery: Mastery
    misconception: str | None


class Store(Protocol):
    @property
    def graph(self) -> CurriculumGraph: ...

    def ping(self) -> None: ...

    def close(self) -> None: ...

    # içerik
    def put_content(self, rec: ContentRecord) -> tuple[ContentRecord, bool]:
        """Kaydı ekler. Aynı içerik anahtarı varsa mevcut kaydı değiştirmeden döndürür (created=False)."""
        ...

    def get_content(self, item_id: str) -> ContentRecord | None: ...

    def mutate_content(self, item_id: str, fn: Callable[[ContentRecord], T]) -> T:
        """Kaydı kilitler, fn'yi uygular, yeni imza/geçiş/durumları yazar. fn hata atarsa hiçbir şey yazılmaz."""
        ...

    def published_items(self) -> list[Item]:
        """Yayındaki sorular, eklenme sırasıyla."""
        ...

    # öğrenci
    def create_learner(self, name: str, grade: int, birth_year: int, approved: bool, at: datetime) -> Learner: ...

    def get_learner(self, lid: str) -> Learner | None: ...

    def approve_guardian(self, lid: str, at: datetime) -> None:
        """NotFound atar."""
        ...

    def record_attempt(self, lid: str, item_id: str, chosen_index: int, duration_ms: int, at: datetime,
                       update: Callable[[Mastery, bool], None]) -> AttemptOutcome:
        """Soru yayında değilse NotFound, şık yoksa InvalidChoice, veli onayı yoksa ConsentRequired atar.
        Öğrenci kilitlenir: aynı öğrencinin eşzamanlı cevapları ustalığı sırayla günceller."""
        ...

    def deliver_notifications(self, lid: str, day: date, at: datetime,
                              compute: Callable[[int], list[Notification]]) -> list[Notification]:
        """O gün gönderilmiş bildirim sayısını kilitli okuyup compute'a verir, sonucu kaydeder."""
        ...

    # Feynman
    def create_feynman(self, lid: str, node_id: str, opening: str, at: datetime) -> FeynmanSession:
        """NotFound (öğrenci/düğüm), ConsentRequired atar."""
        ...

    def get_feynman(self, lid: str, sid: str) -> FeynmanSession | None: ...

    def list_feynman(self, lid: str) -> list[FeynmanSession]:
        """Öğrencinin oturumları, yeniden eskiye."""
        ...

    def mutate_feynman(self, lid: str, sid: str, fn: Callable[[FeynmanSession, Mastery], T]) -> T:
        """Öğrenciyi ve oturumu kilitler; fn oturumu ve o düğümün ustalığını değiştirebilir, ikisi tek işlemde yazılır."""
        ...
