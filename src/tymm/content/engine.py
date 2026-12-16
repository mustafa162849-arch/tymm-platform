"""Bildirimsel kavram tanımından doğrulanmış soru üretir.

Her soru: cevabı SymPy ile yeniden hesaplanır, tek doğru şık Z3 ile denetlenir, her çeldirici bir yanılgı
kuralından kodla türetilir, çözüm adımlarının her biri SymPy ile denklik denetiminden geçer
(`review_item` + `verify_item`). Doğrulamayı geçmeyen aday üretimde atılır.
"""
from __future__ import annotations

import random
import re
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
GENERATOR = "katalog:v2"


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


def _check_strategy(c: Concept, expr: str, truth: Fraction) -> Solution:
    """Denklemde yerine koyarak kontrol; işlemde ters işlemle (sonuç − ifade = 0) kontrol yerine kullanılmaz."""
    v = fmt(truth)
    lhs, _, rhs = expr.partition("=")
    sub = lhs.replace("x", f"({v})")
    sub_r = rhs.replace("x", f"({v})")
    return Solution("yerine_koyma", (
        Step(f"x = {v} değerini denklemin sol tarafına koy ve hesapla", sub, sub_r, "muhakeme"),
        Step("Her iki taraf eşit çıktı: bulunan değer denklemi sağlar", f"x={v}", f"x={v}", "muhakeme"),
    ))


def _strategies(c: Concept, p: P, expr: str, truth: Fraction) -> list[Solution] | None:
    from .enrich import E
    main = Solution("cebirsel", tuple(Step(t, b, a, comp) for t, b, a, comp in c.steps(p, truth)))
    en = E.get(c.node)
    if en is not None and en.alt is not None and en.alt_name:
        res = en.alt(p, truth)
        name, specs = res if isinstance(res, tuple) else (en.alt_name, res)
        alt = Solution(name, tuple(Step(t, b, a, comp) for t, b, a, comp in specs))
    elif c.kind == "equation":
        alt = _check_strategy(c, expr, truth)
    else:
        return None                     # ikinci gerçek strateji yoksa soru üretilmez (sahte strateji yok)
    return [main, alt]


def _score(c: Concept, stem: str, truth: Fraction, steps: int) -> int:
    """Kavram içi göreli zorluk: sayı büyüklüğü, kesirli/negatif cevap, adım sayısı."""
    digits = sum(len(t) for t in re.findall(r"\d+", stem))
    return digits + 3 * (truth.denominator != 1) + 2 * (truth < 0) + steps


def _make(c: Concept, rng: random.Random, p: P, stem: str, core: str, expr: str, truth: Fraction,
          story_select: str | None) -> Item | None:
    wrong: list[tuple[str, Fraction]] = []
    for m in c.mis:
        v = Misconception(code_of(c.node, m.key), c.node, m.description, m.fn).apply(p)
        if v is None or v == truth or any(v == w for _, w in wrong) or abs(v) > 10 * c.max_abs:
            continue
        wrong.append((code_of(c.node, m.key), v))
    if len(wrong) < 3:
        return None
    opts = [Option(c.show(truth), truth, None)] + [Option(c.show(v), v, code) for code, v in wrong[:3]]
    if len({o.text for o in opts}) != 4:
        return None
    sols = _strategies(c, p, expr, truth)
    if sols is None:
        return None
    rng.shuffle(opts)
    idx = next(i for i, o in enumerate(opts) if o.misconception is None)
    level = c.level
    if story_select is not None:
        pick = Step(story_select, expr, expr, "baglam_modelleme", True)
        sols = [Solution(s.strategy, (pick, *s.steps)) for s in sols]
        level = "muhakeme"
    return Item(
        id="", node_id=c.node, kind=c.kind, stem=stem, core_stem=core, params=p,
        answer_expr=expr, options=opts, answer_index=idx, solutions=sols, cognitive_level=level,  # type: ignore[arg-type]
        context_mode="functional" if story_select is not None else "none",
        ops_used={ch for ch in expr if ch in "+-*/"}, generator=GENERATOR,
        difficulty="ileri" if story_select is not None else "orta",
    )


CORE_STORY = "Bağlamdaki gerekli verilerle kurulan işlemin sonucu kaçtır?"


def build_items(c: Concept, count: int = 12, stories: int = 6) -> list[Item]:
    """Kavram için deterministik, tekrarsız soru seti: `count` yalın (temel/orta) + `stories` yeni nesil (ileri).

    Yalın soruların en kolay üçte biri 'temel', kalanı 'orta' olur (kavram içi göreli zorluk puanı).
    Yeni nesil sorular gereksiz veri içerir ve çözüm önce veri seçimi/modelleme adımıyla başlar.
    """
    from .enrich import E
    rng = random.Random(zlib.crc32(c.node.encode()))
    en = E.get(c.node)
    seen_stem: set[str] = set()
    seen_params: set[tuple[tuple[str, Fraction], ...]] = set()
    plain: list[tuple[int, Item]] = []
    story: list[Item] = []
    want_story = stories if en is not None else 0
    for _ in range(4000):
        if len(plain) >= count and len(story) >= want_story:
            break
        d = c.draw(rng)
        if d is None:
            continue
        p = {k: Fraction(v) for k, v in d.items()}
        key = tuple(sorted(p.items()))
        if key in seen_params:
            continue
        expr = c.expr(p)
        try:
            truth = _truth(c, expr)
        except (ValueError, ZeroDivisionError):
            continue
        if abs(truth) > c.max_abs:
            continue
        make_story = len(plain) >= count or (len(story) < want_story and rng.random() < 0.34)
        if make_story and en is not None and len(story) < want_story:
            p["z"] = Fraction(rng.randint(2, 9))
            stem = en.story(p)
            it = None if stem in seen_stem else _make(c, rng, p, stem, CORE_STORY, expr, truth, en.select)
            if it is not None:
                story.append(it)
        elif len(plain) < count:
            stem = c.stem(p)
            it = None if stem in seen_stem else _make(c, rng, p, stem, stem, expr, truth, None)
            if it is not None:
                plain.append((_score(c, stem, truth, len(it.solutions[0].steps)), it))
        else:
            continue
        if it is not None:
            seen_stem.add(stem)
            seen_params.add(key)
    ranked = [it for _, it in sorted(plain, key=lambda x: x[0])]
    cut = len(ranked) // 3
    out: list[Item] = []
    for i, it in enumerate(ranked):
        it.difficulty = "temel" if i < cut else "orta"
        out.append(it)
    out.extend(story)
    for i, it in enumerate(out):
        it.id = f"{c.node}-k2-{i + 1:02d}"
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
