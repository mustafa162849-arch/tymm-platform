"""SOS problem çözümleme: metinden program düğümü, Sokratik ipuçları, öğrenci adımı denetimi.

Kural: ipucu cevabı vermez. Her ipucunun önerdiği ara adım SymPy ile özgün probleme denk olduğu doğrulanır ve
cevap değeri ipucu metninde (problemde/ara adımda zaten görünmüyorsa) geçemez. İkisinden biri tutmazsa ipucu
üretilmez, öğrenci öğretmene yönlendirilir.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from ..misconception import REGISTRY
from ..verify import UnsafeExpression, solutions_of, steps_equivalent

MAX_HINTS = 3
Kind = Literal["eq_two_step", "frac_add_diff"]
_EQ = re.compile(r"(\d{1,4})\s*\*?\s*x\s*([+-])\s*(\d{1,4})\s*=\s*(-?\d{1,5})")
_FR = re.compile(r"(\d{1,4})\s*/\s*(\d{1,4})\s*\+\s*(\d{1,4})\s*/\s*(\d{1,4})")
_NUM = re.compile(r"-?\d+(?:/\d+)?")


@dataclass(frozen=True)
class Problem:
    node_id: Kind
    expr: str                         # SymPy biçimi: "3*x+4=19" veya "1/2+1/3"
    shown: str                        # öğrenciye gösterilen biçim
    params: dict[str, Fraction]
    answer: Fraction


@dataclass(frozen=True)
class Hint:
    level: int
    text: str
    step: str | None                  # ipucunun yönlendirdiği ara adım (doğrulanmış)


@dataclass(frozen=True)
class StepCheck:
    verdict: Literal["dogru_yonde", "cozuldu", "denk_degil", "okunamadi"]
    message: str
    misconception: str | None = None


def parse(text: str) -> Problem | None:
    t = text[:2000].replace("−", "-").replace("X", "x")
    if m := _EQ.search(t):
        a, sign, b, c = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
        if a == 0:
            return None
        bb = b if sign == "+" else -b
        return Problem("eq_two_step", f"{a}*x{sign}{b}={c}", f"{a}x {sign} {b} = {c}",
                       {"a": Fraction(a), "b": Fraction(bb), "c": Fraction(c)}, Fraction(c - bb, a))
    if m := _FR.search(t):
        a, b, c, d = (int(g) for g in m.groups())
        if 0 in (b, d):
            return None
        return Problem("frac_add_diff", f"{a}/{b}+{c}/{d}", f"{a}/{b} + {c}/{d}",
                       {k: Fraction(v) for k, v in zip("abcd", (a, b, c, d), strict=True)},
                       Fraction(a, b) + Fraction(c, d))
    return None


def _fmt(x: Fraction) -> str:
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


def given_numbers(text: str) -> set[str]:
    """Metinde görünen sayılar: kesirler hem bütün hem pay/payda olarak (verilen sayı söylemek sızıntı değildir)."""
    toks = set(_NUM.findall(text))
    return toks | set(re.findall(r"\d+", text))


def _leaks(text: str, p: Problem, allowed: set[str]) -> bool:
    ans = {_fmt(p.answer)}
    if p.answer.denominator != 1:
        ans.add(str(p.answer.numerator))      # 5/6 yerine yalnız "5" de cevabın parçasıdır
    shown = set(_NUM.findall(text))
    return bool((shown & ans) - allowed)


def hints(p: Problem) -> list[Hint]:
    """Seviye 1-3 ipuçları. Her biri doğrulanır; geçmeyen ipucu listeye girmez."""
    out: list[Hint] = []
    base = given_numbers(p.shown)
    if p.node_id == "eq_two_step":
        a, b, c = (int(p.params[k]) for k in "abc")
        rhs = c - b
        op = "çıkarırsak" if b > 0 else "eklersek"
        cand = [
            Hint(1, f"Ne veriliyor, ne isteniyor? Elimizde {p.shown} denklemi var ve x'i bulmamız isteniyor. "
                    "x'in yanında hangi işlemler var?", None),
            Hint(2, f"x'i yalnız bırakmak için önce {abs(b)} sayısından kurtulalım. Eşitliğin iki tarafından "
                    f"{abs(b)} {op} denklem nasıl görünür?", f"{a}*x={rhs}"),
            Hint(3, f"Şimdi {a}x = {rhs} oldu. x tek başına kalsın diye iki tarafı hangi sayıya bölmeliyiz?",
                 f"{a}*x={rhs}"),
        ]
        allowed = base | {str(rhs)}
    else:
        a, b, c, d = (int(p.params[k]) for k in "abcd")
        lcm = b * d // math.gcd(b, d)
        n1, n2 = a * lcm // b, c * lcm // d
        cand = [
            Hint(1, f"Ne veriliyor, ne isteniyor? {p.shown} toplamını tek bir kesir olarak bulmamız isteniyor. "
                    "Paydalar aynı mı?", None),
            Hint(2, f"Paydalar farklı. {b} ve {d} sayılarının ikisine de tam bölünen en küçük sayıyı bulup "
                    "kesirleri o paydaya genişletebilir misin?", f"{n1}/{lcm}+{n2}/{lcm}"),
            Hint(3, f"Ortak payda {lcm}. Kesirler {n1}/{lcm} ve {n2}/{lcm} oldu. Paydalar eşitken paylarla ne "
                    "yaparız, payda ne olur?", f"{n1}/{lcm}+{n2}/{lcm}"),
        ]
        allowed = base | {str(lcm), str(n1), str(n2), f"{n1}/{lcm}", f"{n2}/{lcm}"}
    for h in cand:
        if h.step is not None and not steps_equivalent(p.expr, h.step):
            continue
        if _leaks(h.text, p, allowed):
            continue
        out.append(h)
    return out


def _value(expr: str) -> set[Fraction]:
    if "=" in expr:
        return solutions_of(expr)
    from ..verify import safe_parse, to_fraction

    return {to_fraction(safe_parse(expr))}


def check_step(p: Problem, student: str) -> StepCheck:
    """Öğrencinin yazdığı adımın özgün probleme denk olup olmadığını denetler; yanlışsa yanılgıyı adlandırır."""
    s = re.sub(r"(\d)\s*x", r"\1*x", student[:200].replace("X", "x").replace("−", "-").replace(" ", ""))
    try:
        if p.node_id == "eq_two_step" and "=" not in s:
            return StepCheck("okunamadi", "Adımını denklem olarak yaz (örn. 3x = 15).")
        values = _value(s)
    except (UnsafeExpression, ValueError, TypeError, ArithmeticError):
        return StepCheck("okunamadi", "Bu adımı okuyamadım; yalnız sayı, x ve + - * / = kullan.")
    if values == {p.answer}:
        solved = re.fullmatch(r"x=-?\d+(/\d+)?", s) is not None or (p.node_id == "frac_add_diff"
                                                                   and re.fullmatch(r"-?\d+(/\d+)?", s) is not None)
        if solved:
            return StepCheck("cozuldu", "Bulduğun sonuç doğru! Şimdi çözümü kendi cümlelerinle yaz.")
        return StepCheck("dogru_yonde", "Bu adım doğru yönde; denklik korunuyor. Devam et.")
    for code, rule in REGISTRY.items():
        if rule.concept_node == p.node_id and values == {rule.apply(p.params)}:
            return StepCheck("denk_degil", f"Bu adım sonucu değiştiriyor. Sık yapılan bir hata: {rule.description}.",
                             code)
    return StepCheck("denk_degil", "Bu adım sonucu değiştiriyor; bir önceki adımına dönüp kontrol et.")
