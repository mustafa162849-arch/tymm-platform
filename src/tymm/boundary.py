"""Kavram sınırı kural motoru: sayı kümesi, işlem, değer aralığı, yasak kavramlar."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import StrEnum
from fractions import Fraction


class NumberSet(StrEnum):
    DOGAL = "dogal"
    TAM_SAYI = "tam_sayi"
    KESIR = "kesir"          # pozitif kesirler (payda > 0)
    RASYONEL = "rasyonel"


@dataclass(frozen=True)
class BoundaryRule:
    node_id: str
    number_set: NumberSet
    max_abs_value: int = 1000
    allowed_ops: frozenset[str] = frozenset({"+", "-", "*", "/"})
    # yasak kavram adı -> metinde aranacak (küçük harfli) anahtar ifadeler
    forbidden_concepts: dict[str, tuple[str, ...]] = field(default_factory=dict)


@dataclass(frozen=True)
class Violation:
    rule: str
    detail: str
    quote: str = ""


def _in_set(v: Fraction, ns: NumberSet) -> bool:
    if ns is NumberSet.DOGAL:
        return v.denominator == 1 and v >= 0
    if ns is NumberSet.TAM_SAYI:
        return v.denominator == 1
    if ns is NumberSet.KESIR:
        return v >= 0
    return True


def _tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


_OPS = re.compile(r"[+\-*/]")


def check_boundary(
    rule: BoundaryRule,
    *,
    text: str,
    params: dict[str, Fraction],
    ops_used: set[str],
) -> list[Violation]:
    """Soru metni, parametreler ve çözümde kullanılan işlemleri kurala göre denetler."""
    out: list[Violation] = []
    for name, v in params.items():
        if not _in_set(v, rule.number_set):
            out.append(Violation("sayi_kumesi", f"{name}={v} {rule.number_set.value} kümesinde değil"))
        if abs(v) > rule.max_abs_value:
            out.append(Violation("deger_araligi", f"|{name}|={abs(v)} > {rule.max_abs_value}"))
    for op in sorted(ops_used - rule.allowed_ops):
        out.append(Violation("islem", f"izinli olmayan işlem: {op}"))
    low = _tr_lower(text)
    for concept, phrases in rule.forbidden_concepts.items():
        for ph in phrases:
            if _tr_lower(ph) in low:
                out.append(Violation("yasak_kavram", f"yasak kavram: {concept}", quote=ph))
                break
    return out
