"""Üretim hattı ve içerik durum makinesi. İnsan imzası olmadan 'yayinda' durumuna geçilemez."""
from __future__ import annotations

import random
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .boundary import BoundaryRule
from .graph import CurriculumGraph
from .items import TEMPLATES, TemplateError
from .model import ContextMode, Item
from .review import ReviewReport, review_item

STATES = ["taslak", "otomatik_dogrulandi", "yz_denetci_gecti", "editor_onayli", "yayinda", "gozden_gecirme", "arsiv"]
_NEXT = {
    "taslak": {"otomatik_dogrulandi"},
    "otomatik_dogrulandi": {"yz_denetci_gecti", "taslak"},
    "yz_denetci_gecti": {"editor_onayli", "taslak"},
    "editor_onayli": {"yayinda", "taslak"},
    "yayinda": {"gozden_gecirme", "arsiv"},
    "gozden_gecirme": {"taslak", "arsiv"},
    "arsiv": set(),
}


class GenerationFailed(RuntimeError):
    def __init__(self, attempts: list[ReviewReport]):
        self.attempts = attempts
        super().__init__(f"{len(attempts)} denemede kapıları geçen soru üretilemedi")


class TransitionError(RuntimeError):
    pass


@dataclass
class Signature:
    reviewer_id: str
    stage: str          # 'editor' | 'alan_uzmani'
    decision: str       # 'onay' | 'red'
    at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class ContentRecord:
    item: Item
    report: ReviewReport
    state: str = "taslak"
    signatures: list[Signature] = field(default_factory=list)
    audit: list[tuple[str, str, str]] = field(default_factory=list)   # (kimden, kime, kim)

    def advance(self, to: str, *, actor: str = "sistem") -> None:
        if to not in _NEXT[self.state]:
            raise TransitionError(f"{self.state} -> {to} geçişi yok")
        if to == "otomatik_dogrulandi" and self.report.axis("matematiksel_tutarlilik").hard:
            raise TransitionError("matematik doğrulaması geçmeden ilerlenemez")
        if to == "yz_denetci_gecti" and self.report.decision == "yeniden_yaz":
            raise TransitionError("denetçi 'yeniden yaz' dedi")
        if to == "editor_onayli" and not self._signed("editor"):
            raise TransitionError("editör onayı yok")
        if to == "yayinda" and not self._signed("alan_uzmani"):
            raise TransitionError("alan uzmanı imzası olmadan yayına alınamaz")
        self.audit.append((self.state, to, actor))
        self.state = to

    def sign(self, sig: Signature) -> None:
        if sig.stage not in ("editor", "alan_uzmani"):
            raise TransitionError(f"geçersiz aşama: {sig.stage}")
        self.signatures.append(sig)
        self.audit.append((self.state, self.state, f"imza:{sig.stage}:{sig.decision}:{sig.reviewer_id}"))

    def _signed(self, stage: str) -> bool:
        approvals = [s for s in self.signatures if s.stage == stage]
        return bool(approvals) and approvals[-1].decision == "onay"


def generate(
    template: str,
    graph: CurriculumGraph,
    rule: BoundaryRule | None,
    *,
    seed: int,
    context: ContextMode = "none",
    max_rounds: int = 3,
    learner_grade: int | None = None,
) -> ContentRecord:
    """Şablondan soru üretir; denetçi reddederse yeni parametrelerle en çok `max_rounds` tur dener."""
    rng = random.Random(seed)
    attempts: list[ReviewReport] = []
    for _ in range(max_rounds):
        try:
            item = TEMPLATES[template](rng, context)
        except TemplateError:
            break
        report = review_item(item, graph, rule, learner_grade=learner_grade)
        attempts.append(report)
        if report.decision != "yeniden_yaz" and report.axis("baglam_islevselligi").score >= 1.0:
            rec = ContentRecord(item, report)
            rec.advance("otomatik_dogrulandi")
            rec.advance("yz_denetci_gecti")
            return rec
    raise GenerationFailed(attempts)
