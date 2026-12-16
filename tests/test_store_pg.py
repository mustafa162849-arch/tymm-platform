"""PostgreSQL deposuna özgü garantiler: kalıcılık, kiracı izolasyonu, eşzamanlılık, RLS koruması, göç kayması."""
import pathlib
import shutil
import threading
from datetime import UTC, datetime

import pytest

psycopg = pytest.importorskip("psycopg")
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.db.bootstrap import create_tenant
from tymm.db.migrate import MigrationError, discover, migrate
from tymm.learner import bkt
from tymm.store import ConsentRequired, Mastery
from tymm.store.postgres import PostgresStore, StoreConfigError

pytestmark = [pytest.mark.pg]
KEY = {"X-Editor-Key": "k"}
NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture()
def tenant(pg_db):
    return create_tenant(pg_db[0], "t")


def app(pg_db, tenant):
    return create_app(auth=False, clock=lambda: NOW, editor_key="k", store=PostgresStore(pg_db[1], tenant, max_size=8))


def publish(c):
    iid = c.post("/editor/items", json={"template": "frac_add_diff", "seed": 3}, headers=KEY).json()["item_id"]
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "ed", "stage": "editor", "decision": "onay"}, headers=KEY)
    c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY)
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "uz", "stage": "alan_uzmani", "decision": "onay"},
           headers=KEY)
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=KEY).json()["state"] == "yayinda"
    return iid


def test_state_survives_restart(pg_db, tenant):
    with TestClient(app(pg_db, tenant)) as c:
        iid = publish(c)
        lid = c.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000}).json()["id"]
        c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": 0, "duration_ms": 10})
        before = c.get(f"/learners/{lid}/mastery").json()
    with TestClient(app(pg_db, tenant)) as c2:            # yeni süreç, aynı veritabanı
        assert c2.get(f"/learners/{lid}/next-item").json()["item_id"] == iid
        assert c2.get(f"/learners/{lid}/mastery").json() == before


def test_audit_trail_written(pg_db, tenant):
    with TestClient(app(pg_db, tenant)) as c:
        publish(c)
    with psycopg.connect(pg_db[0]) as conn:
        acts = [r[0] for r in conn.execute(
            "SELECT after->>'state' FROM audit_log WHERE tenant_id = %s AND object_type = 'item' "
            "AND action = 'gecis' ORDER BY id", (tenant,))]
    assert acts == ["otomatik_dogrulandi", "yz_denetci_gecti", "editor_onayli", "yayinda"]


def test_tenants_cannot_see_each_other(pg_db, tenant):
    other = create_tenant(pg_db[0], "baska")
    with TestClient(app(pg_db, tenant)) as c1, TestClient(app(pg_db, other)) as c2:
        iid = publish(c1)
        lid = c1.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000}).json()["id"]
        assert c2.get(f"/learners/{lid}/mastery").status_code == 404
        lid2 = c2.post("/learners", json={"name": "B", "grade": 7, "birth_year": 2000}).json()["id"]
        assert c2.post(f"/learners/{lid2}/attempts",
                       json={"item_id": iid, "chosen_index": 0, "duration_ms": 1}).status_code == 404
        assert c2.post(f"/editor/items/{iid}/advance", json={"to": "arsiv"}, headers=KEY).status_code == 404


def test_concurrent_attempts_have_no_lost_updates(pg_db, tenant):
    store = PostgresStore(pg_db[1], tenant, max_size=8)
    c = TestClient(create_app(auth=False, clock=lambda: NOW, editor_key="k", store=store))
    iid = publish(c)
    item = store.get_content(iid)
    assert item is not None
    lid = c.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000}).json()["id"]
    n = 12

    def upd(m: Mastery, correct: bool) -> None:
        m.p = bkt.update(m.p, correct)
        m.last = NOW

    threads = [threading.Thread(target=store.record_attempt,
                                args=(lid, iid, item.item.answer_index, 5, NOW, upd)) for _ in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    expected = Mastery().p
    for _ in range(n):
        expected = bkt.update(expected, True)
    learner = store.get_learner(lid)
    assert learner is not None
    assert learner.mastery["frac_add_diff"].p == pytest.approx(expected, abs=1e-12)
    store.close()


def test_db_trigger_blocks_minor_even_if_status_tampered(pg_db, tenant):
    store = PostgresStore(pg_db[1], tenant, max_size=2)
    c = TestClient(create_app(auth=False, clock=lambda: NOW, editor_key="k", store=store))
    iid = publish(c)
    lid = c.post("/learners", json={"name": "K", "grade": 6, "birth_year": NOW.year - 12}).json()["id"]
    with psycopg.connect(pg_db[0]) as conn:          # uygulama katmanı atlatılmış gibi: durum elle 'aktif'
        conn.execute("UPDATE account SET status = 'aktif' WHERE id = %s", (lid,))
    with pytest.raises(ConsentRequired):
        store.record_attempt(lid, iid, 0, 1, NOW, lambda m, ok: None)
    store.close()


def test_superuser_connection_refused(pg_db, tenant):
    with pytest.raises(StoreConfigError, match="RLS"):
        PostgresStore(pg_db[0], tenant)


def test_unknown_tenant_and_bad_uuid_refused(pg_db):
    with pytest.raises(StoreConfigError):
        PostgresStore(pg_db[1], "00000000-0000-0000-0000-000000000000")
    with pytest.raises(StoreConfigError):
        PostgresStore(pg_db[1], "kiraci")


def test_app_role_cannot_rewrite_curriculum_or_audit(pg_db):
    with psycopg.connect(pg_db[1]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("UPDATE curriculum_node SET name = 'x'")
    with psycopg.connect(pg_db[1]) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM attempt")


def test_migrations_idempotent_and_drift_detected(pg_db, tmp_path):
    assert migrate(pg_db[0]) == []
    src = discover()[0].path.parent
    copy = pathlib.Path(shutil.copytree(src, tmp_path / "m"))
    (copy / "001_core.sql").write_text((copy / "001_core.sql").read_text() + "\n-- değişti\n")
    with pytest.raises(MigrationError, match="değiştirilmiş"):
        migrate(pg_db[0], copy)


def test_feynman_concurrent_turns_bonus_applied_once(pg_db, tenant):
    from tymm.feynman import RuleEvaluator, SessionClosed, opening, respond

    store = PostgresStore(pg_db[1], tenant, max_size=8)
    lid = store.create_learner("A", 7, 2000, True, NOW).id
    with psycopg.connect(pg_db[0]) as conn:
        conn.execute("INSERT INTO mastery_state(tenant_id, learner_id, node_id, p_known) "
                     "SELECT %s, %s, id, 0.9 FROM curriculum_node WHERE code = 'frac_add_diff' "
                     "ORDER BY id LIMIT 1", (tenant, lid))
    s = store.create_feynman(lid, "frac_add_diff", opening("frac_add_diff"), NOW)
    good = ("Paydaları farklı iki kesri toplamak için önce ortak payda buluruz. Her kesri genişletiriz, yani pay ve "
            "paydayı aynı sayıyla çarparız. Bu bir denk kesir olur. Paydalar eşit olunca payları toplarız, payda "
            "aynı kalır. Örneğin 1/2 + 1/3 = 5/6 olur.")
    results: list[str] = []

    def turn() -> None:
        try:
            store.mutate_feynman(lid, s.id, lambda x, m: respond(x, good, 1, NOW, RuleEvaluator(), m))
            results.append("ok")
        except SessionClosed:
            results.append("kapali")

    threads = [threading.Thread(target=turn) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["kapali"] * 5 + ["ok"]
    learner = store.get_learner(lid)
    assert learner is not None
    assert learner.mastery["frac_add_diff"].p == pytest.approx(0.9 + 0.1 * 0.15)
    other = create_tenant(pg_db[0], "baska")
    spy = PostgresStore(pg_db[1], other, max_size=1)
    assert spy.get_feynman(lid, s.id) is None and spy.list_feynman(lid) == []
    spy.close()
    store.close()


def test_diagnostic_double_submit_records_one_attempt(pg_db, tenant):
    from tymm import diagnostic as dx

    store = PostgresStore(pg_db[1], tenant, max_size=8)
    c = TestClient(create_app(auth=False, clock=lambda: NOW, editor_key="k", store=store))
    iid = publish(c)
    lid = store.create_learner("A", 6, 2000, True, NOW).id
    pub = store.published_items()

    def make(did: str, grade: int) -> dx.DiagnosticSession:
        d = dx.start(did, lid, grade, store.graph, NOW)
        dx.select_next(d, pub, NOW)
        return d

    d = store.create_diagnostic(lid, make)
    assert d.pending_item == iid
    item = pub[0]
    results: list[str] = []

    def submit() -> None:
        try:
            store.mutate_diagnostic(lid, d.id, lambda s: dx.record(s, store.graph, item, 0, 5, NOW))
            results.append("ok")
        except dx.WrongItem:
            results.append("tekrar")

    threads = [threading.Thread(target=submit) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["ok"] + ["tekrar"] * 4
    with psycopg.connect(pg_db[0]) as conn:
        n = conn.execute("SELECT count(*) FROM attempt WHERE learner_id = %s AND context = 'tani'", (lid,)).fetchone()
    assert n is not None and n[0] == 1
    store.close()


def test_sos_concurrent_escalations_one_tutor_one_assignment(pg_db, tenant):
    store = PostgresStore(pg_db[1], tenant, max_size=10)
    c = TestClient(create_app(auth=False, clock=lambda: NOW, editor_key="k", store=store))
    tid = c.post("/tutors", json={"name": "Hoca"}, headers=KEY).json()["id"]
    c.post(f"/tutors/{tid}/presence", json={"online": True}, headers=KEY)
    pairs = []
    for _ in range(6):
        lid = c.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000}).json()["id"]
        pairs.append((lid, c.post(f"/learners/{lid}/sos", json={"text": "3x+4=19"}).json()["id"]))
    threads = [threading.Thread(target=lambda p=p: c.post(f"/learners/{p[0]}/sos/{p[1]}/escalate")) for p in pairs]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    states = [c.get(f"/learners/{lid}/sos/{sid}").json()["durum"] for lid, sid in pairs]
    assert states.count("ogretmende") == 1 and states.count("kuyrukta") == 5
    with psycopg.connect(pg_db[0]) as conn:
        n = conn.execute("SELECT count(*) FROM sos_session WHERE tenant_id = %s AND status = 'ogretmende'",
                         (tenant,)).fetchone()
    assert n is not None and n[0] == 1
    store.close()
