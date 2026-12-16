"""İnceleme motoru: eksen bazlı puan, kanıtlı bulgu ve karar."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from typing import Literal

from .boundary import BoundaryRule, check_boundary
from .context_test import IndependentSolver, context_deletion_test
from .graph import CurriculumGraph
from .misconception import REGISTRY
from .model import Item
from .verify import verify_item

Decision = Literal["kabul", "kucuk_duzeltme", "yeniden_yaz"]


@dataclass
class AxisResult:
    axis: str
    score: float                    # 0..1
    findings: list[str] = field(default_factory=list)
    hard: bool = False              # True: yayın engeli


@dataclass
class ReviewReport:
    item_id: str
    axes: list[AxisResult]
    decision: Decision
    confidence: float

    def axis(self, name: str) -> AxisResult:
        return next(a for a in self.axes if a.axis == name)


def review_item(
    item: Item,
    graph: CurriculumGraph,
    rule: BoundaryRule | None,
    *,
    learner_grade: int | None = None,
    solver: IndependentSolver | None = None,
) -> ReviewReport:
    axes: list[AxisResult] = []

    # 1. Programa uygunluk
    a = AxisResult("programa_uygunluk", 1.0)
    node = graph.nodes.get(item.node_id)
    if node is None:
        a.score, a.hard = 0.0, True
        a.findings.append(f"düğüm grafta yok: {item.node_id}")
    elif learner_grade is not None and node.grade is not None and node.grade > learner_grade:
        a.score, a.hard = 0.0, True
        a.findings.append(f"soru {node.grade}. sınıf düzeyinde, hedef {learner_grade}")
    axes.append(a)

    # 2. Kavram sınırı
    b = AxisResult("kavram_siniri", 1.0)
    if rule is None:
        b.score = 0.5
        b.findings.append("bu düğüm için sınır kuralı tanımlı değil (denetlenemedi)")
    else:
        text = item.stem + " " + " ".join(s.text for sol in item.solutions for s in sol.steps)
        for v in check_boundary(rule, text=text, params=item.params, ops_used=item.ops_used):
            b.findings.append(f"{v.rule}: {v.detail}" + (f" (alıntı: {v.quote})" if v.quote else ""))
        if any(f for f in b.findings):
            b.score, b.hard = 0.0, True
    axes.append(b)

    # 3. Bağlam işlevselliği
    c = AxisResult("baglam_islevselligi", 1.0)
    verdict = context_deletion_test(item, solver)
    if not verdict.functional:
        c.score = 0.2
        c.findings.append(verdict.reason)
    axes.append(c)

    # 4. Matematiksel tutarlılık
    d = AxisResult("matematiksel_tutarlilik", 1.0)
    rep = verify_item(item)
    if not rep.ok:
        d.score, d.hard = 0.0, True
        d.findings.extend(rep.issues)
    axes.append(d)

    # 5. Çeldirici niteliği
    e = AxisResult("celdirici_niteligi", 1.0)
    wrong = [o for i, o in enumerate(item.options) if i != item.answer_index]
    bound = [o for o in wrong if o.misconception in REGISTRY]
    if len(bound) < len(wrong):
        e.score = 0.0
        e.hard = True
        e.findings.append("yanılgıya bağlı olmayan çeldirici var")
    elif len({o.misconception for o in wrong}) < len(wrong):
        e.score = 0.5
        e.findings.append("aynı yanılgıya bağlı birden fazla çeldirici")
    axes.append(e)

    hard = any(x.hard for x in axes)
    soft = any(x.score < 1.0 for x in axes)
    decision: Decision = "yeniden_yaz" if hard else ("kucuk_duzeltme" if soft else "kabul")
    # Güven: sınır kuralı yoksa veya bağımsız LLM çözücü kullanılmadıysa düşer.
    confidence = 0.95
    if rule is None:
        confidence -= 0.25
    if solver is None and item.context_mode != "none":
        confidence -= 0.1   # yalnız yapısal bağlam testi
    return ReviewReport(item.id, axes, decision, round(confidence, 3))


@dataclass
class SetReport:
    ok: bool
    findings: list[str]


def review_set(items: list[Item], *, max_same_position_ratio: float = 0.6) -> SetReport:
    """Set bütünlüğü: yinelenen gövde, cevap konumu dengesi, düğüm kapsamı."""
    findings: list[str] = []
    if not items:
        return SetReport(False, ["boş set"])
    stems = Counter(i.stem for i in items)
    dup = [s for s, n in stems.items() if n > 1]
    if dup:
        findings.append(f"yinelenen soru gövdesi: {len(dup)}")
    pos = Counter(i.answer_index for i in items)
    if len(items) >= 5 and max(pos.values()) / len(items) > max_same_position_ratio:
        findings.append(f"cevap konumu dengesiz: {dict(pos)}")
    return SetReport(not findings, findings)
