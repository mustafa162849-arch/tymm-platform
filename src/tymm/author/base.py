"""Sağlayıcıdan bağımsız sözleşme: istek (program bağlamı) -> taslak (yapılandırılmış soru)."""
from __future__ import annotations

from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

PROMPT_VERSION = "v1"


class AuthorError(RuntimeError):
    """Sağlayıcı taslak üretemedi (ret, ağ, şema dışı yanıt). Yeniden yazdırmakla düzelmez."""


class DraftInvalid(ValueError):
    """Taslak geldi ama Item'a çevrilemiyor (geçersiz sayı/indeks). Bulguyla yeniden yazdırılır."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Param(_Strict):
    name: str = Field(description="Tek küçük harf: a, b, c, ...")
    value: str = Field(description="Kesir veya tam sayı, 'p/q' ya da 'n' biçiminde")


class DraftStep(_Strict):
    text: str
    before: str = Field(description="SymPy ile ayrıştırılabilir ifade veya 'a*x+b=c' denklemi")
    after: str
    component: str = Field(description="TYMM süreç bileşeni: islem, temsil, muhakeme, baglam_modelleme")
    uses_context: bool


class DraftSolution(_Strict):
    strategy: str
    steps: list[DraftStep]


class DraftOption(_Strict):
    text: str
    value: str = Field(description="Şıkkın sayısal değeri 'p/q' ya da 'n'")
    misconception: str | None = Field(description="Çeldiriciyi üreten yanılgı kodu; doğru şıkta null")


class ItemDraft(_Strict):
    stem: str
    core_stem: str = Field(description="Bağlamdan arındırılmış matematiksel çekirdek")
    params: list[Param]
    answer_expr: str
    options: list[DraftOption]
    answer_index: int
    solutions: list[DraftSolution]
    cognitive_level: Literal["hatirlama", "uygulama", "muhakeme"]
    ops_used: list[str]


class MisconceptionHint(_Strict):
    code: str
    description: str


class AuthorRequest(_Strict):
    node_id: str
    node_name: str
    grade: int | None
    kind: Literal["compute", "equation"]
    context: Literal["none", "functional", "costume"]
    number_set: str | None
    max_abs_value: float | None
    allowed_ops: list[str]
    forbidden_concepts: list[str]
    misconceptions: list[MisconceptionHint]
    seed: int
    feedback: list[str] = Field(default_factory=list, description="Önceki turun inceleme bulguları")


class ItemAuthor(Protocol):
    @property
    def name(self) -> str: ...

    def draft(self, req: AuthorRequest) -> ItemDraft: ...
