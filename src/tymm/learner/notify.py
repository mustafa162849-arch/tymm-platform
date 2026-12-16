"""Bildirim motoru: öncelik, günlük limit, sessiz saat, seyreltme. Her bildirim 'neden' taşır."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, time

PRIORITY = {"yuksek": 0, "orta": 1, "dusuk": 2}


@dataclass(frozen=True)
class Signals:
    now: datetime
    age: int
    quiet_start: time = time(22, 0)
    quiet_end: time = time(7, 0)
    due_reviews: int = 0
    open_errors: int = 0
    streak_broken: bool = False
    days_missed: int = 0
    behind_target: bool = False
    exam_week: bool = False
    sent_today: int = 0
    ignored_in_a_row: dict[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Notification:
    trigger: str
    priority: str
    message: str
    reason: str


def _in_quiet(t: time, start: time, end: time) -> bool:
    return t >= start or t < end if start > end else start <= t < end


def evaluate(s: Signals) -> list[Notification]:
    # 18 yaş altı için sessiz pencere en az 22:00-07:00
    qs, qe = s.quiet_start, s.quiet_end
    if s.age < 18:
        qs, qe = min(qs, time(22, 0)), max(qe, time(7, 0))
    if _in_quiet(s.now.time(), qs, qe):
        return []
    limit = 3 if s.exam_week else 2
    room = limit - s.sent_today
    if room <= 0:
        return []
    cands: list[Notification] = []
    if s.due_reviews > 0:
        cands.append(Notification("tekrar_vadesi", "yuksek", "3 dakikada tazele: tekrar zamanı geldi",
                                  f"{s.due_reviews} konu unutma eşiğinin altında (R < 0,85)"))
    if s.behind_target:
        cands.append(Notification("hedefe_sapma", "yuksek", "Planını birlikte güncelleyelim mi?",
                                  "hedef net yoluna göre geride"))
    if s.open_errors >= 5:
        cands.append(Notification("hata_defteri", "orta", "Hata defterinden tek bir maddeyle başla",
                                  f"{s.open_errors} açık hata maddesi"))
    if s.streak_broken and s.days_missed:
        cands.append(Notification("yeniden_baslat", "dusuk", "Yeniden başlamak için küçük bir adım seni bekliyor",
                                  f"{s.days_missed} gündür ara var; suçlama yok, mikro görev önerilir"))
    # Üst üste 3 kez yok sayılan tür seyreltilir
    cands = [c for c in cands if s.ignored_in_a_row.get(c.trigger, 0) < 3]
    cands.sort(key=lambda c: PRIORITY[c.priority])
    return cands[:room]
