"""TASLAK program grafı: 5-8. sınıf ve LGS kavramları ile önkoşul ilişkileri.

Resmî TYMM metninden alınmamıştır; kavram düzeyinde bir taslaktır ve uzman doğrulaması gerekir.
Resmî metin yüklendiğinde (TYMM_CURRICULUM_FILE, daha yeni yürürlük tarihli) bu graf geçersiz kalır.
"""
from __future__ import annotations

from datetime import date

from ..graph import CurriculumGraph, Edge, EdgeKind, Node, NodeKind
from .catalog import CONCEPTS

SOURCE_REF = "TASLAK-PROGRAM: kavram düzeyinde taslak; resmî TYMM metniyle doğrulanmadı (uzman doğrulaması gerekir)"
SOURCE_DOCUMENT = "TASLAK-PROGRAM (5-8. sınıf + LGS)"
EFFECTIVE_DATE = date(2026, 1, 2)      # örnek tohumdan (2026-01-01) yeni, herhangi bir resmî sürümden eski

# Şablonla üretilen (kavram kataloğu dışı) iki düğüm
EXTRA_NODES = [("frac_add_diff", "Paydaları farklı kesirleri toplama", 6),
               ("eq_two_step", "İki adımlı birinci dereceden denklem", 7)]

EDGES: list[tuple[str, str, float]] = [
    ("nat_order_ops", "int_ops", 0.6), ("frac_simplify", "frac_equiv", 0.8), ("frac_equiv", "frac_add_diff", 1.0),
    ("frac_same_den", "frac_add_diff", 0.9), ("frac_of_number", "frac_mul", 0.7), ("frac_mul", "frac_div", 0.9),
    ("decimal_add", "decimal_mul", 0.7), ("perimeter_rect", "area_rect", 0.5), ("area_rect", "area_triangle", 0.7),
    ("int_ops", "eq_one_step", 0.8), ("eq_one_step", "eq_two_step", 1.0), ("frac_add_diff", "eq_two_step", 0.2),
    ("frac_simplify", "ratio_simple", 0.8), ("ratio_simple", "percent_of", 0.6), ("frac_of_number", "percent_of", 0.5),
    ("int_ops", "avg", 0.5), ("int_ops", "int_mul_div", 0.8), ("frac_add_diff", "rational_ops", 0.8),
    ("int_ops", "rational_ops", 0.5), ("int_ops", "exponent_eval", 0.6), ("percent_of", "percent_change", 0.9),
    ("ratio_simple", "proportion_direct", 0.8), ("proportion_direct", "proportion_inverse", 0.6),
    ("eq_two_step", "eq_both_sides", 0.9), ("int_mul_div", "subst_value", 0.6), ("eq_one_step", "subst_value", 0.5),
    ("perimeter_rect", "circle_circ", 0.5), ("circle_circ", "circle_area", 0.6), ("eq_one_step", "angle_sum_triangle", 0.5),
    ("int_ops", "pattern_nth", 0.5), ("exponent_eval", "exp_laws", 0.9), ("exponent_eval", "sqrt_eval", 0.8),
    ("sqrt_eval", "pythagoras", 0.9), ("area_triangle", "pythagoras", 0.4), ("frac_simplify", "prob_simple", 0.6),
    ("subst_value", "linear_slope", 0.5), ("exponent_eval", "identity_eval", 0.6), ("subst_value", "identity_eval", 0.5),
    ("area_rect", "volume_prism", 0.8), ("eq_two_step", "inequality", 0.9), ("eq_two_step", "lgs_age", 0.8),
    ("proportion_direct", "lgs_speed", 0.5), ("percent_change", "lgs_discount2", 0.9),
    ("proportion_inverse", "lgs_work", 0.8), ("ratio_simple", "lgs_share", 0.7),
]


def program_graph() -> CurriculumGraph:
    g = CurriculumGraph()
    for c in CONCEPTS:
        g.add_node(Node(c.node, NodeKind.KAVRAM, c.name, SOURCE_REF, c.grade))
    for nid, name, grade in EXTRA_NODES:
        g.add_node(Node(nid, NodeKind.KAVRAM, name, SOURCE_REF, grade))
    for src, dst, w in EDGES:
        g.add_edge(Edge(src, dst, EdgeKind.ONKOSUL, w))
    return g
