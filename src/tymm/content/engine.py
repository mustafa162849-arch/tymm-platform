"""Bildirimsel kavram tanımından doğrulanmış soru üretir.

Her soru: cevabı SymPy ile yeniden hesaplanır, tek doğru şık Z3 ile denetlenir, her çeldirici bir yanılgı
kuralından kodla türetilir, çözüm adımlarının her biri SymPy ile denklik denetiminden geçer
(`review_item` + `verify_item`). Doğrulamayı geçmeyen aday üretimde atılır.
"""
from __future__ import annotations

import random
import zlib
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

import sympy as sp

from ..boundary import BoundaryRule, NumberSet
from ..graph import CurriculumGraph
from ..misconception import REGISTRY, Misconception
from ..model import Item, ItemKind, Option, Solution, Step
from ..review import ReviewReport, review_item
from ..verify import safe_parse, solutions_of, to_fraction

P = dict[str, Fraction]
StepSpec = tuple[str, str, str, str]          # (metin, önce, sonra, bileşen)
GENERATOR = "katalog:v1"


def fmt(v: Fraction) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


def dec(v: Fraction) -> str:
    """Ondalık gösterim (Türkçe virgül); paydası 10'un kuvveti olmayan değerde kesir."""
    scaled = v * 1000
    if scaled.denominator != 1:
        return fmt(v)
    n = int(scaled)
    s = f"{abs(n):04d}"
    whole, frac = s[:-3], s[-3:].rstrip("0")
    out = (whole.lstrip("0") or "0") + ("," + frac if frac else "")
    return ("-" if n < 0 else "") + out


@dataclass(frozen=True)
class Mis:
    key: str
    description: str
    fn: Callable[[P], Fraction | None]


@dataclass(frozen=True)
class Concept:
    node: str
    name: str
    grade: int
    intro: str                                       # ders anlatımının açılışı
    tip: str                                         # kapanış ipucu
    draw: Callable[[random.Random], dict[str, int] | None]
    expr: Callable[[P], str]
    stem: Callable[[P], str]
    steps: Callable[[P, Fraction], list[StepSpec]]
    mis: tuple[Mis, ...]
    kind: ItemKind = "compute"
    level: str = "uygulama"
    show: Callable[[Fraction], str] = fmt
    max_abs: int = 1000


def code_of(node: str, key: str) -> str:
    return f"M_{node.upper()}_{key}"


def register(c: Concept) -> None:
    for m in c.mis:
        code = code_of(c.node, m.key)
        REGISTRY[code] = Misconception(code, c.node, m.description, m.fn)


def rule_for(c: Concept) -> BoundaryRule:
    return BoundaryRule(c.node, NumberSet.DOGAL, max_abs_value=c.max_abs)


def _truth(c: Concept, expr: str) -> Fraction:
    if c.kind == "compute":
        return to_fraction(sp.nsimplify(safe_parse(expr)))
    sols = solutions_of(expr)
    if len(sols) != 1:
        raise ValueError(f"tek çözüm yok: {expr}")
    return next(iter(sols))


def _second_strategy(c: Concept, expr: str, truth: Fraction) -> Solution:
    v = fmt(truth)
    if c.kind == "compute":
        return Solution("tahmin_kontrol", (
            Step("Sonucu tahmin et, işlemi tek seferde yeniden hesapla ve karşılaştır", expr, v, "muhakeme"),))
    lhs, _, rhs = expr.partition("=")
    sub = lhs.replace("x", f"({v})")
    sub_r = rhs.replace("x", f"({v})")
    return Solution("tahmin_kontrol", (
        Step(f"x = {v} değerini denklemin sol tarafına koy ve hesapla", sub, sub_r, "muhakeme"),
        Step("Her iki taraf eşit çıktı: bulunan değer denklemi sağlar", f"x={v}", f"x={v}", "muhakeme"),
    ))


def build_items(c: Concept, count: int = 8) -> list[Item]:
    """Kavram için deterministik, tekrarsız `count` soru üretir (tohum: düğüm adı)."""
    rng = random.Random(zlib.crc32(c.node.encode()))
    seen: set[str] = set()
    out: list[Item] = []
    for _ in range(600):
        if len(out) >= count:
            break
        d = c.draw(rng)
        if d is None:
            continue
        p = {k: Fraction(v) for k, v in d.items()}
        stem = c.stem(p)
        if stem in seen:
            continue
        expr = c.expr(p)
        try:
            truth = _truth(c, expr)
        except (ValueError, ZeroDivisionError):
            continue
        if abs(truth) > c.max_abs:
            continue
        wrong: list[tuple[str, Fraction]] = []
        for m in c.mis:
            v = Misconception(code_of(c.node, m.key), c.node, m.description, m.fn).apply(p)
            if v is None or v == truth or any(v == w for _, w in wrong) or abs(v) > 10 * c.max_abs:
                continue
            wrong.append((code_of(c.node, m.key), v))
        if len(wrong) < 3:
            continue
        opts = [Option(c.show(truth), truth, None)] + [Option(c.show(v), v, code) for code, v in wrong[:3]]
        if len({o.text for o in opts}) != 4:
            continue
        rng.shuffle(opts)
        idx = next(i for i, o in enumerate(opts) if o.misconception is None)
        main = Solution("cebirsel", tuple(Step(t, b, a, comp) for t, b, a, comp in c.steps(p, truth)))
        item = Item(
            id=f"{c.node}-{len(out) + 1:02d}", node_id=c.node, kind=c.kind, stem=stem, core_stem=stem, params=p,
            answer_expr=expr, options=opts, answer_index=idx,
            solutions=[main, _second_strategy(c, expr, truth)], cognitive_level=c.level,  # type: ignore[arg-type]
            ops_used={ch for ch in expr if ch in "+-*/"}, generator=GENERATOR,
        )
        seen.add(stem)
        out.append(item)
    return out


def review_all(c: Concept, items: list[Item], graph: CurriculumGraph) -> list[tuple[Item, ReviewReport]]:
    rule = rule_for(c)
    res: list[tuple[Item, ReviewReport]] = []
    for it in items:
        rep = review_item(it, graph, rule)
        if rep.decision == "yeniden_yaz":
            problems = [f"{a.axis}: {f}" for a in rep.axes for f in a.findings]
            raise ValueError(f"{it.id} denetimden geçmedi: {problems}")
        res.append((it, rep))
    return res
