"""Taslak içerik kataloğu: doğrulama kapıları, determinizm, tohumlama ve ders uçları."""
import json
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.content import build as cb
from tymm.content.program import EDGES, EFFECTIVE_DATE, SOURCE_DOCUMENT, program_graph
from tymm.content.seeding import SEED_REVIEWER, catalog, lessons, seed_content
from tymm.mail import OutboxSender
from tymm.misconception import REGISTRY
from tymm.review import review_item
from tymm.seed import seed_rules
from tymm.store import InMemoryStore
from tymm.store.serde import item_from_json, report_from_json
from tymm.verify import verify_item
from tymm.video.script import parse_script

PW = "Guvenli-parola-42"


def test_catalog_file_is_up_to_date_and_deterministic():
    fresh = json.dumps(cb.build_catalog(), ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n"
    assert cb.DATA.read_text(encoding="utf-8") == fresh, "katalog.json eski: python -m tymm.content build"


def test_every_item_passes_gates_and_distractors_are_misconception_bound():
    g = program_graph()
    rules = seed_rules()
    per_node: dict[str, int] = {}
    ids: set[str] = set()
    stems: set[str] = set()
    for e in catalog()["sorular"]:
        it = item_from_json(e["item"])
        assert it.id not in ids and it.stem not in stems
        ids.add(it.id)
        stems.add(it.stem)
        per_node[it.node_id] = per_node.get(it.node_id, 0) + 1
        rep = verify_item(it)
        assert rep.ok, (it.id, rep.issues)
        assert review_item(it, g, rules.get(it.node_id)).decision != "yeniden_yaz", it.id
        assert report_from_json(e["report"]).decision != "yeniden_yaz"
        wrong = [o for i, o in enumerate(it.options) if i != it.answer_index]
        assert len(it.options) == 4 and all(o.misconception in REGISTRY for o in wrong)
        assert len({o.misconception for o in wrong}) == 3
        assert len(it.solutions) >= 2
    assert set(per_node) == set(g.nodes)             # grafın her düğümünde soru var
    assert min(per_node.values()) >= 8 and sum(per_node.values()) >= 300


def test_answer_positions_are_balanced():
    pos = [item_from_json(e["item"]).answer_index for e in catalog()["sorular"]]
    assert max(pos.count(i) for i in range(4)) / len(pos) < 0.4


def test_program_graph_is_a_valid_draft():
    g = program_graph()
    assert {n.grade for n in g.nodes.values()} == {5, 6, 7, 8}
    assert all(n.source_ref.startswith("TASLAK") for n in g.nodes.values())
    for src, dst, _ in EDGES:                        # önkoşul, sınıfı geriye götürmez
        assert g.nodes[src].grade <= g.nodes[dst].grade, (src, dst)
    assert EFFECTIVE_DATE.isoformat() > "2026-01-01" and "TASLAK" in SOURCE_DOCUMENT


def test_every_node_has_a_valid_lesson():
    g = program_graph()
    ls = lessons()
    assert set(ls) == set(g.nodes)
    for d in ls.values():
        s = parse_script(d, g)                       # SymPy denklik kapısı yeniden çalışır
        assert len(s.beats) >= 5 and any(b.equation for b in s.beats)


@pytest.fixture(params=["memory", pytest.param("pg", marks=pytest.mark.pg)])
def cstore(request):
    if request.param == "memory":
        yield InMemoryStore(program_graph())
        return
    from datetime import date

    import psycopg

    from conftest import ADMIN, _with_db
    from tymm.db.bootstrap import create_tenant, load_curriculum
    from tymm.db.migrate import grant_app_role, migrate
    from tymm.seed import seed_graph
    from tymm.store.postgres import PostgresStore

    if not ADMIN:
        pytest.skip("TYMM_PG_ADMIN_DSN yok")
    name = f"tymm_ct_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN, autocommit=True) as a:
        a.execute(f"CREATE DATABASE {name}")
        a.execute("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='tymm_app') THEN "
                  "CREATE ROLE tymm_app LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD 'tymm_app_test'; END IF; END $$")
    dsn = _with_db(ADMIN, name)
    migrate(dsn)
    grant_app_role(dsn, "tymm_app")
    load_curriculum(dsn, seed_graph(), source_document="ÖRNEK-SEED", effective_date=date(2026, 1, 1))
    load_curriculum(dsn, program_graph(), source_document=SOURCE_DOCUMENT, effective_date=EFFECTIVE_DATE)
    s = PostgresStore(_with_db(ADMIN, name, user="tymm_app", password="tymm_app_test"),
                      create_tenant(dsn, "t-icerik"), max_size=4)
    yield s
    s.close()
    with psycopg.connect(ADMIN, autocommit=True) as a:
        a.execute(f"DROP DATABASE {name} WITH (FORCE)")


def test_seed_publishes_everything_idempotently_with_marked_signature(cstore):
    total = len(catalog()["sorular"])
    assert seed_content(cstore) == total
    assert len(cstore.published_items()) == total
    assert seed_content(cstore) == 0                  # ikinci çalıştırma hiçbir şey eklemez
    rec = cstore.get_content(catalog()["sorular"][0]["item"]["id"])
    assert rec is not None and rec.state == "yayinda"
    assert {s.reviewer_id for s in rec.signatures} == {SEED_REVIEWER}      # insan imzası değil, açıkça işaretli
    assert all(a[2] == "sistem-tohum" for a in rec.audit if a[0] != a[1])


def test_student_sees_real_content_end_to_end(cstore):
    seed_content(cstore)
    app = create_app(store=cstore, editor_key="k", auth=True, auth_secret=b"s" * 32, mailer=OutboxSender(),
                     register_limit=1000, clock=lambda: datetime(2026, 3, 2, 12, tzinfo=UTC))
    c = TestClient(app)
    r = c.post("/auth/register", json={"role": "ogrenci", "email": "o@x.com", "password": PW, "name": "Ada",
                                       "grade": 6, "birth_year": 2000})
    assert r.status_code == 201, r.text
    h = {"Authorization": f"Bearer {r.json()['token']}"}
    lid = r.json()["hesap"]["id"]
    nodes = c.get("/curriculum/nodes").json()
    assert len(nodes) >= 40 and all(n["taslak"] and n["ders"] for n in nodes)
    ls = c.get("/lessons", headers=h).json()
    assert len(ls) == len(nodes)
    one = c.get(f"/lessons/{ls[0]['node_id']}", headers=h).json()
    assert one["beats"] and one["taslak"] is True
    assert c.get("/lessons/yok", headers=h).status_code == 404
    assert c.get("/lessons").status_code == 401
    seen = []
    for _ in range(4):                                # aynı soru art arda gelmez
        q = c.get(f"/learners/{lid}/next-item", headers=h).json()
        seen.append(q["item_id"])
        c.post(f"/learners/{lid}/attempts", headers=h, json={"item_id": q["item_id"], "chosen_index": 0,
                                                              "duration_ms": 4000})
    assert len(set(seen)) == 4
    plan = c.get(f"/learners/{lid}/plan/today", headers=h).json()
    grades = {n["id"]: n["sinif"] for n in nodes}
    assert plan["gorevler"] and all(grades[t["dugum"]] <= 6 for t in plan["gorevler"] if t["dugum"])
    d = c.post(f"/learners/{lid}/diagnostics", headers=h)
    assert d.status_code == 201 and d.json()["soru"] is not None
