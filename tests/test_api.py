import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.seed import seed_graph
from tymm.store import InMemoryStore

KEY = {"X-Editor-Key": "k3y"}


class Clock:
    def __init__(self):
        self.now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture(params=["memory", pytest.param("pg", marks=pytest.mark.pg)])
def store(request):
    if request.param == "memory":
        yield InMemoryStore(seed_graph())
        return
    admin_dsn, app_dsn = request.getfixturevalue("pg_db")
    from tymm.db.bootstrap import create_tenant
    from tymm.store.postgres import PostgresStore

    s = PostgresStore(app_dsn, create_tenant(admin_dsn, f"t-{uuid.uuid4().hex[:6]}"), max_size=4)
    yield s
    s.close()


@pytest.fixture()
def env(store):
    clk = Clock()
    return TestClient(create_app(clock=clk, editor_key="k3y", store=store)), clk


def publish(c, template="frac_add_diff", seed=1, **kw):
    r = c.post("/editor/items", json={"template": template, "seed": seed, **kw}, headers=KEY)
    assert r.status_code == 201, r.text
    iid = r.json()["item_id"]
    for stage in ("editor", "alan_uzmani"):
        assert c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": stage, "decision": "onay"},
                      headers=KEY).status_code == 200
        if stage == "editor":
            assert c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY).status_code == 200
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=KEY).json()["state"] == "yayinda"
    return iid


def adult(c):
    r = c.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000})
    assert r.status_code == 201
    return r.json()["id"]


def test_editor_endpoints_require_key(env):
    c, _ = env
    assert c.post("/editor/items", json={"template": "frac_add_diff", "seed": 1}).status_code == 401
    assert c.post("/editor/items", json={"template": "frac_add_diff", "seed": 1},
                  headers={"X-Editor-Key": "yanlis"}).status_code == 401


def test_empty_server_key_never_authenticates(store):
    c = TestClient(create_app(editor_key="", store=store))
    assert c.post("/editor/items", json={"template": "frac_add_diff", "seed": 1}, headers={"X-Editor-Key": ""}).status_code == 401


def test_unpublished_item_not_served_and_publish_needs_signatures(env):
    c, _ = env
    r = c.post("/editor/items", json={"template": "eq_two_step", "seed": 1}, headers=KEY)
    iid = r.json()["item_id"]
    lid = adult(c)
    assert c.get(f"/learners/{lid}/next-item").status_code == 404
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=KEY).status_code == 409
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY).status_code == 409


def test_costume_context_rejected_with_findings(env):
    c, _ = env
    r = c.post("/editor/items", json={"template": "frac_add_diff", "seed": 1, "context": "costume"}, headers=KEY)
    assert r.status_code == 422
    assert any("giydirilmiş" in b for b in r.json()["detail"]["bulgular"])


def test_unknown_template_and_bad_context(env):
    c, _ = env
    assert c.post("/editor/items", json={"template": "yok", "seed": 1}, headers=KEY).status_code == 422
    assert c.post("/editor/items", json={"template": "eq_two_step", "seed": 1, "context": "x"}, headers=KEY).status_code == 422


def test_minor_blocked_until_guardian_approval(env):
    c, _ = env
    publish(c)
    r = c.post("/learners", json={"name": "K", "grade": 6, "birth_year": 2014})
    assert r.json()["status"] == "beklemede"
    lid = r.json()["id"]
    assert c.get(f"/learners/{lid}/next-item").status_code == 403
    assert c.post(f"/learners/{lid}/attempts", json={"item_id": "x", "chosen_index": 0, "duration_ms": 1}).status_code == 403
    c.post(f"/learners/{lid}/guardian-approval")
    assert c.get(f"/learners/{lid}/next-item").status_code == 200


def test_learning_loop(env):
    c, _ = env
    iid = publish(c)
    lid = adult(c)
    nxt = c.get(f"/learners/{lid}/next-item").json()
    assert nxt["item_id"] == iid and "answer" not in nxt and len(nxt["options"]) == 4

    # Doğru cevap bulunamadan hangi şık yanlış, API'den öğrenilemez: tüm şıkları dene.
    results = []
    for idx in range(4):
        r = c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": idx, "duration_ms": 5000}).json()
        results.append(r)
    assert sum(r["correct"] for r in results) == 1
    wrong = [r for r in results if not r["correct"]]
    assert all(r["misconception"].startswith("M_FRAC") for r in wrong)      # tanı yanılgıyı adlandırır
    assert "remediation" in wrong[0] and "frac_add_diff" in wrong[0]["remediation"]
    assert 0 <= c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"] <= 1


def test_attempt_validation(env):
    c, _ = env
    iid = publish(c)
    lid = adult(c)
    assert c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": 7, "duration_ms": 1}).status_code == 422
    assert c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": -1, "duration_ms": 1}).status_code == 422
    assert c.post(f"/learners/{lid}/attempts", json={"item_id": "yok", "chosen_index": 0, "duration_ms": 1}).status_code == 404
    assert c.get("/learners/yok/mastery").status_code == 404
    assert c.post("/learners", json={"name": "", "grade": 7, "birth_year": 2000}).status_code == 422


def test_plan_and_notifications_after_inactivity(env):
    c, clk = env
    iid = publish(c)
    lid = adult(c)
    for idx in range(4):
        c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": idx, "duration_ms": 1000})
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert plan["kapasite_dk"] == 54 and any(t["tur"] == "hata_defteri" for t in plan["gorevler"])
    assert "yeniden_baslat" not in plan

    clk.now += timedelta(days=4)
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert plan["yeniden_baslat"]["dk"] <= 5                      # suçlamasız, küçültülmüş görev
    notes = c.get(f"/learners/{lid}/notifications").json()
    assert 1 <= len(notes) <= 2 and all(n["neden"] for n in notes)
    second = c.get(f"/learners/{lid}/notifications").json()
    assert len(notes) + len(second) <= 2                            # günlük limit

    quiet = clk.now.replace(hour=23)
    lid2 = adult(c)
    assert c.get(f"/learners/{lid2}/notifications", params={"now": quiet.isoformat()}).json() == []


def test_plan_minutes_bounds(env):
    c, _ = env
    lid = adult(c)
    assert c.get(f"/learners/{lid}/plan/today", params={"minutes": -5}).status_code == 422
    assert c.get(f"/learners/{lid}/plan/today", params={"minutes": 0}).json()["gorevler"] == []


def test_regeneration_does_not_reset_published_item(env):
    c, _ = env
    iid = publish(c)
    r = c.post("/editor/items", json={"template": "frac_add_diff", "seed": 1}, headers=KEY)
    assert r.status_code == 201 and r.json()["item_id"] == iid and r.json()["state"] == "yayinda"


def test_notification_limit_resets_next_day(env):
    c, clk = env
    iid = publish(c)
    lid = adult(c)
    for idx in range(4):
        c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": idx, "duration_ms": 1000})
    clk.now += timedelta(days=4)
    assert c.get(f"/learners/{lid}/notifications").json()
    clk.now += timedelta(days=1)
    assert c.get(f"/learners/{lid}/notifications").json()       # yeni gün, limit sıfırlandı


def test_sign_rejects_unknown_decision_and_state(env):
    c, _ = env
    iid = c.post("/editor/items", json={"template": "eq_two_step", "seed": 1}, headers=KEY).json()["item_id"]
    bad = c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": "editor", "decision": "belki"},
                 headers=KEY)
    assert bad.status_code == 422
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "uydurma"}, headers=KEY).status_code == 422
    assert c.post("/editor/items/yok/sign", json={"reviewer_id": "u", "stage": "editor", "decision": "onay"},
                  headers=KEY).status_code == 404


def test_healthz(env):
    c, _ = env
    assert c.get("/healthz").json() == {"status": "ok"}
