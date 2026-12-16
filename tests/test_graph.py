import pytest

from tymm.graph import CurriculumGraph, Edge, EdgeKind, GraphError, Node, NodeKind, remediation_plan


def _g(*ids: str) -> CurriculumGraph:
    g = CurriculumGraph()
    for i in ids:
        g.add_node(Node(i, NodeKind.KAVRAM, i, "ref", 6))
    return g


def test_source_ref_required():
    with pytest.raises(GraphError):
        CurriculumGraph().add_node(Node("a", NodeKind.KAVRAM, "a", "  ", 6))


def test_duplicate_and_unknown_and_self_edge():
    g = _g("a", "b")
    with pytest.raises(GraphError):
        g.add_node(Node("a", NodeKind.KAVRAM, "a", "r"))
    with pytest.raises(GraphError):
        g.add_edge(Edge("a", "zzz", EdgeKind.ONKOSUL))
    with pytest.raises(GraphError):
        g.add_edge(Edge("a", "a", EdgeKind.ONKOSUL))
    with pytest.raises(GraphError):
        g.add_edge(Edge("a", "b", EdgeKind.ONKOSUL, 0.0))


def test_prereq_cycle_rejected_and_edge_not_kept():
    g = _g("a", "b", "c")
    g.add_edge(Edge("a", "b", EdgeKind.ONKOSUL))
    g.add_edge(Edge("b", "c", EdgeKind.ONKOSUL))
    with pytest.raises(GraphError):
        g.add_edge(Edge("c", "a", EdgeKind.ONKOSUL))
    assert len(g.edges) == 2
    g.add_edge(Edge("c", "a", EdgeKind.ILISKILI))  # onkosul olmayan kenar döngü sayılmaz


def test_remediation_orders_prereqs_first(graph):
    plan = remediation_plan(graph, {}, "eq_two_step")
    assert plan.index("int_ops") < plan.index("eq_one_step") < plan.index("eq_two_step")


def test_remediation_skips_mastered_and_low_weight(graph):
    plan = remediation_plan(graph, {"eq_one_step": 0.9, "int_ops": 0.9}, "eq_two_step")
    assert plan == ["eq_two_step"]  # frac_add_diff -> eq_two_step ağırlığı 0.2 < 0.3, atlanır
    assert "frac_add_diff" not in plan


def test_remediation_depth_limit():
    g = _g("n0", "n1", "n2", "n3", "n4", "n5")
    for i in range(5):
        g.add_edge(Edge(f"n{i}", f"n{i + 1}", EdgeKind.ONKOSUL))
    plan = remediation_plan(g, {}, "n5", max_depth=2)
    assert plan == ["n3", "n4", "n5"]


def test_remediation_unknown_target(graph):
    with pytest.raises(GraphError):
        remediation_plan(graph, {}, "yok")
