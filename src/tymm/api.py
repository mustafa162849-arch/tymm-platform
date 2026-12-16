"""İlk dilim API'si: editör hattı (üret, imzala, yayınla) ve öğrenci döngüsü (ustalık, tekrar, plan, bildirim).

Not: Depolama bellek içidir (şema db/migrations ile PostgreSQL'de ayrıca doğrulandı; bağlama Faz 2).
Editör uçları `X-Editor-Key` ile korunur. Öğrenci kimlik doğrulaması bu dilimde yoktur (Faz 2).
"""
from __future__ import annotations

import hmac
import os
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from pydantic import BaseModel, Field

from .graph import CurriculumGraph, remediation_plan
from .learner import bkt, notify, planner, srs
from .pipeline import ContentRecord, GenerationFailed, Signature, TransitionError, generate
from .seed import seed_graph, seed_rules

MASTERY_THRESHOLD = 0.8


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
    sent_today: int = 0

    def age(self, now: datetime) -> int:
        return now.year - self.birth_year

    @property
    def active(self) -> bool:
        return self.guardian_approved or False


class LearnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    grade: int = Field(ge=1, le=12)
    birth_year: int = Field(ge=1990, le=2100)


class GenerateIn(BaseModel):
    template: str
    seed: int
    context: str = "none"


class SignIn(BaseModel):
    reviewer_id: str = Field(min_length=1)
    stage: str
    decision: str


class AdvanceIn(BaseModel):
    to: str


class AttemptIn(BaseModel):
    item_id: str
    chosen_index: int = Field(ge=0, le=9)
    duration_ms: int = Field(ge=0, le=3_600_000)


def create_app(
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    editor_key: str | None = None,
) -> FastAPI:
    app = FastAPI(title="TYMM platform", version="0.1.0")
    graph: CurriculumGraph = seed_graph()
    rules = seed_rules()
    contents: dict[str, ContentRecord] = {}
    learners: dict[str, Learner] = {}
    key = editor_key if editor_key is not None else os.environ.get("TYMM_EDITOR_KEY", "")

    def require_editor(x_editor_key: str = Header(default="")) -> None:
        if not key or not hmac.compare_digest(x_editor_key, key):
            raise HTTPException(401, "editör anahtarı geçersiz")

    def get_learner(lid: str) -> Learner:
        l = learners.get(lid)
        if l is None:
            raise HTTPException(404, "öğrenci yok")
        return l

    def active_learner(lid: str) -> Learner:
        l = get_learner(lid)
        if not l.active:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez")
        return l

    # ---------------- editör hattı ----------------
    @app.post("/editor/items", status_code=201, dependencies=[Depends(require_editor)])
    def editor_generate(body: GenerateIn) -> dict[str, str | float]:
        if body.context not in ("none", "functional", "costume"):
            raise HTTPException(422, "geçersiz bağlam kipi")
        try:
            rec = generate(body.template, graph, rules.get(body.template if body.template in rules else ""),
                           seed=body.seed, context=body.context)  # type: ignore[arg-type]
        except GenerationFailed as exc:
            last = exc.attempts[-1] if exc.attempts else None
            raise HTTPException(422, {
                "hata": "kapıları geçen soru üretilemedi",
                "bulgular": [f"{a.axis}: {f}" for a in (last.axes if last else []) for f in a.findings],
            }) from exc
        except KeyError as exc:
            raise HTTPException(422, "bilinmeyen şablon") from exc
        contents[rec.item.id] = rec
        return {"item_id": rec.item.id, "state": rec.state, "decision": rec.report.decision,
                "confidence": rec.report.confidence}

    @app.post("/editor/items/{item_id}/sign", dependencies=[Depends(require_editor)])
    def editor_sign(item_id: str, body: SignIn) -> dict[str, str]:
        rec = contents.get(item_id)
        if rec is None:
            raise HTTPException(404, "soru yok")
        try:
            rec.sign(Signature(body.reviewer_id, body.stage, body.decision))
        except TransitionError as exc:
            raise HTTPException(422, str(exc)) from exc
        return {"state": rec.state}

    @app.post("/editor/items/{item_id}/advance", dependencies=[Depends(require_editor)])
    def editor_advance(item_id: str, body: AdvanceIn) -> dict[str, str]:
        rec = contents.get(item_id)
        if rec is None:
            raise HTTPException(404, "soru yok")
        try:
            rec.advance(body.to, actor="editor")
        except (TransitionError, KeyError) as exc:
            raise HTTPException(409, str(exc)) from exc
        return {"state": rec.state}

    # ---------------- öğrenci döngüsü ----------------
    @app.post("/learners", status_code=201)
    def create_learner(body: LearnerIn) -> dict[str, str | bool]:
        now = clock()
        age = now.year - body.birth_year
        if age < 4:
            raise HTTPException(422, "geçersiz doğum yılı")
        lid = str(uuid.uuid4())
        approved = age >= 18
        learners[lid] = Learner(lid, body.name, body.grade, body.birth_year, approved)
        return {"id": lid, "status": "aktif" if approved else "beklemede", "veli_onayi_gerekli": not approved}

    @app.post("/learners/{lid}/guardian-approval")
    def guardian_approval(lid: str) -> dict[str, str]:
        get_learner(lid).guardian_approved = True
        return {"status": "aktif"}

    @app.get("/learners/{lid}/next-item")
    def next_item(lid: str) -> dict[str, object]:
        l = active_learner(lid)
        ready = [n for n in graph.topological_order(set(graph.nodes))
                 if l.mastery.get(n, Mastery()).p < MASTERY_THRESHOLD]
        published = [r for r in contents.values() if r.state == "yayinda"]
        for node in ready:
            for rec in published:
                if rec.item.node_id == node:
                    return {"item_id": rec.item.id, "stem": rec.item.stem,
                            "options": [o.text for o in rec.item.options]}
        raise HTTPException(404, "yayınlanmış uygun soru yok")

    @app.post("/learners/{lid}/attempts")
    def attempt(lid: str, body: AttemptIn) -> dict[str, object]:
        l = active_learner(lid)
        rec = contents.get(body.item_id)
        if rec is None or rec.state != "yayinda":
            raise HTTPException(404, "yayınlanmış soru yok")
        item = rec.item
        if body.chosen_index >= len(item.options):
            raise HTTPException(422, "şık yok")
        now = clock()
        correct = body.chosen_index == item.answer_index
        m = l.mastery.setdefault(item.node_id, Mastery())
        m.p = bkt.update(m.p, correct)
        m.stability = srs.update_stability(m.stability, correct)
        m.last = now
        l.last_activity = now
        out: dict[str, object] = {"correct": correct, "p_known": round(m.p, 4),
                                  "next_review": srs.next_review(now, m.stability).isoformat()}
        if not correct:
            chosen = item.options[body.chosen_index]
            l.errors.append(ErrorEntry(item.id, item.node_id, chosen.misconception))
            out["misconception"] = chosen.misconception
            out["remediation"] = remediation_plan(
                graph, {n: v.p for n, v in l.mastery.items()}, item.node_id, threshold=MASTERY_THRESHOLD)
        return out

    @app.get("/learners/{lid}/mastery")
    def mastery(lid: str) -> dict[str, float]:
        return {n: round(m.p, 4) for n, m in active_learner(lid).mastery.items()}

    def _tasks(l: Learner, now: datetime) -> tuple[list[planner.Task], list[planner.Task], list[planner.Task]]:
        due = [planner.Task("tekrar", n, 5, f"R<0,85: {n}") for n, m in l.mastery.items()
               if m.last and srs.is_due(now, m.last, m.stability) and m.p >= 0.5]
        errs = [planner.Task("hata_defteri", e.node_id, 4, f"yanılgı: {e.misconception or 'bilinmiyor'}")
                for e in l.errors if not e.closed]
        pm = {n: m.p for n, m in l.mastery.items()}
        new = []
        for n in graph.topological_order(set(graph.nodes)):
            if pm.get(n, 0.0) >= MASTERY_THRESHOLD:
                continue
            pre_ok = all(pm.get(e.src, 0.0) >= MASTERY_THRESHOLD for e in graph.prerequisites(n, 0.3))
            if pre_ok:
                new.append(planner.Task("yeni_konu", n, 20, "önkoşulları tamam, sıradaki konu"))
        return due, errs, new

    @app.get("/learners/{lid}/plan/today")
    def plan_today(lid: str, minutes: int = Query(60, ge=0, le=600)) -> dict[str, object]:
        l = active_learner(lid)
        now = clock()
        due, errs, new = _tasks(l, now)
        plan = planner.daily_plan(minutes, due, errs, new[:2])
        days_missed = (now.date() - l.last_activity.date()).days if l.last_activity else 0
        out: dict[str, object] = {
            "kapasite_dk": plan.capacity_minutes, "not": plan.note,
            "gorevler": [{"tur": t.kind, "dugum": t.node_id, "dk": t.minutes, "neden": t.reason} for t in plan.tasks],
            "ertelenen": len(plan.deferred),
        }
        if days_missed >= 2 and plan.tasks:
            r = planner.restart_task(days_missed, min(plan.tasks, key=lambda t: t.minutes))
            out["yeniden_baslat"] = {"tur": r.kind, "dk": r.minutes, "neden": r.reason}
        return out

    @app.get("/learners/{lid}/notifications")
    def notifications(lid: str, now: datetime | None = None) -> list[dict[str, str]]:
        l = active_learner(lid)
        at = now or clock()
        due, errs, _ = _tasks(l, at)
        missed = (at.date() - l.last_activity.date()).days if l.last_activity else 0
        sig = notify.Signals(now=at, age=l.age(at), due_reviews=len(due), open_errors=len(errs),
                             streak_broken=missed >= 2, days_missed=missed, sent_today=l.sent_today)
        out = notify.evaluate(sig)
        l.sent_today += len(out)
        return [{"tetikleyici": n.trigger, "oncelik": n.priority, "mesaj": n.message, "neden": n.reason} for n in out]

    return app


