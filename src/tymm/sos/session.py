"""SOS oturumu durum makinesi ve nöbetçi eşleştirme.

yz (Sokratik ipuçları) -> kuyrukta (öğretmene bağlan) -> ogretmende -> kapandi
Eşleştirme: çevrimiçi, dersi uyan, kapasitesi dolmamış öğretmenler içinde puanı yüksek, yükü az olan.
Bekleme 2 dakikayı aşacaksa öğrenciye dürüst tahmin verilir (tasarım 3.4).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from .problem import MAX_HINTS, Hint, Problem, StepCheck, check_step, hints, parse

Status = Literal["yz", "kuyrukta", "ogretmende", "kapandi"]
TARGET_WAIT_S = 120
AVG_HANDLE_S = 8 * 60


class SosStateError(RuntimeError):
    pass


@dataclass
class Event:
    kind: str            # soru | ipucu | adim | devir | atama | tahta | kapanis | puan
    text: str
    at: datetime
    by: str = "sistem"   # ogrenci | yz | ogretmen | sistem
    meta: dict[str, Any] = field(default_factory=dict)


@dataclass
class SosSession:
    id: str
    learner_id: str
    question: str
    node_id: str | None
    status: Status
    created_at: datetime
    hints_used: int = 0
    events: list[Event] = field(default_factory=list)
    tutor_id: str | None = None
    escalated_at: datetime | None = None
    assigned_at: datetime | None = None
    closed_at: datetime | None = None
    room: str | None = None
    rewrite: str | None = None
    rating: int | None = None
    misconceptions: list[str] = field(default_factory=list)

    @property
    def problem(self) -> Problem | None:
        return parse(self.question)

    @property
    def wait_seconds(self) -> float | None:
        if self.escalated_at is None or self.assigned_at is None:
            return None
        return (self.assigned_at - self.escalated_at).total_seconds()


@dataclass
class Tutor:
    id: str
    name: str
    subjects: list[str]
    online: bool = False
    capacity: int = 1
    rating_sum: float = 0.0
    rating_count: int = 0

    @property
    def rating(self) -> float:
        return self.rating_sum / self.rating_count if self.rating_count else 4.0   # yeni öğretmen: nötr başlangıç


def open_session(sid: str, lid: str, question: str, at: datetime) -> SosSession:
    p = parse(question)
    s = SosSession(sid, lid, question[:2000], p.node_id if p else None, "yz", at)
    s.events.append(Event("soru", question[:2000], at, "ogrenci"))
    if p is None:
        s.events.append(Event("ipucu", "Bu soruyu henüz otomatik okuyamıyorum. İstersen hemen bir öğretmene "
                                       "bağlanabilirsin.", at, "yz"))
    return s


def next_hint(s: SosSession, at: datetime) -> Hint | None:
    if s.status != "yz":
        raise SosStateError("ipucu yalnız YZ aşamasında")
    p = s.problem
    if p is None or s.hints_used >= MAX_HINTS:
        return None
    available = hints(p)
    if s.hints_used >= len(available):
        return None
    h = available[s.hints_used]
    s.hints_used += 1
    s.events.append(Event("ipucu", h.text, at, "yz", {"seviye": h.level}))
    return h


def submit_step(s: SosSession, step: str, at: datetime) -> StepCheck:
    if s.status not in ("yz", "kuyrukta", "ogretmende"):
        raise SosStateError("oturum kapandı")
    p = s.problem
    if p is None:
        return StepCheck("okunamadi", "Bu soru türünde adım denetimi yok; öğretmenine sor.")
    r = check_step(p, step)
    if r.misconception and r.misconception not in s.misconceptions:
        s.misconceptions.append(r.misconception)
    s.events.append(Event("adim", step[:200], at, "ogrenci", {"sonuc": r.verdict, "yanilgi": r.misconception}))
    return r


def escalate(s: SosSession, at: datetime) -> None:
    if s.status != "yz":
        raise SosStateError("zaten öğretmen sürecinde veya kapalı")
    s.status, s.escalated_at = "kuyrukta", at
    s.events.append(Event("devir", "Öğretmene bağlanma isteği", at, "ogrenci"))


def assign(s: SosSession, tutor: Tutor, room: str, at: datetime) -> None:
    if s.status != "kuyrukta":
        raise SosStateError("kuyrukta değil")
    s.status, s.tutor_id, s.assigned_at, s.room = "ogretmende", tutor.id, at, room
    s.events.append(Event("atama", f"{tutor.name} bağlandı", at, "sistem", {"tutor_id": tutor.id}))


def board_note(s: SosSession, text: str, by: Literal["ogrenci", "ogretmen"], at: datetime) -> None:
    if s.status != "ogretmende":
        raise SosStateError("tahta yalnız öğretmenle oturumda")
    s.events.append(Event("tahta", text[:2000], at, by))


def close(s: SosSession, rewrite: str | None, at: datetime) -> None:
    if s.status == "kapandi":
        raise SosStateError("oturum zaten kapandı")
    s.status, s.closed_at, s.rewrite = "kapandi", at, (rewrite or None)
    s.events.append(Event("kapanis", rewrite or "", at, "ogrenci"))


def rate(s: SosSession, stars: int, tutor: Tutor, at: datetime) -> None:
    if s.status != "kapandi" or s.tutor_id != tutor.id:
        raise SosStateError("yalnız öğretmenle kapanmış oturum puanlanır")
    if s.rating is not None:
        raise SosStateError("zaten puanlandı")
    if not 1 <= stars <= 5:
        raise ValueError("puan 1-5")
    s.rating = stars
    tutor.rating_sum += stars
    tutor.rating_count += 1
    s.events.append(Event("puan", str(stars), at, "ogrenci"))


def load(tutors: list[Tutor], sessions: list[SosSession]) -> dict[str, int]:
    out = {t.id: 0 for t in tutors}
    for s in sessions:
        if s.status == "ogretmende" and s.tutor_id in out:
            out[s.tutor_id] += 1
    return out


def match(tutors: list[Tutor], sessions: list[SosSession], subject: str | None) -> Tutor | None:
    busy = load(tutors, sessions)
    pool = [t for t in tutors if t.online and busy[t.id] < t.capacity
            and (subject is None or not t.subjects or subject in t.subjects or "matematik" in t.subjects)]
    if not pool:
        return None
    return min(pool, key=lambda t: (-t.rating, busy[t.id], t.id))


def dispatch(tutors: list[Tutor], sessions: list[SosSession], at: datetime,
             room_for: Any) -> list[tuple[SosSession, Tutor]]:
    """Kuyruktakileri en eski isteğe öncelik vererek uygun öğretmenlere atar. Değişen oturumları döndürür."""
    queued = sorted((s for s in sessions if s.status == "kuyrukta"), key=lambda s: (s.escalated_at or s.created_at, s.id))
    done = []
    for s in queued:
        t = match(tutors, sessions, s.node_id)
        if t is None:
            continue
        assign(s, t, room_for(s, t), at)
        done.append((s, t))
    return done


def wait_estimate(tutors: list[Tutor], sessions: list[SosSession], s: SosSession) -> dict[str, Any]:
    """Kuyruk sırası ve dürüst bekleme tahmini (saniye). Çevrimiçi öğretmen yoksa tahmin verilmez."""
    queued = sorted((x for x in sessions if x.status == "kuyrukta"), key=lambda x: (x.escalated_at or x.created_at, x.id))
    pos = next((i for i, x in enumerate(queued) if x.id == s.id), None)
    online = sum(t.capacity for t in tutors if t.online)
    if pos is None:
        return {"sira": None, "tahmini_bekleme_sn": None, "mesaj": None}
    if online == 0:
        return {"sira": pos + 1, "tahmini_bekleme_sn": None,
                "mesaj": "Şu an çevrimiçi öğretmen yok. Sıran korunuyor; bu arada ipuçlarıyla devam edebilirsin."}
    est = int((pos + 1) * AVG_HANDLE_S / online)
    msg = None if est <= TARGET_WAIT_S else (f"Yoğunluk var: yaklaşık {max(1, round(est / 60))} dakika. "
                                             "Sıran korunuyor, ayrılırsan da yerini kaybetmezsin.")
    return {"sira": pos + 1, "tahmini_bekleme_sn": est, "mesaj": msg}


# ---------- JSON ----------
def to_json(s: SosSession) -> dict[str, Any]:
    return {"question": s.question, "hints_used": s.hints_used, "room": s.room, "rewrite": s.rewrite,
            "rating": s.rating, "misconceptions": s.misconceptions,
            "events": [{"kind": e.kind, "text": e.text, "at": e.at.isoformat(), "by": e.by, "meta": e.meta}
                       for e in s.events]}


def from_json(sid: str, lid: str, node_id: str | None, status: Status, created_at: datetime, tutor_id: str | None,
              escalated_at: datetime | None, assigned_at: datetime | None, closed_at: datetime | None,
              d: dict[str, Any]) -> SosSession:
    return SosSession(sid, lid, d["question"], node_id, status, created_at, d["hints_used"],
                      [Event(e["kind"], e["text"], datetime.fromisoformat(e["at"]), e["by"], e["meta"])
                       for e in d["events"]],
                      tutor_id, escalated_at, assigned_at, closed_at, d["room"], d["rewrite"], d["rating"],
                      list(d["misconceptions"]))
