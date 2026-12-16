"""Program grafını ve yanılgı kataloğunu veritabanına yükler (idempotent), kiracı oluşturur."""
from __future__ import annotations

import hashlib
import json
from datetime import date

import psycopg

from ..graph import CurriculumGraph
from ..misconception import REGISTRY


def graph_hash(graph: CurriculumGraph) -> str:
    doc = {"nodes": sorted([n.id, n.kind.value, n.name, n.source_ref, n.grade] for n in graph.nodes.values()),
           "edges": sorted([e.src, e.dst, e.kind.value, e.weight] for e in graph.edges)}
    return hashlib.sha256(json.dumps(doc, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def load_curriculum(dsn: str, graph: CurriculumGraph, *, source_document: str,
                    effective_date: date) -> str:
    """Graf zaten yüklüyse mevcut sürüm kimliğini döndürür; değilse yeni sürüm olarak yazar."""
    h = graph_hash(graph)
    with psycopg.connect(dsn) as conn, conn.transaction():
        row = conn.execute("SELECT id FROM curriculum_version WHERE content_hash = %s", (h,)).fetchone()
        if row is not None:
            return str(row[0])
        vid = conn.execute("INSERT INTO curriculum_version(source_document, effective_date, content_hash) "
                           "VALUES (%s, %s, %s) RETURNING id", (source_document, effective_date, h)).fetchone()
        assert vid is not None
        ids: dict[str, object] = {}
        for n in graph.nodes.values():
            r = conn.execute("INSERT INTO curriculum_node(version_id, code, kind, name, grade, source_ref) "
                             "VALUES (%s,%s,%s,%s,%s,%s) RETURNING id",
                             (vid[0], n.id, n.kind.value, n.name, n.grade, n.source_ref)).fetchone()
            assert r is not None
            ids[n.id] = r[0]
        for e in graph.edges:
            conn.execute("INSERT INTO curriculum_edge(from_id, to_id, kind, weight) VALUES (%s,%s,%s,%s)",
                         (ids[e.src], ids[e.dst], e.kind.value, e.weight))
        for m in REGISTRY.values():
            if m.concept_node not in ids:
                continue
            conn.execute(
                "INSERT INTO misconception(code, concept_node_id, description, rule_name) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (code) DO UPDATE SET concept_node_id = EXCLUDED.concept_node_id, "
                "description = EXCLUDED.description, rule_name = EXCLUDED.rule_name",
                (m.code, ids[m.concept_node], m.description, m.fn.__name__))
        return str(vid[0])


def create_tenant(dsn: str, name: str, plan: str = "pilot") -> str:
    with psycopg.connect(dsn) as conn, conn.transaction():
        r = conn.execute("INSERT INTO tenant(name, plan) VALUES (%s, %s) RETURNING id", (name, plan)).fetchone()
        assert r is not None
        return str(r[0])
