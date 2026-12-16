import copy
import random
from fractions import Fraction

import pytest

from tymm.items import TEMPLATES, fmt
from tymm.model import Option, Solution, Step
from tymm.verify import UnsafeExpression, safe_parse, steps_equivalent, verify_item


@pytest.mark.parametrize("name", ["frac_add_diff", "eq_two_step"])
def test_generated_items_always_verify(name):
    """200 tohum: üretilen her soru doğrulama kapısından geçmeli."""
    for seed in range(200):
        item = TEMPLATES[name](random.Random(seed))
        rep = verify_item(item)
        assert rep.ok, (seed, rep.issues)
        assert len(item.options) == 4
        assert len({o.misconception for o in item.options if o.misconception}) == 3


def test_wrong_key_detected():
    item = TEMPLATES["frac_add_diff"](random.Random(1))
    item.answer_index = (item.answer_index + 1) % 4
    rep = verify_item(item)
    assert not rep.ok
    assert any("anahtar yanlış" in m or "tek doğru" in m for m in rep.issues)


def test_tampered_step_detected():
    item = TEMPLATES["frac_add_diff"](random.Random(2))
    sol = item.solutions[0]
    bad = Step(sol.steps[1].text, sol.steps[1].before, "1/2", sol.steps[1].component)
    item.solutions[0] = Solution(sol.strategy, (sol.steps[0], bad, sol.steps[2]))
    rep = verify_item(item)
    assert not rep.ok and any("denk değil" in m for m in rep.issues)


def test_distractor_not_from_misconception_detected():
    item = TEMPLATES["eq_two_step"](random.Random(3))
    i = next(k for k, o in enumerate(item.options) if k != item.answer_index)
    item.options[i] = Option("999", Fraction(999), item.options[i].misconception)
    rep = verify_item(item)
    assert not rep.ok and any("yanılgı kuralından üretilmemiş" in m for m in rep.issues)


def test_duplicate_option_detected():
    item = TEMPLATES["eq_two_step"](random.Random(4))
    other = next(k for k in range(4) if k != item.answer_index)
    item.options[other] = copy.copy(item.correct)
    rep = verify_item(item)
    assert not rep.ok


def test_single_solution_rejected():
    item = TEMPLATES["eq_two_step"](random.Random(5))
    item.solutions = item.solutions[:1]
    assert any("iki çözüm" in m for m in verify_item(item).issues)


@pytest.mark.parametrize("bad", ["__import__('os').system('id')", "x.__class__", "2**100000", "2^100000", "2^3^4^5", "9999999999+1", "2^x", "abc", "1/0" + "+1" * 300, "x=1"])
def test_safe_parse_rejects_unsafe(bad):
    with pytest.raises(UnsafeExpression):
        safe_parse(bad)


def test_safe_parse_accepts_normal_and_small_power():
    assert safe_parse("2^3+1") == 9
    assert safe_parse("3/4+1/6") == safe_parse("11/12")


def test_steps_equivalent_equations_and_exprs():
    assert steps_equivalent("3*x+2=11", "3*x=9")
    assert steps_equivalent("3*x=9", "x=3")
    assert not steps_equivalent("3*x+2=11", "x=4")
    assert steps_equivalent("1/2+1/3", "5/6")
    assert not steps_equivalent("1/2+1/3", "2/5")


def test_fmt():
    assert fmt(Fraction(6, 3)) == "2" and fmt(Fraction(5, 6)) == "5/6"


def test_z3_finds_every_option_satisfying_constraint():
    """Z3 kapısı, SymPy yolundan bağımsız olarak, kısıtı sağlayan tüm şıkları bulur."""
    from tymm.verify import _exactly_one_option_satisfies

    item = TEMPLATES["eq_two_step"](random.Random(1))
    item.answer_expr = "x^2=4"                         # iki kök: 2 ve -2
    item.options = [Option("2", Fraction(2)), Option("-2", Fraction(-2)), Option("3", Fraction(3)), Option("5", Fraction(5))]
    assert _exactly_one_option_satisfies(item) == [0, 1]
    item.kind = "equation"
    rep = verify_item(item)
    assert not rep.ok and any("tek çözümü yok" in m for m in rep.issues)   # SymPy yolu da reddeder


def test_z3_compute_kind_matches_only_true_value():
    from tymm.verify import _exactly_one_option_satisfies

    item = TEMPLATES["frac_add_diff"](random.Random(2))
    assert _exactly_one_option_satisfies(item) == [item.answer_index]
