"""Matematik doğrulama kapısı: SymPy ile yeniden hesap, Z3 ile tek doğru şık, adım denkliği."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction

import sympy as sp
import z3
from sympy.parsing.sympy_parser import (
    convert_xor,
    parse_expr,
    standard_transformations,
)

from .misconception import REGISTRY
from .model import Item, Solution

_ALLOWED = re.compile(r"^[0-9xX+\-*/^().\s=]+$")
_X = sp.Symbol("x")
_TRANSFORMS = (*standard_transformations, convert_xor)
_SAFE_GLOBALS = {"Integer": sp.Integer, "Float": sp.Float, "Rational": sp.Rational, "Symbol": sp.Symbol}


class UnsafeExpression(ValueError):
    pass


def safe_parse(expr: str) -> sp.Expr:
    """Yalnız rakam, x, + - * / ^ ( ) . karakterlerine izin verir; eval yüzeyi kapalıdır."""
    if len(expr) > 200 or not _ALLOWED.match(expr) or "=" in expr or "**" in expr:
        raise UnsafeExpression(f"geçersiz ifade: {expr!r}")
    # Kaynak tüketimi (DoS) sınırları: tek üs, 2 haneli sabit üs, <= 9 haneli sayılar
    if expr.count("^") > 1 or any(len(t) > 9 for t in re.findall(r"\d+", expr)):
        raise UnsafeExpression(f"üs/sayı sınırı aşıldı: {expr!r}")
    for m in re.finditer(r"\^\s*(\(\d{1,2}/\d{1,2}\)|.?\d*)", expr):     # sabit üs veya (p/q) kök üssü
        g = m.group(1)
        if g.startswith("("):
            continue
        if not g.isdigit() or int(g) > 12:
            raise UnsafeExpression(f"üs sabit ve <= 12 olmalı: {expr!r}")
    try:
        return sp.sympify(
            parse_expr(
                expr.replace("X", "x"),
                local_dict={"x": _X},
                global_dict=dict(_SAFE_GLOBALS),
                transformations=_TRANSFORMS,
                evaluate=True,
            )
        )
    except Exception as exc:  # sözdizimi hataları
        raise UnsafeExpression(f"ayrıştırılamadı: {expr!r}: {exc}") from exc


def to_fraction(v: sp.Expr) -> Fraction:
    if not v.is_Rational:
        raise ValueError(f"rasyonel değil: {v}")
    return Fraction(int(v.p), int(v.q))


def solutions_of(eq: str) -> set[Fraction]:
    lhs, _, rhs = eq.partition("=")
    sol = sp.solve(sp.Eq(safe_parse(lhs), safe_parse(rhs)), _X)
    return {to_fraction(sp.nsimplify(s)) for s in sol}


def steps_equivalent(before: str, after: str) -> bool:
    if "=" in before or "=" in after:
        if "=" not in before or "=" not in after:
            return False
        return solutions_of(before) == solutions_of(after)
    return bool(sp.simplify(safe_parse(before) - safe_parse(after)) == 0)


def _to_z3(e: sp.Expr, xs: dict[str, z3.ArithRef]) -> z3.ArithRef:
    if e.is_Integer:
        return z3.RealVal(int(e))
    if e.is_Rational:
        return z3.RealVal(f"{e.p}/{e.q}")
    if e.is_Symbol:
        return xs[str(e)]
    if e.is_Add:
        r = _to_z3(e.args[0], xs)
        for a in e.args[1:]:
            r = r + _to_z3(a, xs)
        return r
    if e.is_Mul:
        r = _to_z3(e.args[0], xs)
        for a in e.args[1:]:
            r = r * _to_z3(a, xs)
        return r
    if e.is_Pow and e.exp.is_Integer and int(e.exp) >= 0:
        r = z3.RealVal(1)
        for _ in range(int(e.exp)):
            r = r * _to_z3(e.base, xs)
        return r
    if e.is_Pow and e.exp.is_Integer:
        return 1 / _to_z3(e.base ** (-e.exp), xs)
    raise ValueError(f"Z3'e çevrilemeyen ifade: {e}")


@dataclass
class VerifyReport:
    ok: bool = True
    issues: list[str] = field(default_factory=list)

    def fail(self, msg: str) -> None:
        self.ok = False
        self.issues.append(msg)


def _true_value(item: Item) -> Fraction:
    """Cevabı model çıktısından bağımsız olarak SymPy ile yeniden hesaplar."""
    if item.kind == "compute":
        return to_fraction(sp.nsimplify(safe_parse(item.answer_expr)))
    sols = solutions_of(item.answer_expr)
    if len(sols) != 1:
        raise ValueError(f"denklemin tek çözümü yok: {sols}")
    return next(iter(sols))


def _exactly_one_option_satisfies(item: Item) -> list[int]:
    """Z3: kısıtı sağlayan şıkların indeksleri (tek elemanlı olmalı)."""
    x = z3.Real("x")
    if item.kind == "compute":
        constraint = x == _to_z3(safe_parse(item.answer_expr), {"x": x})
    else:
        lhs, _, rhs = item.answer_expr.partition("=")
        constraint = _to_z3(safe_parse(lhs), {"x": x}) == _to_z3(safe_parse(rhs), {"x": x})
    hits: list[int] = []
    for i, opt in enumerate(item.options):
        s = z3.Solver()
        s.add(constraint, x == z3.RealVal(f"{opt.value.numerator}/{opt.value.denominator}"))
        if s.check() == z3.sat:
            hits.append(i)
    return hits


def _check_solution(sol: Solution, truth: Fraction, rep: VerifyReport) -> None:
    if not sol.steps:
        rep.fail(f"çözüm '{sol.strategy}' adımsız")
        return
    for k, st in enumerate(sol.steps):
        try:
            if not steps_equivalent(st.before, st.after):
                rep.fail(f"'{sol.strategy}' adım {k + 1} denk değil: {st.before} -> {st.after}")
        except (UnsafeExpression, ValueError) as exc:
            rep.fail(f"'{sol.strategy}' adım {k + 1} doğrulanamadı: {exc}")
    last = sol.steps[-1].after
    try:
        final = solutions_of(last).pop() if "=" in last else to_fraction(sp.nsimplify(safe_parse(last)))
        if final != truth:
            rep.fail(f"'{sol.strategy}' son adım {final}, doğru cevap {truth}")
    except (UnsafeExpression, ValueError, KeyError) as exc:
        rep.fail(f"'{sol.strategy}' son adım değerlendirilemedi: {exc}")


def verify_item(item: Item) -> VerifyReport:
    rep = VerifyReport()
    try:
        truth = _true_value(item)
    except (UnsafeExpression, ValueError) as exc:
        rep.fail(f"cevap yeniden hesaplanamadı: {exc}")
        return rep

    if not 0 <= item.answer_index < len(item.options):
        rep.fail("cevap anahtarı şık aralığı dışında")
        return rep
    if item.correct.value != truth:
        rep.fail(f"anahtar yanlış: şık {item.correct.value}, hesap {truth}")

    values = [o.value for o in item.options]
    if len(set(values)) != len(values):
        rep.fail("yinelenen şık değerleri")
    texts = [o.text for o in item.options]
    if len(set(texts)) != len(texts):
        rep.fail("yinelenen şık metinleri")

    hits = _exactly_one_option_satisfies(item)
    if hits != [item.answer_index]:
        rep.fail(f"tek doğru şık sağlanmıyor (Z3 sağlayan şıklar: {hits})")

    for i, opt in enumerate(item.options):
        if i == item.answer_index:
            continue
        if opt.misconception is None:
            rep.fail(f"çeldirici {i} bir yanılgıya bağlı değil")
            continue
        rule = REGISTRY.get(opt.misconception)
        if rule is None:
            rep.fail(f"bilinmeyen yanılgı: {opt.misconception}")
            continue
        produced = rule.apply(item.params)
        if produced is None or produced != opt.value:
            rep.fail(f"çeldirici {i} yanılgı kuralından üretilmemiş ({opt.misconception})")
        if opt.value == truth:
            rep.fail(f"çeldirici {i} doğru cevaba eşit")

    if len(item.solutions) < 2:
        rep.fail("en az iki çözüm stratejisi gerekli")
    for sol in item.solutions:
        _check_solution(sol, truth, rep)
    return rep
