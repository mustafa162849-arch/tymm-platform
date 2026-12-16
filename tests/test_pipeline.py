import random
from fractions import Fraction

import pytest

from tymm.boundary import BoundaryRule, NumberSet, check_boundary
from tymm.context_test import context_deletion_test
from tymm.items import TEMPLATES
from tymm.pipeline import GenerationFailed, Signature, TransitionError, generate
from tymm.review import review_item, review_set


def test_boundary_checks():
    rule = BoundaryRule("n", NumberSet.TAM_SAYI, max_abs_value=10, allowed_ops=frozenset({"+"}),
                        forbidden_concepts={"yüzde": ("yüzde", "%")})
    v = check_boundary(rule, text="Yüzde 5 indirim", params={"a": Fraction(1, 2), "b": Fraction(50)}, ops_used={"+", "*"})
    kinds = {x.rule for x in v}
    assert kinds == {"sayi_kumesi", "deger_araligi", "islem", "yasak_kavram"}
    assert check_boundary(rule, text="x", params={"a": Fraction(3)}, ops_used={"+"}) == []


def test_turkish_case_folding_in_forbidden_concepts():
    rule = BoundaryRule("n", NumberSet.KESIR, forbidden_concepts={"ondalık": ("ondalık",)})
    assert check_boundary(rule, text="ONDALIK gösterim", params={}, ops_used=set())


def test_generate_and_publish_flow(graph, rules):
    rec = generate("frac_add_diff", graph, rules["frac_add_diff"], seed=7)
    assert rec.state == "yz_denetci_gecti" and rec.report.decision == "kabul"
    with pytest.raises(TransitionError, match="editör"):
        rec.advance("editor_onayli")
    rec.sign(Signature("ed1", "editor", "onay"))
    rec.advance("editor_onayli")
    with pytest.raises(TransitionError, match="alan uzmanı"):
        rec.advance("yayinda")
    rec.sign(Signature("uz1", "alan_uzmani", "red"))   # red, onay sayılmaz
    with pytest.raises(TransitionError):
        rec.advance("yayinda")
    rec.sign(Signature("uz1", "alan_uzmani", "onay"))
    rec.advance("yayinda")
    assert rec.state == "yayinda"
    assert [a[1] for a in rec.audit if a[0] != a[1]] == [
        "otomatik_dogrulandi", "yz_denetci_gecti", "editor_onayli", "yayinda"]


def test_invalid_transition_and_stage(graph, rules):
    rec = generate("eq_two_step", graph, rules["eq_two_step"], seed=1)
    with pytest.raises(TransitionError):
        rec.advance("yayinda")
    with pytest.raises(TransitionError):
        rec.sign(Signature("x", "stajyer", "onay"))


def test_functional_context_passes_costume_rejected(graph, rules):
    ok = generate("frac_add_diff", graph, rules["frac_add_diff"], seed=3, context="functional")
    assert ok.item.context_mode == "functional"
    assert context_deletion_test(ok.item).functional
    with pytest.raises(GenerationFailed) as exc:
        generate("frac_add_diff", graph, rules["frac_add_diff"], seed=3, context="costume")
    assert any("giydirilmiş" in f for a in exc.value.attempts[-1].axes for f in a.findings)


def test_boundary_violation_blocks_review(graph, rules):
    item = TEMPLATES["frac_add_diff"](random.Random(5))
    item.stem += " Sonucu ondalık gösterimle yaz."
    rep = review_item(item, graph, rules["frac_add_diff"])
    assert rep.decision == "yeniden_yaz" and rep.axis("kavram_siniri").hard


def test_grade_ceiling(graph, rules):
    item = TEMPLATES["eq_two_step"](random.Random(5))   # 7. sınıf
    assert review_item(item, graph, rules["eq_two_step"], learner_grade=6).axis("programa_uygunluk").hard
    assert not review_item(item, graph, rules["eq_two_step"], learner_grade=7).axis("programa_uygunluk").hard


def test_missing_rule_lowers_confidence(graph):
    item = TEMPLATES["eq_two_step"](random.Random(5))
    rep = review_item(item, graph, None)
    assert rep.axis("kavram_siniri").score == 0.5 and rep.confidence < 0.9


def test_set_integrity():
    items = [TEMPLATES["eq_two_step"](random.Random(s)) for s in range(10)]
    for i in items:
        i.answer_index = 0
    assert not review_set(items).ok
    assert not review_set([items[0], items[0]]).ok
    assert not review_set([]).ok
    pool = {}
    for sd in range(300):
        it = TEMPLATES["eq_two_step"](random.Random(sd))
        pool.setdefault(it.stem, it)
    varied = list(pool.values())[:40]
    assert len(varied) == 40 and review_set(varied).ok
