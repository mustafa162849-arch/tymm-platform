"""Günlük plan: 0/1 knapsack ile süre kısıtı altında en değerli görev kümesi."""
from __future__ import annotations

from dataclasses import dataclass

VALUE = {"tekrar": 100, "hata_defteri": 80, "feynman": 50, "yeni_konu": 60, "deneme": 70}
BUFFER = 0.10          # kapasitenin %10'u esneklik payı
BACKLOG_LIMIT = 0.30   # bekleyen iş kapasitenin %30'unu aşarsa yeni konu ertelenir


@dataclass(frozen=True)
class Task:
    kind: str
    node_id: str | None
    minutes: int
    reason: str

    @property
    def value(self) -> int:
        return VALUE[self.kind]


@dataclass(frozen=True)
class DayPlan:
    tasks: list[Task]
    deferred: list[Task]
    capacity_minutes: int
    note: str


def _knapsack(tasks: list[Task], capacity: int) -> list[Task]:
    n = len(tasks)
    best = [[0] * (capacity + 1) for _ in range(n + 1)]
    for i, t in enumerate(tasks, 1):
        for w in range(capacity + 1):
            best[i][w] = best[i - 1][w]
            if t.minutes <= w:
                best[i][w] = max(best[i][w], best[i - 1][w - t.minutes] + t.value)
    chosen: list[Task] = []
    w = capacity
    for i in range(n, 0, -1):
        if best[i][w] != best[i - 1][w]:
            chosen.append(tasks[i - 1])
            w -= tasks[i - 1].minutes
    chosen.reverse()
    return chosen


def daily_plan(
    available_minutes: int,
    due_reviews: list[Task],
    open_errors: list[Task],
    new_topics: list[Task],
    feynman: Task | None = None,
    *,
    max_errors: int = 5,
) -> DayPlan:
    if available_minutes < 0:
        raise ValueError("süre negatif olamaz")
    capacity = int(available_minutes * (1 - BUFFER))
    errors = open_errors[:max_errors]
    mandatory = [*due_reviews, *errors]
    backlog = sum(t.minutes for t in mandatory)
    note = "plan normal"
    candidates = list(mandatory)
    deferred: list[Task] = []
    if capacity and backlog > BACKLOG_LIMIT * capacity:
        deferred.extend(new_topics)
        note = "tekrar ve hata defteri yoğun: yeni konu ertelendi"
    else:
        candidates.extend(new_topics)
    if feynman is not None:
        candidates.append(feynman)
    chosen = _knapsack(candidates, capacity) if capacity > 0 else []
    chosen_ids = {id(t) for t in chosen}
    deferred.extend(t for t in candidates if id(t) not in chosen_ids)
    return DayPlan(chosen, deferred, capacity, note)


def restart_task(days_missed: int, easiest: Task) -> Task:
    """Suçlamasız yeniden başlatma: aksama süresine göre görevi küçültür."""
    if days_missed <= 2:
        return Task(easiest.kind, easiest.node_id, min(easiest.minutes, 10), "Bugün sadece 10 dakika, küçük bir adım")
    if days_missed <= 5:
        return Task(easiest.kind, easiest.node_id, min(easiest.minutes, 5), "5 dakikalık mikro adım; geçmiş başarılarının üzerine kur")
    return Task("tekrar", easiest.node_id, 5, "Sadeleştirilmiş plan: önce bildiklerini tazele")
