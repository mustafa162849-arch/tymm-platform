"""ÖRNEK program grafı (tohum). Resmî TYMM metninden alınmamıştır; uzman doğrulaması gerekir.

Gerçek yükleme `CurriculumGraph.add_node` ile aynı kuralları (kaynak referansı zorunlu,
önkoşul döngüsü yok) uygular.
"""
from __future__ import annotations

from .boundary import BoundaryRule, NumberSet
from .graph import CurriculumGraph, Edge, EdgeKind, Node, NodeKind

SEED_REF = "ÖRNEK-SEED: resmî program metninden alınmadı; uzman doğrulaması gerekir"


def seed_graph() -> CurriculumGraph:
    g = CurriculumGraph()
    for nid, name, grade in [
        ("int_ops", "Tam sayılarla dört işlem", 6),
        ("frac_equiv", "Denk kesirler ve sadeleştirme", 6),
        ("frac_same_den", "Paydaları aynı kesirleri toplama", 6),
        ("frac_add_diff", "Paydaları farklı kesirleri toplama", 6),
        ("eq_one_step", "Tek adımlı denklem", 7),
        ("eq_two_step", "İki adımlı birinci dereceden denklem", 7),
    ]:
        g.add_node(Node(nid, NodeKind.KAVRAM, name, SEED_REF, grade))
    for src, dst, w in [
        ("int_ops", "frac_equiv", 0.6),
        ("frac_equiv", "frac_add_diff", 1.0),
        ("frac_same_den", "frac_add_diff", 0.9),
        ("int_ops", "eq_one_step", 0.8),
        ("eq_one_step", "eq_two_step", 1.0),
        ("frac_add_diff", "eq_two_step", 0.2),
    ]:
        g.add_edge(Edge(src, dst, EdgeKind.ONKOSUL, w))
    return g


def seed_rules() -> dict[str, BoundaryRule]:
    return {
        "frac_add_diff": BoundaryRule(
            "frac_add_diff", NumberSet.KESIR, max_abs_value=60,
            allowed_ops=frozenset({"+", "-", "*", "/"}),
            forbidden_concepts={
                "ondalık gösterim": ("ondalık", "virgül"),
                "negatif sayı": ("negatif", "eksi"),
                "yüzde": ("yüzde", "%"),
            },
        ),
        "eq_two_step": BoundaryRule(
            "eq_two_step", NumberSet.TAM_SAYI, max_abs_value=200,
            allowed_ops=frozenset({"+", "-", "*", "/"}),
            forbidden_concepts={
                "ikinci dereceden denklem": ("ikinci dereceden", "x²", "x^2"),
                "eşitsizlik": ("eşitsizlik",),
            },
        ),
    }
