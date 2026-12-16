"""Soru, çözüm ve seçenek veri modeli."""
from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from typing import Literal

ItemKind = Literal["compute", "equation"]
ContextMode = Literal["none", "functional", "costume"]
Difficulty = Literal["temel", "orta", "ileri"]


@dataclass(frozen=True)
class Step:
    text: str
    before: str            # sembolik/sayısal ifade veya "a*x+b=c" biçiminde denklem
    after: str
    component: str         # TYMM süreç bileşeni etiketi (örn. "temsil", "muhakeme")
    uses_context: bool = False


@dataclass(frozen=True)
class Solution:
    strategy: str          # "cebirsel", "tahmin_kontrol", "gorsel" ...
    steps: tuple[Step, ...]


@dataclass(frozen=True)
class Option:
    text: str
    value: Fraction
    misconception: str | None = None   # doğru şıkta None


@dataclass
class Item:
    id: str
    node_id: str
    kind: ItemKind
    stem: str
    core_stem: str                       # bağlamdan arındırılmış matematiksel çekirdek
    params: dict[str, Fraction]
    answer_expr: str                     # compute: ifade; equation: "x" değişkeni için kısıt
    options: list[Option]
    answer_index: int
    solutions: list[Solution]
    cognitive_level: Literal["hatirlama", "uygulama", "muhakeme"]
    context_mode: ContextMode = "none"
    ops_used: set[str] = field(default_factory=set)
    generator: str = "sablon:v1"
    difficulty: Difficulty = "orta"

    @property
    def correct(self) -> Option:
        return self.options[self.answer_index]
