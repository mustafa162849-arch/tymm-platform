"""Yanılgı kataloğu: her yanılgı, soruya kodla uygulanabilen bir hata kuralıdır."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction

Params = dict[str, Fraction]


@dataclass(frozen=True)
class Misconception:
    code: str
    concept_node: str
    description: str
    fn: Callable[[Params], Fraction | None]

    def apply(self, params: Params) -> Fraction | None:
        try:
            return self.fn(params)
        except ZeroDivisionError:
            return None


def _frac_add_parts(p: Params) -> Fraction | None:
    # (a/b)+(c/d) -> (a+c)/(b+d)
    return Fraction(int(p["a"] + p["c"]), int(p["b"] + p["d"]))


def _frac_add_multiply(p: Params) -> Fraction | None:
    # toplama yerine çarpma
    return Fraction(int(p["a"] * p["c"]), int(p["b"] * p["d"]))


def _frac_add_den_product_num_sum(p: Params) -> Fraction | None:
    # paydaları çarpıp payları doğrudan toplama
    return Fraction(int(p["a"] + p["c"]), int(p["b"] * p["d"]))


def _eq_sign(p: Params) -> Fraction | None:
    # a*x + b = c  ->  x = (c + b) / a
    return (p["c"] + p["b"]) / p["a"]


def _eq_order(p: Params) -> Fraction | None:
    # önce katsayıya bölüp sonra b'yi çıkarmayı unutma sırası: x = c/a - b
    return p["c"] / p["a"] - p["b"]


def _eq_ignore_coef(p: Params) -> Fraction | None:
    # x = c - b (katsayıyı yok sayma)
    return p["c"] - p["b"]


_ALL = [
    Misconception("M_FRAC_ADD_PARTS", "frac_add_diff", "Pay ile payı, payda ile paydayı ayrı ayrı toplar", _frac_add_parts),
    Misconception("M_FRAC_ADD_MULTIPLY", "frac_add_diff", "Kesirleri toplamak yerine çarpar", _frac_add_multiply),
    Misconception("M_FRAC_ADD_DEN_PRODUCT", "frac_add_diff", "Paydaları çarpar, payları doğrudan toplar", _frac_add_den_product_num_sum),
    Misconception("M_EQ_SIGN", "eq_two_step", "Sabit terimi karşı tarafa işaretini değiştirmeden taşır", _eq_sign),
    Misconception("M_EQ_ORDER", "eq_two_step", "İşlem sırasını karıştırır: c/a - b", _eq_order),
    Misconception("M_EQ_IGNORE_COEF", "eq_two_step", "Katsayıyı yok sayar: c - b", _eq_ignore_coef),
]
REGISTRY: dict[str, Misconception] = {m.code: m for m in _ALL}


def for_concept(concept_node: str) -> list[Misconception]:
    return [m for m in REGISTRY.values() if m.concept_node == concept_node]
