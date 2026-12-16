"""Program grafı: düğümler, kenarlar, doğrulama ve önkoşul geri izleme."""
from __future__ import annotations

from collections import defaultdict, deque
from dataclasses import dataclass, field
from enum import StrEnum


class GraphError(ValueError):
    """Program grafı kural ihlali."""


class NodeKind(StrEnum):
    SINIF = "sinif"
    TEMA = "tema"
    OGRENME_CIKTI = "ogrenme_cikti"
    SUREC = "surec_bileseni"
    KAVRAM = "kavram"
    ISLEM = "islem"
    BECERI = "beceri"


class EdgeKind(StrEnum):
    ONKOSUL = "onkosul"
    ICERIR = "icerir"
    SINIRLAR = "sinirlar"
    ILISKILI = "iliskili"


@dataclass(frozen=True)
class Node:
    id: str
    kind: NodeKind
    name: str
    source_ref: str
    grade: int | None = None


@dataclass(frozen=True)
class Edge:
    src: str
    dst: str
    kind: EdgeKind
    weight: float = 1.0


@dataclass
class CurriculumGraph:
    nodes: dict[str, Node] = field(default_factory=dict)
    edges: list[Edge] = field(default_factory=list)

    def add_node(self, node: Node) -> None:
        if node.id in self.nodes:
            raise GraphError(f"yinelenen düğüm: {node.id}")
        if not node.source_ref.strip():
            raise GraphError(f"kaynak referansı olmayan düğüm aktif olamaz: {node.id}")
        self.nodes[node.id] = node

    def add_edge(self, edge: Edge) -> None:
        if edge.src == edge.dst:
            raise GraphError(f"kendine kenar: {edge.src}")
        for n in (edge.src, edge.dst):
            if n not in self.nodes:
                raise GraphError(f"bilinmeyen düğüm: {n}")
        if not 0 < edge.weight <= 1:
            raise GraphError(f"ağırlık (0,1] aralığında olmalı: {edge.weight}")
        self.edges.append(edge)
        if edge.kind is EdgeKind.ONKOSUL and self._has_prereq_cycle():
            self.edges.pop()
            raise GraphError(f"önkoşul döngüsü: {edge.src} -> {edge.dst}")

    def _prereq_adj(self) -> dict[str, list[Edge]]:
        adj: dict[str, list[Edge]] = defaultdict(list)
        for e in self.edges:
            if e.kind is EdgeKind.ONKOSUL:
                adj[e.dst].append(e)  # dst, src'ye bağımlı: src önkoşuldur
        return adj

    def _has_prereq_cycle(self) -> bool:
        indeg = dict.fromkeys(self.nodes, 0)
        out: dict[str, list[str]] = defaultdict(list)
        for e in self.edges:
            if e.kind is EdgeKind.ONKOSUL:
                indeg[e.dst] += 1
                out[e.src].append(e.dst)
        q = deque(n for n, d in indeg.items() if d == 0)
        seen = 0
        while q:
            n = q.popleft()
            seen += 1
            for m in out[n]:
                indeg[m] -= 1
                if indeg[m] == 0:
                    q.append(m)
        return seen != len(self.nodes)

    def prerequisites(self, node_id: str, min_weight: float = 0.0) -> list[Edge]:
        """node_id'nin doğrudan önkoşul kenarları (src = önkoşul)."""
        if node_id not in self.nodes:
            raise GraphError(f"bilinmeyen düğüm: {node_id}")
        return [e for e in self._prereq_adj().get(node_id, []) if e.weight >= min_weight]

    def topological_order(self, subset: set[str]) -> list[str]:
        """subset içindeki düğümleri önkoşul sırasıyla (önkoşul önce) döndürür."""
        adj = self._prereq_adj()
        order: list[str] = []
        state: dict[str, int] = {}

        def visit(n: str) -> None:
            if state.get(n) == 2:
                return
            state[n] = 1
            for e in adj.get(n, []):
                if e.src in subset:
                    visit(e.src)
            state[n] = 2
            order.append(n)

        for n in sorted(subset):
            visit(n)
        return order


def remediation_plan(
    graph: CurriculumGraph,
    mastery: dict[str, float],
    target: str,
    *,
    threshold: float = 0.8,
    min_weight: float = 0.3,
    max_depth: int = 3,
    max_grade_drop: int | None = None,
) -> list[str]:
    """Hedef düğüm için, yeterince öğrenilmemiş önkoşulları önce olacak şekilde sıralar.

    Bilinmeyen (mastery'de olmayan) düğüm 0 sayılır. `max_depth` önkoşul zincirinde
    en fazla kaç seviye geriye gidileceğini sınırlar (öğrenciyi çok geriye atmamak için);
    `max_grade_drop` hedefin sınıfından en çok kaç sınıf aşağıdaki önkoşula inileceğini sınırlar.
    """
    if target not in graph.nodes:
        raise GraphError(f"bilinmeyen hedef: {target}")
    needed: set[str] = set()
    tg = graph.nodes[target].grade

    def too_far(n: str) -> bool:
        g = graph.nodes[n].grade
        return max_grade_drop is not None and tg is not None and g is not None and tg - g > max_grade_drop

    def walk(n: str, depth: int) -> None:
        if mastery.get(n, 0.0) >= threshold or n in needed:
            return
        needed.add(n)
        if depth >= max_depth:
            return
        for e in graph.prerequisites(n, min_weight):
            if not too_far(e.src):
                walk(e.src, depth + 1)

    walk(target, 0)
    return graph.topological_order(needed)
