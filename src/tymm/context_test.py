"""Bağlam-silme testi: bağlam çıkarılınca soru hâlâ çözülebiliyorsa bağlam 'giydirilmiş'tir."""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from .model import Item

_INT = re.compile(r"\d+")


class IndependentSolver(Protocol):
    """Gerçek sistemde bağımsız bir LLM çözücü bu arayüzü uygular (Faz 2)."""

    def can_solve(self, core_stem: str, item: Item) -> bool: ...


class StructuralSolver:
    """Deterministik taban: cevabı üretmek için gereken tüm sayılar çekirdek metinde varsa çözülebilir."""

    def can_solve(self, core_stem: str, item: Item) -> bool:
        present = set(_INT.findall(core_stem))
        needed = set(_INT.findall(item.answer_expr))
        return needed <= present


@dataclass(frozen=True)
class ContextVerdict:
    functional: bool
    reason: str


def context_deletion_test(item: Item, solver: IndependentSolver | None = None) -> ContextVerdict:
    if item.context_mode == "none":
        return ContextVerdict(True, "bağlam iddiası yok")
    solver = solver or StructuralSolver()
    solvable = solver.can_solve(item.core_stem, item)
    modelling = any(s.uses_context for sol in item.solutions for s in sol.steps)
    if solvable and not modelling:
        return ContextVerdict(False, "bağlam çıkarılınca soru aynen çözülüyor (giydirilmiş bağlam)")
    if not modelling:
        return ContextVerdict(False, "çözümde bağlama dayanan bir modelleme adımı yok")
    return ContextVerdict(True, "çözüm bağlamdan veri seçimi/modelleme gerektiriyor")
