import dataclasses
import random
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tymm import diagnostic as dx
from tymm.api import create_app
from tymm.graph import CurriculumGraph, Edge, EdgeKind, Node, NodeKind
from tymm.items import TEMPLATES

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
KEY = {"X-Editor-Key": "k"}


def items_for(node, n, template="eq_two_step"):
    rng = random.Random(7)
    out, seen = [], set()
    while len(out) < n:
        it = TEMPLATES[template](rng, "none")
        if it.id in seen:
            continue
        seen.add(it.id)
        out.append(dataclasses.replace(it, id=f"{node}-{it.id}", node_id=node))
    return out


def answer(s, graph, published, correct):
    item = dx.select_next(s, published, NOW)
    if item is None:
        return None
    idx = item.answer_index if correct else (item.answer_index + 1) % len(item.options)
    dx.record(s, graph, item, idx, 1000, NOW)
    return item


def test_scope_orders_by_prerequisite_centrality(graph):
    assert dx.plan_scope(graph, 6)[0] == "int_ops"
    assert dx.plan_scope(graph, 7) == ["eq_one_step", "eq_two_step"]


def test_know_after_consistent_correct_and_no_learning_during_test(graph):
    pub = items_for("eq_two_step", 6) + items_for("eq_one_step", 6)
    s = dx.start("d", "l", 7, graph, NOW)
    while answer(s, graph, pub, True):
        pass
    assert s.status == "tamamlandi"
    assert s.nodes["eq_one_step"].status == s.nodes["eq_two_step"].status == "biliyor"
    assert s.nodes["eq_one_step"].n == 3           # 2 doğru yetmez (p=0,76), 3. doğruda > 0,85
    assert len({a.item_id for a in s.answers}) == len(s.answers)   # madde tekrar sunulmaz


def test_dont_know_backtracks_to_prerequisite(graph):
    pub = items_for("eq_one_step", 4) + items_for("int_ops", 4) + items_for("eq_two_step", 4)
    s = dx.start("d", "l", 7, graph, NOW)
    answer(s, graph, pub, False)
    answer(s, graph, pub, False)
    assert s.nodes["eq_one_step"].status == "bilmiyor"
    assert s.queue[0] == "int_ops"                  # önkoşul öne alındı (ağırlık 0,8)
    nxt = dx.select_next(s, pub, NOW)
    assert nxt is not None and nxt.node_id == "int_ops"
    assert dx.mastery_writes(s) == {}               # bitmeden ustalık yazılmaz


def test_undecided_after_four_and_unmeasurable_without_items(graph):
    pub = items_for("eq_two_step", 6)
    s = dx.start("d", "l", 7, graph, NOW)
    for ok in (True, True, False, True):
        answer(s, graph, pub, ok)
    assert dx.select_next(s, pub, NOW) is None
    assert s.nodes["eq_one_step"].status == "olculemedi"
    assert s.nodes["eq_two_step"].status == "kararli_degil" and s.status == "tamamlandi"
    assert set(dx.mastery_writes(s)) == {"eq_two_step"}


def test_limits_pause_and_guards(graph, monkeypatch):
    pub = items_for("eq_two_step", 6) + items_for("eq_one_step", 6)
    s = dx.start("d", "l", 7, graph, NOW)
    item = dx.select_next(s, pub, NOW)
    other = next(i for i in pub if i.id != item.id)
    with pytest.raises(dx.WrongItem):
        dx.record(s, graph, other, 0, 1, NOW)
    with pytest.raises(IndexError):
        dx.record(s, graph, item, 9, 1, NOW)
    dx.pause(s)
    assert s.status == "duraklatildi" and dx.select_next(s, pub, NOW).id == item.id   # aynı soruyla devam
    dx.record(s, graph, item, item.answer_index, dx.MAX_ACTIVE_MS, NOW)
    assert s.status == "devam"
    assert dx.select_next(s, pub, NOW) is None and s.status == "tamamlandi"          # süre sınırı
    with pytest.raises(dx.DiagnosticClosed):
        dx.record(s, graph, item, 0, 1, NOW)


def test_learning_path_respects_grade_drop():
    g = CurriculumGraph()
    for nid, grade in [("a", 4), ("b", 6), ("c", 9)]:
        g.add_node(Node(nid, NodeKind.KAVRAM, nid, "ref", grade))
    g.add_edge(Edge("a", "b", EdgeKind.ONKOSUL, 1.0))
    g.add_edge(Edge("b", "c", EdgeKind.ONKOSUL, 1.0))
    steps = dx.learning_path(g, {}, "c")
    assert [s.node_id for s in steps] == ["b", "c"]            # 'a' 5 sınıf geride: atlanır
    assert steps[0].message == "temeli sağlamlaştırıyoruz" and steps[-1].kind == "hedef"


def test_json_roundtrip(graph):
    pub = items_for("eq_two_step", 3)
    s = dx.start("d", "l", 7, graph, NOW)
    answer(s, graph, pub, False)
    back = dx.from_json("d", "l", s.status, s.started_at, s.active_ms, s.completed_at, dx.to_json(s))
    assert dx.to_json(back) == dx.to_json(s) and back.answers == s.answers


# ---------------- API (bellek + PostgreSQL) ----------------
@pytest.fixture()
def c(store):
    return TestClient(create_app(auth=False, clock=lambda: NOW, editor_key="k", store=store))


def publish(c, seed):
    iid = c.post("/editor/items", json={"template": "frac_add_diff", "seed": seed}, headers=KEY).json()["item_id"]
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "e", "stage": "editor", "decision": "onay"}, headers=KEY)
    c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY)
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": "alan_uzmani", "decision": "onay"},
           headers=KEY)
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=KEY).json()["state"] == "yayinda"
    return iid


def learner(c, grade=6, year=2000):
    return c.post("/learners", json={"name": "A", "grade": grade, "birth_year": year}).json()["id"]


def correct_index(c, lid, q):
    """Doğru şıkkı API'den öğrenmenin yolu yok: ayrı bir öğrenciyle çalışma modunda dene."""
    probe = learner(c)
    for i in range(len(q["options"])):
        if c.post(f"/learners/{probe}/attempts", json={"item_id": q["item_id"], "chosen_index": i,
                                                       "duration_ms": 1}).json()["correct"]:
            return i
    raise AssertionError


def test_api_diagnostic_flow(c):
    for seed in (1, 2, 3, 4):
        publish(c, seed)
    lid = learner(c)
    r = c.post(f"/learners/{lid}/diagnostics")
    assert r.status_code == 201 and r.json()["soru"]["item_id"].startswith("frac_add_diff")
    assert "answer" not in str(r.json()["soru"]).lower()
    did = r.json()["id"]
    assert c.post(f"/learners/{lid}/diagnostics").status_code == 409          # tek açık oturum
    q = r.json()["soru"]
    wrong = c.post(f"/learners/{lid}/diagnostics/{did}/answers",
                   json={"item_id": "baska", "chosen_index": 0, "duration_ms": 1})
    assert wrong.status_code == 409
    assert c.post(f"/learners/{lid}/diagnostics/{did}/pause").json()["durum"] == "duraklatildi"
    assert c.get(f"/learners/{lid}/diagnostics/{did}").json()["soru"]["item_id"] == q["item_id"]
    out = None
    while q:
        idx = correct_index(c, lid, q)
        out = c.post(f"/learners/{lid}/diagnostics/{did}/answers",
                     json={"item_id": q["item_id"], "chosen_index": idx, "duration_ms": 20000}).json()
        q = out["soru"]
    assert out["durum"] == "tamamlandi" and out["madde_sayisi"] == 3
    res = {x["dugum"]: x for x in out["sonuc"]}
    assert res["frac_add_diff"]["durum"] == "biliyor" and res["int_ops"]["durum"] == "olculemedi"
    assert c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"] == res["frac_add_diff"]["p"]
    assert c.post(f"/learners/{lid}/diagnostics/{did}/answers",
                  json={"item_id": "x", "chosen_index": 0, "duration_ms": 1}).status_code == 409
    assert c.post(f"/learners/{lid}/diagnostics").status_code == 201          # yeni oturum açılabilir


def test_api_dont_know_gives_misconception_profile_and_path(c):
    for seed in (1, 2, 3):
        publish(c, seed)
    lid = learner(c)
    r = c.post(f"/learners/{lid}/diagnostics").json()
    did, q, out = r["id"], r["soru"], None
    while q:
        idx = (correct_index(c, lid, q) + 1) % len(q["options"])
        out = c.post(f"/learners/{lid}/diagnostics/{did}/answers",
                     json={"item_id": q["item_id"], "chosen_index": idx, "duration_ms": 1}).json()
        q = out["soru"]
    res = {x["dugum"]: x for x in out["sonuc"]}
    assert res["frac_add_diff"]["durum"] == "bilmiyor"
    assert res["frac_add_diff"]["etiket"] == "burada yeni bir başlangıç yapacağız"
    assert sum(out["yanilgi_profili"].values()) == 2
    path = out["ogrenme_yolu"]["frac_add_diff"]
    assert [s["node_id"] for s in path][-1] == "frac_add_diff" and path[0]["kind"] == "temel"
    assert c.get(f"/learners/{lid}/learning-path", params={"target": "frac_add_diff"}).json()[-1]["kind"] == "hedef"
    assert c.get(f"/learners/{lid}/learning-path", params={"target": "yok"}).status_code == 422
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert any(t["tur"] == "hata_defteri" for t in plan["gorevler"])            # yanılgılar hata defterinde


def test_api_minor_needs_consent(c):
    kid = learner(c, year=2014)
    assert c.post(f"/learners/{kid}/diagnostics").status_code == 403
    assert c.get(f"/learners/{kid}/diagnostics/x").status_code == 403
