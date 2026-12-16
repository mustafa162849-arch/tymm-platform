"""Bellek içi depo: geliştirme ve birim testleri için. Süreç kapanınca veri kaybolur."""
from __future__ import annotations

import copy
import dataclasses
import threading
import uuid
from collections.abc import Callable
from datetime import date, datetime
from typing import TypeVar

from ..billing import entitlement_end
from ..diagnostic import DiagnosticSession, mastery_writes
from ..exam import ExamSession
from ..feynman.session import FeynmanSession, Turn
from ..graph import CurriculumGraph
from ..learner.notify import Notification
from ..model import Item
from ..pipeline import ContentRecord
from ..sos.session import SosSession, Tutor
from .base import (
    Activity,
    Assignment,
    AttemptOutcome,
    Classroom,
    Conflict,
    ConsentRequired,
    Credential,
    ErrorEntry,
    InvalidChoice,
    Learner,
    LiveLesson,
    Mastery,
    NotFound,
    Order,
    SosWorld,
)

T = TypeVar("T")


class InMemoryStore:
    def __init__(self, graph: CurriculumGraph) -> None:
        self._graph = graph
        self._lock = threading.RLock()
        self._contents: dict[str, ContentRecord] = {}
        self._learners: dict[str, Learner] = {}
        self._sent: dict[tuple[str, date], int] = {}
        self._feynman: dict[str, FeynmanSession] = {}
        self._diag: dict[str, DiagnosticSession] = {}
        self._exams: dict[str, ExamSession] = {}
        self._sos: dict[str, SosSession] = {}
        self._tutors: dict[str, Tutor] = {}
        self._guardians: dict[str, set[str]] = {}                    # öğrenci -> bağlı veliler
        self._creds: dict[str, Credential] = {}                      # hesap kimliği -> giriş bilgisi
        self._by_email: dict[str, str] = {}                          # küçük harf e-posta -> hesap
        self._activity: dict[str, list[Activity]] = {}
        self._mastery_log: dict[str, list[tuple[datetime, str, float]]] = {}
        self._classes: dict[str, Classroom] = {}
        self._assignments: dict[str, Assignment] = {}
        self._lessons: dict[str, LiveLesson] = {}
        self._orders: dict[str, Order] = {}
        self._entitlements: dict[str, datetime] = {}
        self._attendance: dict[str, dict[str, datetime]] = {}

    def _log_mastery(self, lid: str, node: str, p: float, at: datetime) -> None:
        self._mastery_log.setdefault(lid, []).append((at, node, p))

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

    def _register(self, aid: str, role: str, name: str, email: str, pw: str) -> Credential:
        key = email.lower()
        if key in self._by_email:
            raise Conflict("e-posta kullanımda")
        c = Credential(aid, role, name, pw, 0, False, key)
        self._creds[aid] = c
        self._by_email[key] = aid
        return c

    def create_learner(self, name: str, grade: int, birth_year: int, approved: bool, at: datetime, *,
                       email: str | None = None, password_hash: str | None = None) -> Learner:
        with self._lock:
            l = Learner(str(uuid.uuid4()), name, grade, birth_year, approved)
            if email is not None and password_hash is not None:
                self._register(l.id, "ogrenci", name, email, password_hash)
            self._learners[l.id] = l
            return copy.deepcopy(l)

    def create_staff(self, role: str, name: str, email: str, password_hash: str, at: datetime) -> Credential:
        with self._lock:
            return self._register(str(uuid.uuid4()), role, name, email, password_hash)

    def credentials(self, email: str) -> Credential | None:
        with self._lock:
            aid = self._by_email.get(email.lower())
            return self._creds.get(aid) if aid else None

    def account(self, aid: str) -> Credential | None:
        with self._lock:
            return self._creds.get(aid)

    def set_password(self, aid: str, password_hash: str) -> Credential:
        with self._lock:
            c = self._creds.get(aid)
            if c is None:
                raise NotFound(aid)
            c = dataclasses.replace(c, password_hash=password_hash, epoch=c.epoch + 1)
            self._creds[aid] = c
            return c

    def revoke_sessions(self, aid: str) -> None:
        with self._lock:
            c = self._creds.get(aid)
            if c is None:
                raise NotFound(aid)
            self._creds[aid] = dataclasses.replace(c, epoch=c.epoch + 1)

    def delete_account(self, aid: str, at: datetime) -> None:
        with self._lock:
            c = self._creds.pop(aid, None)
            if c is None:
                raise NotFound(aid)
            if c.email:
                self._by_email.pop(c.email.lower(), None)
            self._learners.pop(aid, None)

    def mark_verified(self, aid: str, at: datetime) -> None:
        with self._lock:
            c = self._creds.get(aid)
            if c is None:
                raise NotFound(aid)
            self._creds[aid] = dataclasses.replace(c, verified=True)

    def get_learner(self, lid: str) -> Learner | None:
        with self._lock:
            l = self._learners.get(lid)
            return copy.deepcopy(l) if l else None

    def approve_guardian(self, lid: str, at: datetime, guardian_id: str | None = None) -> str:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            l.guardian_approved = True
            links = self._guardians.setdefault(lid, set())
            if guardian_id is None:
                if not links:
                    links.add(str(uuid.uuid4()))
                return min(links)
            links.add(guardian_id)
            return guardian_id

    def guardian_children(self, gid: str) -> list[str]:
        with self._lock:
            return sorted(lid for lid, g in self._guardians.items() if gid in g)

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
            self._activity.setdefault(lid, []).append(
                Activity(at, "calisma", item.node_id, item.id, duration_ms, correct))
            self._log_mastery(lid, item.node_id, m.p, at)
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

    def create_feynman(self, lid: str, node_id: str, opening: str, at: datetime) -> FeynmanSession:
        with self._lock:
            l = self._learners.get(lid)
            if l is None or node_id not in self._graph.nodes:
                raise NotFound(lid if l is None else node_id)
            if not l.active:
                raise ConsentRequired(lid)
            s = FeynmanSession(str(uuid.uuid4()), lid, node_id, "acik", [Turn("yz", opening, at)], at)
            self._feynman[s.id] = s
            return copy.deepcopy(s)

    def get_feynman(self, lid: str, sid: str) -> FeynmanSession | None:
        with self._lock:
            s = self._feynman.get(sid)
            return copy.deepcopy(s) if s and s.learner_id == lid else None

    def list_feynman(self, lid: str) -> list[FeynmanSession]:
        with self._lock:
            out = [copy.deepcopy(s) for s in self._feynman.values() if s.learner_id == lid]
            return sorted(out, key=lambda s: s.started_at, reverse=True)

    def mutate_feynman(self, lid: str, sid: str, fn: Callable[[FeynmanSession, Mastery], T]) -> T:
        with self._lock:
            l = self._learners.get(lid)
            s = self._feynman.get(sid)
            if l is None or s is None or s.learner_id != lid:
                raise NotFound(sid)
            if not l.active:
                raise ConsentRequired(lid)
            work, m = copy.deepcopy(s), copy.deepcopy(l.mastery.get(s.node_id, Mastery()))
            before = m.p
            out = fn(work, m)
            self._feynman[sid] = work
            if m.p != before:
                l.mastery[s.node_id] = m
                self._log_mastery(lid, s.node_id, m.p, work.turns[-1].at)
            return out

    def create_diagnostic(self, lid: str, make: Callable[[str, int], DiagnosticSession]) -> DiagnosticSession:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            if not l.active:
                raise ConsentRequired(lid)
            if any(d.learner_id == lid and d.status != "tamamlandi" for d in self._diag.values()):
                raise Conflict("açık tanılama var")
            d = make(str(uuid.uuid4()), l.grade)
            self._diag[d.id] = d
            return copy.deepcopy(d)

    def get_diagnostic(self, lid: str, did: str) -> DiagnosticSession | None:
        with self._lock:
            d = self._diag.get(did)
            return copy.deepcopy(d) if d and d.learner_id == lid else None

    def open_diagnostic(self, lid: str) -> DiagnosticSession | None:
        with self._lock:
            d = next((d for d in self._diag.values() if d.learner_id == lid and d.status != "tamamlandi"), None)
            return copy.deepcopy(d) if d else None

    def mutate_diagnostic(self, lid: str, did: str, fn: Callable[[DiagnosticSession], T]) -> T:
        with self._lock:
            l = self._learners.get(lid)
            d = self._diag.get(did)
            if l is None or d is None or d.learner_id != lid:
                raise NotFound(did)
            if not l.active:
                raise ConsentRequired(lid)
            work = copy.deepcopy(d)
            n_answers, was_done = len(work.answers), work.status == "tamamlandi"
            out = fn(work)
            for a in work.answers[n_answers:]:
                l.last_activity = a.at
                self._activity.setdefault(lid, []).append(
                    Activity(a.at, "tani", a.node_id, a.item_id, a.duration_ms, a.correct))
                if a.misconception:
                    l.errors.append(ErrorEntry(a.item_id, a.node_id, a.misconception))
            if not was_done and work.status == "tamamlandi":
                for node, p in mastery_writes(work).items():
                    m = l.mastery.get(node, Mastery())
                    m.p, m.last = p, work.completed_at
                    l.mastery[node] = m
                    assert work.completed_at is not None
                    self._log_mastery(lid, node, p, work.completed_at)
            self._diag[did] = work
            return out

    def create_exam(self, lid: str, make: Callable[[str, int], ExamSession]) -> ExamSession:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            if not l.active:
                raise ConsentRequired(lid)
            if any(e.learner_id == lid and e.status == "devam" for e in self._exams.values()):
                raise Conflict("açık sınav var")
            e = make(str(uuid.uuid4()), l.grade)
            self._exams[e.id] = e
            return copy.deepcopy(e)

    def get_exam(self, lid: str, eid: str) -> ExamSession | None:
        with self._lock:
            e = self._exams.get(eid)
            return copy.deepcopy(e) if e and e.learner_id == lid else None

    def open_exam(self, lid: str) -> ExamSession | None:
        with self._lock:
            e = next((e for e in self._exams.values() if e.learner_id == lid and e.status == "devam"), None)
            return copy.deepcopy(e) if e else None

    def list_exams(self, lid: str, limit: int = 50) -> list[ExamSession]:
        with self._lock:
            mine = sorted((e for e in self._exams.values() if e.learner_id == lid), key=lambda e: e.started_at,
                          reverse=True)
            return [copy.deepcopy(e) for e in mine[:limit]]

    def mutate_exam(self, lid: str, eid: str, fn: Callable[[ExamSession], T],
                    update: Callable[[Mastery, bool], None]) -> T:
        with self._lock:
            l = self._learners.get(lid)
            e = self._exams.get(eid)
            if l is None or e is None or e.learner_id != lid:
                raise NotFound(eid)
            if not l.active:
                raise ConsentRequired(lid)
            work = copy.deepcopy(e)
            was_open = work.status == "devam"
            out = fn(work)
            if was_open and work.status == "tamamlandi":
                at = work.completed_at
                assert at is not None
                for q in work.questions:
                    rec = self._contents.get(q.item_id)
                    if q.chosen is None or rec is None or q.chosen >= len(rec.item.options):
                        continue
                    item = rec.item
                    correct = q.chosen == item.answer_index
                    m = copy.deepcopy(l.mastery.get(item.node_id, Mastery()))
                    update(m, correct)
                    l.mastery[item.node_id] = m
                    self._log_mastery(lid, item.node_id, m.p, at)
                    self._activity.setdefault(lid, []).append(
                        Activity(at, "deneme", item.node_id, item.id, q.ms, correct))
                    if not correct:
                        l.errors.append(ErrorEntry(item.id, item.node_id, item.options[q.chosen].misconception))
                l.last_activity = at
            self._exams[eid] = work
            return out

    def create_sos(self, lid: str, make: Callable[[str], SosSession]) -> SosSession:
        with self._lock:
            l = self._learners.get(lid)
            if l is None:
                raise NotFound(lid)
            if not l.active:
                raise ConsentRequired(lid)
            s = make(str(uuid.uuid4()))
            self._sos[s.id] = s
            return copy.deepcopy(s)

    def get_sos(self, sid: str) -> SosSession | None:
        with self._lock:
            s = self._sos.get(sid)
            return copy.deepcopy(s) if s else None

    def create_tutor(self, name: str, subjects: list[str], capacity: int) -> Tutor:
        with self._lock:
            t = Tutor(str(uuid.uuid4()), name, list(subjects), False, capacity)
            self._tutors[t.id] = t
            return copy.deepcopy(t)

    def sos_tx(self, fn: Callable[[SosWorld], T], include: str | None = None) -> T:
        with self._lock:
            sessions = {k: v for k, v in self._sos.items() if v.status != "kapandi" or k == include}
            world = SosWorld(copy.deepcopy(self._tutors), copy.deepcopy(sessions))
            out = fn(world)
            for sid, s in world.sessions.items():
                old = self._sos.get(sid)
                if old is not None and old.status != "kapandi" and s.status == "kapandi":
                    l = self._learners.get(s.learner_id)
                    if l is not None:
                        for code in s.misconceptions:
                            l.errors.append(ErrorEntry(f"sos:{sid}", s.node_id or "", code))
                self._sos[sid] = s
            self._tutors.update(world.tutors)
            return out

    # ---------------- paneller ----------------
    def activity(self, lid: str, since: datetime, until: datetime) -> list[Activity]:
        with self._lock:
            out = list(self._activity.get(lid, []))
            out += [Activity(f.started_at, "feynman", f.node_id, None, f.active_ms, None)
                    for f in self._feynman.values() if f.learner_id == lid]
            out += [Activity(s.created_at, "sos", s.node_id, None,
                             int((s.closed_at - s.created_at).total_seconds() * 1000) if s.closed_at else 0, None)
                    for s in self._sos.values() if s.learner_id == lid]
            return sorted((a for a in out if since <= a.at < until), key=lambda a: a.at)

    def mastery_at(self, lid: str, at: datetime) -> dict[str, float]:
        with self._lock:
            out: dict[str, float] = {}
            for t, node, p in sorted(self._mastery_log.get(lid, []), key=lambda e: e[0]):
                if t <= at:
                    out[node] = p
            return out

    def create_classroom(self, name: str, teacher_name: str, grade: int, at: datetime,
                         owner_id: str | None = None) -> Classroom:
        with self._lock:
            c = Classroom(str(uuid.uuid4()), name, teacher_name, grade, at, owner_id=owner_id)
            self._classes[c.id] = c
            return copy.deepcopy(c)

    def list_classrooms(self, owner_id: str) -> list[Classroom]:
        with self._lock:
            return sorted((copy.deepcopy(c) for c in self._classes.values() if c.owner_id == owner_id),
                          key=lambda c: c.created_at, reverse=True)

    def get_classroom(self, cid: str) -> Classroom | None:
        with self._lock:
            c = self._classes.get(cid)
            return copy.deepcopy(c) if c else None

    def add_members(self, cid: str, lids: list[str], at: datetime) -> Classroom:
        with self._lock:
            c = self._classes.get(cid)
            if c is None:
                raise NotFound(cid)
            missing = [lid for lid in lids if lid not in self._learners]
            if missing:
                raise NotFound(missing[0])
            for lid in lids:
                if lid not in c.members:
                    c.members.append(lid)
            return copy.deepcopy(c)

    def create_assignment(self, cid: str, node_id: str, item_ids: list[str], lids: list[str], due: date,
                          reason: str, at: datetime) -> Assignment:
        with self._lock:
            c = self._classes.get(cid)
            if c is None or node_id not in self._graph.nodes:
                raise NotFound(cid if c is None else node_id)
            outside = [lid for lid in lids if lid not in c.members]
            if outside:
                raise InvalidChoice(outside[0])
            a = Assignment(str(uuid.uuid4()), cid, node_id, tuple(item_ids), tuple(sorted(set(lids))), due, reason,
                           at)
            self._assignments[a.id] = a
            return a

    def list_assignments(self, cid: str) -> list[Assignment]:
        with self._lock:
            return sorted((a for a in self._assignments.values() if a.classroom_id == cid),
                          key=lambda a: a.created_at, reverse=True)

    def create_live_lesson(self, cid: str, title: str, starts_at: datetime, duration_min: int,
                           at: datetime) -> LiveLesson:
        with self._lock:
            if cid not in self._classes:
                raise NotFound(cid)
            ls = LiveLesson(str(uuid.uuid4()), cid, title, starts_at, duration_min, at)
            self._lessons[ls.id] = ls
            return ls

    def get_live_lesson(self, lesson_id: str) -> LiveLesson | None:
        with self._lock:
            return self._lessons.get(lesson_id)

    def list_live_lessons(self, cid: str) -> list[LiveLesson]:
        with self._lock:
            return sorted((x for x in self._lessons.values() if x.classroom_id == cid), key=lambda x: x.starts_at)

    def learner_live_lessons(self, lid: str) -> list[LiveLesson]:
        with self._lock:
            mine = {c.id for c in self._classes.values() if lid in c.members}
            return sorted((x for x in self._lessons.values() if x.classroom_id in mine and x.cancelled_at is None),
                          key=lambda x: x.starts_at)

    def cancel_live_lesson(self, lesson_id: str, at: datetime) -> LiveLesson:
        with self._lock:
            x = self._lessons.get(lesson_id)
            if x is None:
                raise NotFound(lesson_id)
            if x.cancelled_at is None:
                x = dataclasses.replace(x, cancelled_at=at)
                self._lessons[lesson_id] = x
            return x

    def record_attendance(self, lesson_id: str, lid: str, at: datetime) -> bool:
        with self._lock:
            if lesson_id not in self._lessons:
                raise NotFound(lesson_id)
            seen = self._attendance.setdefault(lesson_id, {})
            if lid in seen:
                return False
            seen[lid] = at
            return True

    def attendance(self, lesson_id: str) -> dict[str, datetime]:
        with self._lock:
            return dict(self._attendance.get(lesson_id, {}))

    def create_order(self, merchant_oid: str, buyer_id: str, learner_id: str, plan_code: str, amount_kurus: int,
                     test_mode: bool, at: datetime) -> Order:
        with self._lock:
            if self.account(buyer_id) is None or learner_id not in self._learners:
                raise NotFound(learner_id)
            if merchant_oid in self._orders:
                raise Conflict(merchant_oid)
            o = Order(str(uuid.uuid4()), merchant_oid, buyer_id, learner_id, plan_code, amount_kurus, "bekliyor",
                      test_mode, at)
            self._orders[merchant_oid] = o
            return o

    def get_order(self, merchant_oid: str) -> Order | None:
        with self._lock:
            return self._orders.get(merchant_oid)

    def list_orders(self, buyer_id: str) -> list[Order]:
        with self._lock:
            return sorted((o for o in self._orders.values() if o.buyer_id == buyer_id),
                          key=lambda o: o.created_at, reverse=True)

    def settle_order(self, merchant_oid: str, ok: bool, total_kurus: int, reason: str | None, days: int,
                     at: datetime) -> tuple[Order, bool]:
        with self._lock:
            o = self._orders.get(merchant_oid)
            if o is None:
                raise NotFound(merchant_oid)
            if o.status != "bekliyor":
                return o, False
            if ok and total_kurus != o.amount_kurus:
                ok, reason = False, f"tutar uyuşmuyor ({total_kurus} != {o.amount_kurus})"
            if ok:
                o = dataclasses.replace(o, status="odendi", settled_at=at)
                self._entitlements[o.learner_id] = entitlement_end(at, self._entitlements.get(o.learner_id), days)
            else:
                o = dataclasses.replace(o, status="basarisiz", settled_at=at, failed_reason=(reason or "")[:200] or None)
            self._orders[merchant_oid] = o
            return o, True

    def entitlement_until(self, lid: str) -> datetime | None:
        with self._lock:
            return self._entitlements.get(lid)

    def learner_assignments(self, lid: str) -> list[Assignment]:
        with self._lock:
            return sorted((a for a in self._assignments.values() if lid in a.learner_ids),
                          key=lambda a: a.created_at, reverse=True)
