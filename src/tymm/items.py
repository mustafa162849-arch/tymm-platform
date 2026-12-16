"""Parametrik soru şablonları. Cevap ve çeldiriciler kodla hesaplanır, LLM tahmini kullanılmaz."""
from __future__ import annotations

import random
from fractions import Fraction
from math import gcd

from .misconception import for_concept
from .model import ContextMode, Item, Option, Solution, Step


def fmt(v: Fraction) -> str:
    return str(v.numerator) if v.denominator == 1 else f"{v.numerator}/{v.denominator}"


class TemplateError(RuntimeError):
    pass


def _lcm(a: int, b: int) -> int:
    return a * b // gcd(a, b)


def _build_options(
    truth: Fraction, concept: str, params: dict[str, Fraction], rng: random.Random
) -> tuple[list[Option], int] | None:
    seen = {truth}
    opts = [Option(fmt(truth), truth, None)]
    for m in for_concept(concept):
        v = m.apply(params)
        if v is None or v in seen or v <= 0 and concept == "frac_add_diff":
            continue
        seen.add(v)
        opts.append(Option(fmt(v), v, m.code))
    if len(opts) < 4:
        return None
    opts = opts[:4]
    rng.shuffle(opts)
    idx = next(i for i, o in enumerate(opts) if o.misconception is None)
    return opts, idx


def frac_add_diff(rng: random.Random, context: ContextMode = "none") -> Item:
    for _ in range(200):
        b, d = rng.randint(2, 9), rng.randint(2, 9)
        if b == d:
            continue
        a, c = rng.randint(1, b - 1), rng.randint(1, d - 1)
        truth = Fraction(a, b) + Fraction(c, d)
        if truth.denominator == 1:
            continue
        p = {k: Fraction(v) for k, v in {"a": a, "b": b, "c": c, "d": d}.items()}
        built = _build_options(truth, "frac_add_diff", p, rng)
        if built is None:
            continue
        opts, idx = built
        expr = f"{a}/{b}+{c}/{d}"
        core = f"{a}/{b} + {c}/{d} işleminin sonucu kaçtır?"
        l = _lcm(b, d)
        ca, cc = a * (l // b), c * (l // d)
        use_ctx = context == "functional"
        alg = Solution("cebirsel", (
            Step("Paydaları eşitle", expr, f"{a * d}/{b * d}+{c * b}/{d * b}", "islem"),
            Step("Payları topla", f"{a * d}/{b * d}+{c * b}/{d * b}", f"{a * d + c * b}/{b * d}", "islem"),
            Step("Sadeleştir", f"{a * d + c * b}/{b * d}", fmt(truth), "islem"),
        ))
        vis = Solution("gorsel_temsil", (
            Step(f"Bütünü {l} eş parçaya böl (ortak bölme sayısı)", expr, f"{ca}/{l}+{cc}/{l}", "temsil"),
            Step("Boyalı parçaları say", f"{ca}/{l}+{cc}/{l}", f"{ca + cc}/{l}", "temsil"),
            Step("Sade biçime getir", f"{ca + cc}/{l}", fmt(truth), "muhakeme"),
        ))
        if use_ctx:
            e, f = rng.randint(1, 5), rng.randint(2, 9)
            p["e"], p["f"] = Fraction(e), Fraction(f)
            pick = Step("Süt ve yoğurt miktarlarını seç; su ilgisiz veridir", expr, expr, "baglam_modelleme", True)
            alg = Solution(alg.strategy, (pick, *alg.steps))
            vis = Solution(vis.strategy, (pick, *vis.steps))
            stem = (f"Bir tarifte {a}/{b} bardak süt, {c}/{d} bardak yoğurt ve {e}/{f} bardak su yazıyor. "
                    "Ayşe yalnızca süt ve yoğurdu aynı kaba koyuyor. Kapta kaç bardak sıvı olur?")
            core = "Verilen miktarlardan seçilen iki miktarın toplamı kaçtır?"
        elif context == "costume":
            stem = (f"Ayşe bir tarifte {a}/{b} bardak süt ve {c}/{d} bardak yoğurt kullanıyor. "
                    "Toplam kaç bardak sıvı kullanmıştır?")
            core = f"{a}/{b} + {c}/{d} işleminin sonucu kaçtır?"
        else:
            stem = core
        return Item(
            id=f"frac_add_diff-{a}-{b}-{c}-{d}-{context}", node_id="frac_add_diff", kind="compute",
            stem=stem, core_stem=core, params=p, answer_expr=expr, options=opts, answer_index=idx,
            solutions=[alg, vis], cognitive_level="uygulama", context_mode=context, ops_used={"+", "*", "/"},
        )
    raise TemplateError("frac_add_diff: geçerli parametre bulunamadı")


def eq_two_step(rng: random.Random, context: ContextMode = "none") -> Item:
    if context != "none":
        raise TemplateError("eq_two_step için bağlam şablonu henüz yok")
    for _ in range(200):
        a, b, x = rng.randint(2, 9), rng.randint(1, 20), rng.randint(2, 12)
        c = a * x + b
        p = {"a": Fraction(a), "b": Fraction(b), "c": Fraction(c)}
        truth = Fraction(x)
        built = _build_options(truth, "eq_two_step", p, rng)
        if built is None:
            continue
        opts, idx = built
        eq = f"{a}*x+{b}={c}"
        alg = Solution("cebirsel", (
            Step("Her iki taraftan sabiti çıkar", eq, f"{a}*x={c - b}", "islem"),
            Step("Her iki tarafı katsayıya böl", f"{a}*x={c - b}", f"x={x}", "islem"),
        ))
        guess = Solution("tahmin_kontrol", (
            Step(f"x = {x} dene", f"{a}*{x}+{b}", f"{c}", "muhakeme"),
            Step("Denklemi sağlayan değer", f"{x}", f"{x}", "muhakeme"),
        ))
        stem = f"{a}x + {b} = {c} denkleminde x kaçtır?"
        return Item(
            id=f"eq_two_step-{a}-{b}-{x}", node_id="eq_two_step", kind="equation", stem=stem, core_stem=stem,
            params=p, answer_expr=eq, options=opts, answer_index=idx, solutions=[alg, guess],
            cognitive_level="uygulama", ops_used={"+", "-", "*", "/"},
        )
    raise TemplateError("eq_two_step: geçerli parametre bulunamadı")


TEMPLATES = {"frac_add_diff": frac_add_diff, "eq_two_step": eq_two_step}
