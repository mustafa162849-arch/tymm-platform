"""Program grafı içe/dışa aktarma (JSON). Resmî metin uzman tarafından bu biçimde hazırlanıp yüklenir.

Biçim:
  {"source_document": "...", "effective_date": "YYYY-MM-DD",
   "nodes": [{"id", "kind", "name", "grade", "source_ref"}],
   "edges": [{"src", "dst", "kind", "weight"}]}

Doğrulama ilk hatada durmaz: tüm hatalar tek seferde listelenir (uzmanın tek turda düzeltmesi için).
"""
from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

from .graph import CurriculumGraph, Edge, EdgeKind, GraphError, Node, NodeKind
from .model import Item

GRADES = range(1, 13)
PLACEHOLDER_REFS = {"", "?", "-", "tbd", "todo"}


class CurriculumFormatError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class CurriculumDoc:
    graph: CurriculumGraph
    source_document: str
    effective_date: date


def parse(data: Mapping[str, Any]) -> CurriculumDoc:
    errs: list[str] = []
    src_doc = str(data.get("source_document", "")).strip()
    if not src_doc:
        errs.append("source_document zorunlu")
    try:
        eff = date.fromisoformat(str(data.get("effective_date", "")))
    except ValueError:
        eff = date(1970, 1, 1)
        errs.append("effective_date YYYY-MM-DD olmalı")
    nodes, edges = data.get("nodes"), data.get("edges", [])
    if not isinstance(nodes, list) or not nodes:
        raise CurriculumFormatError([*errs, "nodes boş olamaz"])
    if not isinstance(edges, list):
        raise CurriculumFormatError([*errs, "edges liste olmalı"])

    g = CurriculumGraph()
    for i, n in enumerate(nodes):
        where = f"nodes[{i}]"
        if not isinstance(n, dict):
            errs.append(f"{where}: nesne olmalı")
            continue
        nid = str(n.get("id", "")).strip()
        where = f"nodes[{i}] ({nid or '?'})"
        try:
            kind = NodeKind(str(n.get("kind")))
        except ValueError:
            errs.append(f"{where}: kind geçersiz ({n.get('kind')!r}); olası: {', '.join(k.value for k in NodeKind)}")
            continue
        grade = n.get("grade")
        if grade is not None and (not isinstance(grade, int) or isinstance(grade, bool) or grade not in GRADES):
            errs.append(f"{where}: grade 1-12 arası tam sayı olmalı")
            continue
        ref = str(n.get("source_ref", "")).strip()
        if ref.lower() in PLACEHOLDER_REFS:
            errs.append(f"{where}: source_ref zorunlu (resmî metindeki kazanım kodu/sayfa)")
            continue
        if not nid or not str(n.get("name", "")).strip():
            errs.append(f"{where}: id ve name zorunlu")
            continue
        try:
            g.add_node(Node(nid, kind, str(n["name"]).strip(), ref, grade))
        except GraphError as e:
            errs.append(f"{where}: {e}")
    for i, edge in enumerate(edges):
        where = f"edges[{i}]"
        if not isinstance(edge, dict):
            errs.append(f"{where}: nesne olmalı")
            continue
        try:
            w = edge.get("weight", 1.0)
            if isinstance(w, bool) or not isinstance(w, (int, float)):
                raise GraphError("weight sayı olmalı")
            g.add_edge(Edge(str(edge.get("src")), str(edge.get("dst")), EdgeKind(str(edge.get("kind"))), float(w)))
        except (GraphError, ValueError) as ex:
            errs.append(f"{where}: {ex}")
    if errs:
        raise CurriculumFormatError(errs)
    return CurriculumDoc(g, src_doc, eff)


def load(path: str | Path) -> CurriculumDoc:
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        raise CurriculumFormatError([f"dosya okunamadı: {e}"]) from e
    if not isinstance(data, dict):
        raise CurriculumFormatError(["kök nesne olmalı"])
    return parse(data)


def dump(doc: CurriculumDoc) -> dict[str, Any]:
    g = doc.graph
    return {
        "source_document": doc.source_document,
        "effective_date": doc.effective_date.isoformat(),
        "nodes": [{"id": n.id, "kind": n.kind.value, "name": n.name, "grade": n.grade, "source_ref": n.source_ref}
                  for n in g.nodes.values()],
        "edges": [{"src": e.src, "dst": e.dst, "kind": e.kind.value, "weight": e.weight} for e in g.edges],
    }


def coverage(graph: CurriculumGraph, items: Iterable[Item]) -> dict[str, list[str]]:
    """Yayınlanmış sorusu olan ve olmayan düğümler: içerik fabrikasının iş listesi."""
    have = {i.node_id for i in items}
    return {"soru_var": sorted(n for n in graph.nodes if n in have),
            "soru_yok": sorted(n for n in graph.nodes if n not in have)}
