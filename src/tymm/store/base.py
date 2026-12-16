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
    from ..diagnostic import DiagnosticSession
    from ..exam import ExamSession
    from ..feynman.session import FeynmanSession
    from ..sos.session import SosSession, Tutor

T = TypeVar("T")


class NotFound(LookupError):
    pass


class InvalidChoice(ValueError):
    pass


class Conflict(RuntimeError):
    """Benzersizlik çakışması (örn. öğrencinin zaten açık bir tanılaması var)."""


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


@dataclass
class SosWorld:
    """SOS işlemi görünümü: tüm öğretmenler ve kapanmamış oturumlar (+ istenen oturum). Kiracı başına seri."""
    tutors: dict[str, Tutor]
    sessions: dict[str, SosSession]


@dataclass(frozen=True)
class Activity:
    """Panel hesapları için ham çalışma olayı. Süre ham gelir; üst sınırlamayı panel katmanı uygular."""
    at: datetime
    kind: str                 # calisma | tani | feynman | sos
    node_id: str | None
    item_id: str | None
    duration_ms: int
    correct: bool | None


@dataclass(frozen=True)
class Credential:
    """Giriş bilgisi. password_hash dışarı (API yanıtına) asla çıkmaz."""
    account_id: str
    role: str                  # ogrenci | veli | ogretmen
    name: str
    password_hash: str
    epoch: int = 0                  # artınca bu hesabın tüm oturum/sıfırlama jetonları geçersiz olur
    verified: bool = False          # e-posta doğrulandı mı
    email: str | None = None


@dataclass
class Classroom:
    id: str
    name: str
    teacher_name: str
    grade: int
    created_at: datetime
    members: list[str] = field(default_factory=list)
    owner_id: str | None = None


@dataclass(frozen=True)
class Assignment:
    id: str
    classroom_id: str
    node_id: str
    item_ids: tuple[str, ...]
    learner_ids: tuple[str, ...]
    due: date
    reason: str
    created_at: datetime


@dataclass(frozen=True)
class LiveLesson:
    id: str
    classroom_id: str
    title: str
    starts_at: datetime
    duration_min: int
    created_at: datetime
    cancelled_at: datetime | None = None


@dataclass(frozen=True)
class Order:
    id: str
    merchant_oid: str
    buyer_id: str
    learner_id: str
    plan_code: str
    amount_kurus: int
    status: str            # bekliyor | odendi | basarisiz
    test_mode: bool
    created_at: datetime
    settled_at: datetime | None = None
    failed_reason: str | None = None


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
    def create_learner(self, name: str, grade: int, birth_year: int, approved: bool, at: datetime, *,
                       email: str | None = None, password_hash: str | None = None) -> Learner:
        """email verilirse küçük harfle tekil olmalı, aksi halde Conflict (hiçbir şey yazılmaz)."""
        ...

    def create_staff(self, role: str, name: str, email: str, password_hash: str, at: datetime) -> Credential:
        """role: veli | ogretmen. E-posta kullanılıyorsa Conflict."""
        ...

    def credentials(self, email: str) -> Credential | None: ...

    def account(self, aid: str) -> Credential | None: ...

    def set_password(self, aid: str, password_hash: str) -> Credential:
        """Parolayı değiştirir ve epoch'u artırır (tüm eski oturumlar düşer). NotFound atar."""
        ...

    def revoke_sessions(self, aid: str) -> None:
        """epoch'u artırır. NotFound atar."""
        ...

    def delete_account(self, aid: str, at: datetime) -> None:
        """KVKK silme: kimlik alanlarını anonimleştirir (e-posta, parola, ad, doğum yılı), hesabı
        'silindi' yapar, oturumları düşürür. Öğrenme/sipariş kayıtları anonim kalır. NotFound atar."""
        ...

    def mark_verified(self, aid: str, at: datetime) -> None:
        """Eşgüçlü. NotFound atar."""
        ...

    def get_learner(self, lid: str) -> Learner | None: ...

    def approve_guardian(self, lid: str, at: datetime, guardian_id: str | None = None) -> str:
        """guardian_id verilirse o veli hesabı bağlanır (ikinci veli de eklenebilir); verilmezse beyan kaydı açılır
        veya mevcut veli döndürülür. Veli kimliğini döndürür. NotFound atar."""
        ...

    def guardian_children(self, gid: str) -> list[str]:
        """Velinin onaylı bağlantısı olan öğrenciler."""
        ...

    # paneller
    def activity(self, lid: str, since: datetime, until: datetime) -> list[Activity]:
        """[since, until) aralığındaki çalışma olayları, zamana göre."""
        ...

    def mastery_at(self, lid: str, at: datetime) -> dict[str, float]:
        """Her düğüm için `at` anına kadarki son ustalık değeri (geçmiş günlüğünden)."""
        ...

    def create_classroom(self, name: str, teacher_name: str, grade: int, at: datetime,
                         owner_id: str | None = None) -> Classroom: ...

    def get_classroom(self, cid: str) -> Classroom | None: ...

    def list_classrooms(self, owner_id: str) -> list[Classroom]:
        """Öğretmenin sınıfları, yeniden eskiye."""
        ...

    def add_members(self, cid: str, lids: list[str], at: datetime) -> Classroom:
        """Eşgüçlü. Sınıf ya da öğrencilerden biri yoksa NotFound; hiçbiri eklenmez."""
        ...

    def create_assignment(self, cid: str, node_id: str, item_ids: list[str], lids: list[str], due: date,
                          reason: str, at: datetime) -> Assignment:
        """Sınıf/düğüm yoksa NotFound; öğrenci sınıfta değilse InvalidChoice."""
        ...

    def list_assignments(self, cid: str) -> list[Assignment]:
        """Sınıfın ödevleri, yeniden eskiye."""
        ...

    def learner_assignments(self, lid: str) -> list[Assignment]:
        """Öğrenciye atanmış ödevler, yeniden eskiye."""
        ...

    def create_live_lesson(self, cid: str, title: str, starts_at: datetime, duration_min: int,
                           at: datetime) -> LiveLesson:
        """Sınıf yoksa NotFound."""
        ...

    def get_live_lesson(self, lesson_id: str) -> LiveLesson | None: ...

    def list_live_lessons(self, cid: str) -> list[LiveLesson]:
        """Sınıfın dersleri, başlangıca göre artan."""
        ...

    def learner_live_lessons(self, lid: str) -> list[LiveLesson]:
        """Öğrencinin üyesi olduğu sınıfların iptal edilmemiş dersleri, başlangıca göre artan."""
        ...

    def cancel_live_lesson(self, lesson_id: str, at: datetime) -> LiveLesson:
        """Eşgüçlü. NotFound atar."""
        ...

    def record_attendance(self, lesson_id: str, lid: str, at: datetime) -> bool:
        """İlk giriş zamanını yazar; ilk kez yazıldıysa True. Ders yoksa NotFound."""
        ...

    def attendance(self, lesson_id: str) -> dict[str, datetime]:
        """Öğrenci kimliği -> ilk giriş zamanı."""
        ...

    def create_order(self, merchant_oid: str, buyer_id: str, learner_id: str, plan_code: str, amount_kurus: int,
                     test_mode: bool, at: datetime) -> Order:
        """Hesaplardan biri yoksa NotFound; merchant_oid yinelenirse Conflict."""
        ...

    def get_order(self, merchant_oid: str) -> Order | None: ...

    def list_orders(self, buyer_id: str) -> list[Order]:
        """Alıcının siparişleri, yeniden eskiye."""
        ...

    def settle_order(self, merchant_oid: str, ok: bool, total_kurus: int, reason: str | None, days: int,
                     at: datetime) -> tuple[Order, bool]:
        """Bildirimi tek sefer uygular (eşgüçlü): (sipariş, ilk_kez_mi). ok ve tutar eşleşirse 'odendi' ve erişim
        süresi uzar; tutar uyuşmazsa 'basarisiz' (erişim verilmez). Bilinmeyen sipariş için NotFound."""
        ...

    def entitlement_until(self, lid: str) -> datetime | None: ...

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

    # Tanılama
    def create_diagnostic(self, lid: str, make: Callable[[str, int], DiagnosticSession]) -> DiagnosticSession:
        """make(oturum_id, sınıf) oturumu kurar. Açık oturum varsa Conflict; NotFound, ConsentRequired atar."""
        ...

    def get_diagnostic(self, lid: str, did: str) -> DiagnosticSession | None: ...

    def open_diagnostic(self, lid: str) -> DiagnosticSession | None: ...

    def mutate_diagnostic(self, lid: str, did: str, fn: Callable[[DiagnosticSession], T]) -> T:
        """Kilitler, fn'yi uygular, durumu yazar. Yeni cevaplar attempt (context='tani') ve yanılgılı olanlar hata
        defteri olarak eklenir; oturum bu çağrıda tamamlandıysa ölçülen ÖÇ'lerin ustalığı yazılır."""
        ...

    # Deneme sınavı / konu testi
    def create_exam(self, lid: str, make: Callable[[str, int], ExamSession]) -> ExamSession:
        """make(sınav_id, sınıf) sınavı kurar. Açık sınav varsa Conflict; NotFound, ConsentRequired atar."""
        ...

    def get_exam(self, lid: str, eid: str) -> ExamSession | None: ...

    def open_exam(self, lid: str) -> ExamSession | None: ...

    def list_exams(self, lid: str, limit: int = 50) -> list[ExamSession]:
        """Öğrencinin sınavları, yeniden eskiye."""
        ...

    def mutate_exam(self, lid: str, eid: str, fn: Callable[[ExamSession], T],
                    update: Callable[[Mastery, bool], None]) -> T:
        """Kilitler, fn'yi uygular, durumu yazar. Sınav bu çağrıda tamamlandıysa cevaplanan her soru attempt
        (context='deneme') olur, ustalığa update ile işlenir; yanlışlar hata defterine yazılır."""
        ...

    # SOS
    def create_sos(self, lid: str, make: Callable[[str], SosSession]) -> SosSession:
        """NotFound, ConsentRequired atar."""
        ...

    def get_sos(self, sid: str) -> SosSession | None: ...

    def create_tutor(self, name: str, subjects: list[str], capacity: int) -> Tutor: ...

    def sos_tx(self, fn: Callable[[SosWorld], T], include: str | None = None) -> T:
        """Kiracı düzeyinde seri işlem: fn dünyayı değiştirir, değişen oturum/öğretmenler yazılır. Kapanan
        oturumdaki yanılgılar hata defterine eklenir."""
        ...
