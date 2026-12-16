"""Uyarlanabilir tanılama testi ve önkoşul geri izleme (tasarım 4.1, 4.2).

- Kapsam: öğrencinin sınıf düzeyindeki ÖÇ'ler, önkoşul merkeziliğine göre (bağımlı düğüm sayısı) sıralı.
- Ölçme: tanılamada öğrenme geçişi yoktur (transit=0); şans olasılığı şık sayısından alınır.
- Durma: ÖÇ için en az 2 madde sonrası p > 0,85 'biliyor', p < 0,25 'bilmiyor'; 4 maddede karar çıkmazsa
  'kararli_degil'. Toplam en çok 25 madde veya 25 dakika; yorgunlukta duraklatılabilir.
- Geri izleme: 'bilmiyor' çıkan ÖÇ'nün ağırlığı >= 0,3 olan önkoşulları kuyruğun önüne alınır
  (en fazla 3 sınıf seviyesi geriye).
- Madde seçimi: IRT kalibrasyonu yokken düğümün sunulmamış ilk yayınlanmış maddesi (Faz 5: Fisher bilgisi).
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal

from .graph import CurriculumGraph
from .learner import bkt
from .model import Item

KNOW, DONT = 0.85, 0.25
MIN_ITEMS, MAX_ITEMS_PER_NODE = 2, 4
MAX_ITEMS, MAX_ACTIVE_MS = 25, 25 * 60 * 1000
PREREQ_MIN_WEIGHT, MAX_GRADE_DROP = 0.3, 3

NodeStatus = Literal["olculuyor", "biliyor", "bilmiyor", "kararli_degil", "olculemedi"]
SessionStatus = Literal["devam", "duraklatildi", "tamamlandi"]
LABEL = {"biliyor": "biliyor", "bilmiyor": "burada yeni bir başlangıç yapacağız",
         "kararli_degil": "temeli sağlamlaştırıyoruz", "olculemedi": "henüz ölçülemedi (uygun soru yok)"}


class DiagnosticClosed(RuntimeError):
    pass


class WrongItem(ValueError):
    """Cevap, bekleyen soruya ait değil."""


@dataclass
class NodeState:
    p: float = bkt.BKTParams().prior
    n: int = 0
    correct: int = 0
    status: NodeStatus = "olculuyor"
    reason: str = ""


@dataclass
class Answer:
    item_id: str
    node_id: str
    chosen_index: int
    correct: bool
    misconception: str | None
    duration_ms: int
    at: datetime


@dataclass
class DiagnosticSession:
    id: str
    learner_id: str
    grade: int
    status: SessionStatus
    queue: list[str]
    started_at: datetime
    nodes: dict[str, NodeState] = field(default_factory=dict)
    answers: list[Answer] = field(default_factory=list)
    pending_item: str | None = None
    active_ms: int = 0
    completed_at: datetime | None = None

    @property
    def misconceptions(self) -> dict[str, int]:
        return dict(Counter(a.misconception for a in self.answers if a.misconception))


def centrality(graph: CurriculumGraph) -> dict[str, int]:
    """Her düğüm için önkoşul zincirinde ona bağlı (dolaylı dahil) düğüm sayısı."""
    out: dict[str, set[str]] = {n: set() for n in graph.nodes}
    for n in graph.nodes:
        stack = [n]
        while stack:
            cur = stack.pop()
            for e in graph.edges:
                if e.kind.value == "onkosul" and e.src == cur and e.dst not in out[n]:
                    out[n].add(e.dst)
                    stack.append(e.dst)
    return {n: len(v) for n, v in out.items()}


def plan_scope(graph: CurriculumGraph, grade: int) -> list[str]:
    nodes = [n for n, v in graph.nodes.items() if v.grade == grade]
    if not nodes:
        nodes = [n for n, v in graph.nodes.items() if v.grade is not None and v.grade <= grade]
    c = centrality(graph)
    return sorted(nodes, key=lambda n: (-c[n], n))


def start(sid: str, learner_id: str, grade: int, graph: CurriculumGraph, at: datetime) -> DiagnosticSession:
    return DiagnosticSession(sid, learner_id, grade, "devam", plan_scope(graph, grade), at)


def _finish(s: DiagnosticSession, at: datetime, why: str) -> None:
    for node in s.queue:
        st = s.nodes.setdefault(node, NodeState())
        if st.status == "olculuyor":
            st.status = "olculemedi" if st.n == 0 else "kararli_degil"
            st.reason = why
    for st in s.nodes.values():
        if st.status == "olculuyor":
            st.status, st.reason = "kararli_degil", why
    s.queue, s.pending_item, s.status, s.completed_at = [], None, "tamamlandi", at


def select_next(s: DiagnosticSession, published: list[Item], at: datetime) -> Item | None:
    """Bekleyen soruyu belirler; soru kalmadıysa oturumu bitirir. Aynı oturumda madde tekrar sunulmaz."""
    if s.status == "tamamlandi":
        return None
    by_id = {i.id: i for i in published}
    if s.pending_item and s.pending_item in by_id:
        return by_id[s.pending_item]
    if len(s.answers) >= MAX_ITEMS or s.active_ms >= MAX_ACTIVE_MS:
        _finish(s, at, "süre/madde sınırı: kalan ÖÇ'ler sonraki oturumda")
        return None
    served = {a.item_id for a in s.answers}
    while s.queue:
        node = s.queue[0]
        st = s.nodes.setdefault(node, NodeState())
        if st.status != "olculuyor":
            s.queue.pop(0)
            continue
        item = next((i for i in published if i.node_id == node and i.id not in served), None)
        if item is None:
            st.status = "kararli_degil" if st.n else "olculemedi"
            st.reason = "bu ÖÇ için yeterli yayınlanmış soru yok"
            s.queue.pop(0)
            continue
        s.pending_item = item.id
        return item
    _finish(s, at, "kapsam tamamlandı")
    return None


def record(s: DiagnosticSession, graph: CurriculumGraph, item: Item, chosen_index: int, duration_ms: int,
           at: datetime) -> None:
    if s.status == "tamamlandi":
        raise DiagnosticClosed(s.id)
    if s.pending_item != item.id:
        raise WrongItem(item.id)
    if not 0 <= chosen_index < len(item.options):
        raise IndexError(chosen_index)
    if s.status == "duraklatildi":
        s.status = "devam"
    correct = chosen_index == item.answer_index
    mis = None if correct else item.options[chosen_index].misconception
    s.answers.append(Answer(item.id, item.node_id, chosen_index, correct, mis, duration_ms, at))
    s.active_ms += duration_ms
    s.pending_item = None
    st = s.nodes.setdefault(item.node_id, NodeState())
    params = bkt.BKTParams(transit=0.0, guess=1 / len(item.options))
    st.p = bkt.update(st.p, correct, params)
    st.n += 1
    st.correct += correct
    if st.n >= MIN_ITEMS and st.p > KNOW:
        st.status, st.reason = "biliyor", f"{st.n} maddede {st.correct} doğru, p={st.p:.2f}"
    elif st.n >= MIN_ITEMS and st.p < DONT:
        st.status, st.reason = "bilmiyor", f"{st.n} maddede {st.correct} doğru, p={st.p:.2f}"
        _backtrack(s, graph, item.node_id)
    elif st.n >= MAX_ITEMS_PER_NODE:
        st.status, st.reason = "kararli_degil", f"{st.n} maddede karar netleşmedi, p={st.p:.2f}"


def _backtrack(s: DiagnosticSession, graph: CurriculumGraph, node: str) -> None:
    target_grade = graph.nodes[node].grade
    pres = sorted(graph.prerequisites(node, PREREQ_MIN_WEIGHT), key=lambda e: -e.weight)
    front = []
    for e in pres:
        g = graph.nodes[e.src].grade
        if e.src in s.nodes or e.src in s.queue:
            continue
        if target_grade is not None and g is not None and target_grade - g > MAX_GRADE_DROP:
            continue
        front.append(e.src)
    s.queue = [q for q in s.queue if q != node]
    s.queue[0:0] = front


def pause(s: DiagnosticSession) -> None:
    if s.status == "tamamlandi":
        raise DiagnosticClosed(s.id)
    s.status = "duraklatildi"


def mastery_writes(s: DiagnosticSession) -> dict[str, float]:
    """Tamamlanan tanılamada ölçülen ÖÇ'lerin başlangıç ustalığı."""
    if s.status != "tamamlandi":
        return {}
    return {n: st.p for n, st in s.nodes.items() if st.status in ("biliyor", "bilmiyor", "kararli_degil")}


# ---------- JSON ----------
def to_json(s: DiagnosticSession) -> dict[str, Any]:
    return {
        "grade": s.grade, "queue": s.queue,
        "nodes": {k: {"p": v.p, "n": v.n, "correct": v.correct, "status": v.status, "reason": v.reason}
                  for k, v in s.nodes.items()},
        "answers": [{"item_id": a.item_id, "node_id": a.node_id, "chosen_index": a.chosen_index,
                     "correct": a.correct, "misconception": a.misconception, "duration_ms": a.duration_ms,
                     "at": a.at.isoformat()} for a in s.answers],
        "pending_item": s.pending_item,
    }


def from_json(sid: str, learner_id: str, status: SessionStatus, started_at: datetime, active_ms: int,
              completed_at: datetime | None, d: dict[str, Any]) -> DiagnosticSession:
    return DiagnosticSession(
        sid, learner_id, d["grade"], status, list(d["queue"]), started_at,
        nodes={k: NodeState(v["p"], v["n"], v["correct"], v["status"], v["reason"]) for k, v in d["nodes"].items()},
        answers=[Answer(a["item_id"], a["node_id"], a["chosen_index"], a["correct"], a["misconception"],
                        a["duration_ms"], datetime.fromisoformat(a["at"])) for a in d["answers"]],
        pending_item=d["pending_item"], active_ms=active_ms, completed_at=completed_at)


# ---------- öğrenme yolu (geri izleme) ----------
@dataclass(frozen=True)
class PathStep:
    node_id: str
    name: str
    p: float
    kind: Literal["temel", "hedef"]
    message: str


def learning_path(graph: CurriculumGraph, mastery: dict[str, float], target: str, *,
                  threshold: float = 0.8) -> list[PathStep]:
    """Hedef için eksik önkoşulları önce sıralar; en fazla 3 sınıf seviyesi geriye gider."""
    from .graph import remediation_plan

    order = remediation_plan(graph, mastery, target, threshold=threshold, min_weight=PREREQ_MIN_WEIGHT,
                             max_grade_drop=MAX_GRADE_DROP)
    out = []
    for n in order:
        node = graph.nodes[n]
        is_target = n == target
        out.append(PathStep(n, node.name, round(mastery.get(n, 0.0), 4), "hedef" if is_target else "temel",
                            "hedef konu" if is_target else "temeli sağlamlaştırıyoruz"))
    return out
