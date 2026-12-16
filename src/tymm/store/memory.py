"""Bellek içi depo: geliştirme ve birim testleri için. Süreç kapanınca veri kaybolur."""
from __future__ import annotations

import copy
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import TypeVar

from ..graph import CurriculumGraph
from ..learner.notify import Notification
from ..model import Item
from ..pipeline import ContentRecord
from .base import AttemptOutcome, ConsentRequired, ErrorEntry, InvalidChoice, Learner, Mastery, NotFound

T = TypeVar("T")


class InMemoryStore:
    def __init__(self, graph: CurriculumGraph) -> None:
        self._graph = graph
        self._lock = threading.RLock()
        self._contents: dict[str, ContentRecord] = {}
        self._learners: dict[str, Learner] = {}
        self._sent: dict[tuple[str, date], int] = {}

    @property
    def graph(self) -> CurriculumGraph:
        return self._graph

    def ping(self) -> None:
        return None

    def close(self) -> None:
        return None

    def put_content(self, rec: ContentRecord) -> tuple[ContentRecord, bool]:
        with self._lock:
            existing = self._contents.get(rec.item.id)
            if existing is not None:
                return copy.deepcopy(existing), False
            self._contents[rec.item.id] = copy.deepcopy(rec)
            return copy.deepcopy(rec), True

    def get_content(self, item_id: str) -> ContentRecord | None:
        with self._lock:
            rec = self._contents.get(item_id)
            return copy.deepcopy(rec) if rec else None

    def mutate_content(self, item_id: str, fn: Callable[[ContentRecord], T]) -> T:
        with self._lock:
            rec = self._contents.get(item_id)
            if rec is None:
                raise NotFound(item_id)
            work = copy.deepcopy(rec)          # fn hata atarsa asıl kayıt bozulmaz
            out = fn(work)
            self._contents[item_id] = work
            return out

    def published_items(self) -> list[Item]:
        with self._lock:
            return [copy.deepcopy(r.item) for r in self._contents.values() if r.state == "yayinda"]

    def create_learner(self, name: str, grade: int, birth_year: int, approved: bool, at: datetime) -> Learner:
        with self._lock:
            l = Learner(str(uuid.uuid4()), name, grade, birth_year, approved)
            self._learners[l.id] = l
            return copy.deepcopy(l)

    def get_learner(self, lid: str) -> Learner | None:
        with self._lock:
            l = self._learners.get(lid)
            return copy.deepcopy(l) if l else None

    def approve_guardian(self, lid: str, at: datetime) -> None:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            l.guardian_approved = True

    def record_attempt(self, lid: str, item_id: str, chosen_index: int, duration_ms: int, at: datetime,
                       update: Callable[[Mastery, bool], None]) -> AttemptOutcome:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            if not l.active:
                raise ConsentRequired(lid)
            rec = self._contents.get(item_id)
            if rec is None or rec.state != "yayinda":
                raise NotFound(item_id)
            item = rec.item
            if chosen_index >= len(item.options):
                raise InvalidChoice(chosen_index)
            correct = chosen_index == item.answer_index
            m = copy.deepcopy(l.mastery.get(item.node_id, Mastery()))
            update(m, correct)
            l.mastery[item.node_id] = m
            l.last_activity = at
            mis = None if correct else item.options[chosen_index].misconception
            if not correct:
                l.errors.append(ErrorEntry(item.id, item.node_id, mis))
            return AttemptOutcome(item.node_id, correct, copy.deepcopy(m), mis)

    def deliver_notifications(self, lid: str, day: date, at: datetime,
                              compute: Callable[[int], list[Notification]]) -> list[Notification]:
        with self._lock:
            if lid not in self._learners:
                raise NotFound(lid)
            sent = self._sent.get((lid, day), 0)
            out = compute(sent)
            self._sent[(lid, day)] = sent + len(out)
            return out
