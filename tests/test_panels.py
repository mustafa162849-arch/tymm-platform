import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tymm import panels
from tymm.api import create_app
from tymm.store import Activity, Assignment, ErrorEntry, Learner, Mastery, NotFound

EK = {"X-Editor-Key": "k"}
TK = {"X-Teacher-Key": "t"}
T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)     # 15:00 TRT


# ---------------- saf hesaplar ----------------
def test_mastery_labels():
    assert panels.mastery_label(None, T0) == "baslamadi"
    assert panels.mastery_label(Mastery(0.5, 1.0, T0), T0) == "kuruluyor"
    assert panels.mastery_label(Mastery(0.9, 10.0, T0), T0) == "ustalik"
    assert panels.mastery_label(Mastery(0.9, 1.0, T0 - timedelta(days=30)), T0) == "unutma_riski"
    assert panels.mastery_label(Mastery(0.9, 1.0, None), T0) == "ustalik"


def test_effective_time_is_capped_per_event():
    acts = [Activity(T0, "calisma", "x", "i", 3_600_000, True),      # ekran açık kaldı: 5 dk sayılır
            Activity(T0, "feynman", "x", None, 90_000, None),
            Activity(T0, "sos", "x", None, -5, None)]                # bozuk süre: 0
    assert panels.effective_ms(acts) == 5 * 60_000 + 90_000


def test_productive_window_needs_enough_data():
    few = [Activity(T0, "calisma", "x", "i", 1, True)] * 7
    assert panels.productive_window(few) is None
    evening = T0.replace(hour=15, minute=30)   # 18:30 TRT
    morning = T0.replace(hour=6)               # 09:00 TRT
    acts = [Activity(evening, "calisma", "x", "i", 1, True)] * 5 + [Activity(morning, "calisma", "x", "i", 1, False)] * 4
    assert panels.productive_window(acts) == "18:00-20:00"


def _learner(name, mastery=None, errors=None):
    l = Learner(str(uuid.uuid4()), name, 6, 2014, True)
    l.mastery = mastery or {}
    l.errors = errors or []
    return l


def test_weekly_report_without_activity_is_encouraging(graph):
    r = panels.weekly_report(_learner("Ada"), [], [], {}, graph, T0)
    assert "kaydı yok" in r["ozet"]
    assert [k["tur"] for k in r["kartlar"]] == ["baslangic"]
    assert all(k["eylem"] for k in r["kartlar"])


def test_report_language_never_labels_or_ranks(graph):
    l = _learner("Ada", {"int_ops": Mastery(0.2, 1.0, T0), "frac_equiv": Mastery(0.95, 1.0, T0 - timedelta(days=40))},
                 [ErrorEntry("i", "frac_add_diff", "M_FRAC_ADD_PARTS")])
    week = [Activity(T0 - timedelta(days=1), "calisma", "int_ops", "i", 30_000, False)]
    text = json.dumps(panels.weekly_report(l, week, [], {"int_ops": 0.3}, graph, T0), ensure_ascii=False).casefold()
    for w in panels.FORBIDDEN_WORDS:
        assert w not in text
    assert "tekrar zamanı" in text and "hata defterinde 1 açık yanılgı" in text


def test_class_misconceptions_rank_by_distinct_learners():
    a = _learner("A", errors=[ErrorEntry("1", "eq_two_step", "M_EQ_SIGN")] * 5)
    b = _learner("B", errors=[ErrorEntry("2", "frac_add_diff", "M_FRAC_ADD_PARTS"),
                              ErrorEntry("3", "eq_two_step", "M_EQ_SIGN", closed=True)])
    c = _learner("C", errors=[ErrorEntry("4", "frac_add_diff", "M_FRAC_ADD_PARTS")])
    out = panels.class_misconceptions([a, b, c])
    assert [(o["yanilgi"], o["ogrenci"], o["toplam"]) for o in out] == [("M_FRAC_ADD_PARTS", 2, 2), ("M_EQ_SIGN", 1, 5)]
    assert "Yarın derse 5 dakikalık" in out[0]["oneri"]


def test_assignment_progress_states():
    a = Assignment("a", "c", "n", ("i1", "i2"), ("l",), date(2026, 3, 5), "r", T0)
    before = Activity(T0 - timedelta(hours=1), "calisma", "n", "i1", 1, True)   # ödevden önce: sayılmaz
    one = Activity(T0 + timedelta(hours=1), "calisma", "n", "i1", 1, True)
    two = Activity(T0 + timedelta(hours=2), "calisma", "n", "i2", 1, False)
    assert panels.assignment_progress(a, [before], date(2026, 3, 3))["durum"] == "baslamadi"
    assert panels.assignment_progress(a, [one], date(2026, 3, 3))["durum"] == "devam"
    assert panels.assignment_progress(a, [one], date(2026, 3, 6))["durum"] == "gecikti"
    assert panels.assignment_progress(a, [one, two], date(2026, 3, 6)) == {
        "cozulen": 2, "dogru": 1, "toplam": 2, "durum": "tamamlandi"}


def test_heatmap_sorted_by_name_not_score(graph):
    z = _learner("Zeynep", {"int_ops": Mastery(0.99, 10.0, T0)})
    a = _learner("ali", {"int_ops": Mastery(0.1, 1.0, T0)})
    h = panels.heatmap([z, a], graph, T0)
    assert [r["ad"] for r in h["satirlar"]] == ["ali", "Zeynep"]
    col = h["sutunlar"][0]
    assert col["dugum"] == "int_ops" and col["dagilim"]["ustalik"] == 1 and col["dagilim"]["kuruluyor"] == 1


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


@pytest.fixture()
def env(store):
    clk = Clock()
    return TestClient(create_app(auth=False, clock=clk, editor_key="k", teacher_key="t", store=store)), clk, store


def publish(c, template="frac_add_diff", seed=1):
    iid = c.post("/editor/items", json={"template": template, "seed": seed}, headers=EK).json()["item_id"]
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "e", "stage": "editor", "decision": "onay"}, headers=EK)
    c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=EK)
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": "alan_uzmani", "decision": "onay"},
           headers=EK)
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=EK).status_code == 200
    return iid


def minor(c, name="Ada"):
    lid = c.post("/learners", json={"name": name, "grade": 6, "birth_year": 2014}).json()["id"]
    gid = c.post(f"/learners/{lid}/guardian-approval").json()["veli_id"]
    return lid, gid


def idx(store, iid, *, correct=True, misconception=False):
    item = store.get_content(iid).item
    for i, o in enumerate(item.options):
        if correct and i == item.answer_index:
            return i
        if not correct and i != item.answer_index and (o.misconception is not None) == misconception:
            return i
    raise AssertionError("şık yok")


def solve(c, lid, iid, choice, ms=20_000):
    r = c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": choice, "duration_ms": ms})
    assert r.status_code == 200, r.text
    return r.json()


def test_guardian_link_is_stable_and_scoped(env):
    c, _, _ = env
    lid, gid = minor(c)
    assert c.post(f"/learners/{lid}/guardian-approval").json()["veli_id"] == gid    # eşgüçlü
    other, other_gid = minor(c, "Can")
    assert other_gid != gid
    assert c.get(f"/guardians/{gid}/children").json() == [{"id": lid, "ad": "Ada", "sinif": 6}]
    assert c.get(f"/guardians/{gid}/children/{other}/weekly").status_code == 404   # başka çocuğun raporu yok
    assert c.get(f"/guardians/{uuid.uuid4()}/children/{lid}/weekly").status_code == 404
    assert c.get("/guardians/bozuk-id/children").json() == []


def test_weekly_report_counts_capped_time_and_week_over_week_change(env):
    c, clk, store = env
    iid = publish(c)
    lid, gid = minor(c)
    ok, bad = idx(store, iid), idx(store, iid, correct=False, misconception=True)
    clk.now = T0 - timedelta(days=9)                                   # geçen haftadan önce: tek doğru
    solve(c, lid, iid, ok)
    clk.now = T0 - timedelta(days=2)
    solve(c, lid, iid, ok, ms=3_600_000)                               # 1 saat açık kaldı: 5 dk sayılır
    clk.now = T0 - timedelta(days=1)
    solve(c, lid, iid, bad)
    clk.now = T0
    r = c.get(f"/guardians/{gid}/children/{lid}/weekly").json()
    w = r["calisma"]
    assert (w["gun"], w["soru"], w["dogru"], w["etkin_dk"], w["gecen_hafta_dk"]) == (2, 2, 1, 5, 0)
    topic = next(t for t in r["konular"] if t["dugum"] == "frac_add_diff")
    p_now = c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"]
    p_last_week = store.mastery_at(lid, T0 - timedelta(days=7))["frac_add_diff"]
    assert topic["haftalik_degisim"] == pytest.approx(round(p_now - p_last_week, 3), abs=1e-3)
    assert r["ozet"].startswith("Bu hafta 2 gün, toplam 5 dakika çalıştı.")
    assert any(k["tur"] == "hata_defteri" for k in r["kartlar"])
    assert any(k["tur"] == "duzen" for k in r["kartlar"])
    text = json.dumps(r, ensure_ascii=False).casefold()
    assert not any(wd in text for wd in panels.FORBIDDEN_WORDS)


def test_teacher_endpoints_require_key(env, store):
    c, _, _ = env
    assert c.post("/classrooms", json={"name": "6-A", "teacher_name": "Ayşe", "grade": 6}).status_code == 401
    assert c.post("/classrooms", json={"name": "6-A", "teacher_name": "Ayşe", "grade": 6},
                  headers=EK).status_code == 401                       # editör anahtarı öğretmen değildir
    closed = TestClient(create_app(auth=False, editor_key="k", teacher_key="", store=store))
    assert closed.post("/classrooms", json={"name": "6-A", "teacher_name": "Ayşe", "grade": 6},
                       headers={"X-Teacher-Key": ""}).status_code == 401


def make_class(c, *lids):
    cid = c.post("/classrooms", json={"name": "6-A", "teacher_name": "Ayşe", "grade": 6}, headers=TK).json()["id"]
    r = c.post(f"/classrooms/{cid}/members", json={"learner_ids": list(lids)}, headers=TK)
    assert r.status_code == 200, r.text
    return cid


def test_members_are_all_or_nothing_and_idempotent(env):
    c, _, _ = env
    a, _ = minor(c, "Ada")
    cid = make_class(c, a)
    assert c.post(f"/classrooms/{cid}/members", json={"learner_ids": [a, str(uuid.uuid4())]},
                  headers=TK).status_code == 404
    assert c.post(f"/classrooms/{cid}/members", json={"learner_ids": [a, a]}, headers=TK).json()["ogrenciler"] == [a]
    assert c.get(f"/classrooms/{uuid.uuid4()}", headers=TK).status_code == 404


def test_heatmap_assignment_and_progress_end_to_end(env):
    c, clk, store = env
    iid = publish(c)
    iid2 = publish(c, seed=2)
    a, _ = minor(c, "Ada")
    b, _ = minor(c, "Bora")
    cid = make_class(c, a, b)
    ok = idx(store, iid)
    while solve(c, a, iid, ok)["p_known"] < 0.8:       # Ada ustalaştı
        pass
    solve(c, b, iid, idx(store, iid, correct=False, misconception=True))

    h = c.get(f"/classrooms/{cid}/heatmap", headers=TK).json()
    cells = {r["ad"]: r["hucreler"]["frac_add_diff"]["durum"] for r in h["satirlar"]}
    assert cells == {"Ada": "ustalik", "Bora": "kuruluyor"}
    assert c.get(f"/classrooms/{cid}/heatmap?nodes=yok", headers=TK).status_code == 422

    mis = c.get(f"/classrooms/{cid}/misconceptions", headers=TK).json()
    assert mis[0]["ogrenci"] == 1 and mis[0]["dugum"] == "frac_add_diff"

    # tek tık: yalnız eşiğin altındaki öğrenciye gider
    due = (T0 + timedelta(days=3)).date().isoformat()
    r = c.post(f"/classrooms/{cid}/assignments", json={"node_id": "frac_add_diff", "due": due, "n_items": 2},
               headers=TK)
    assert r.status_code == 201, r.text
    asg = r.json()
    assert asg["ogrenciler"] == [b] and asg["sorular"] == [iid, iid2]
    assert c.post(f"/classrooms/{cid}/assignments", json={"node_id": "eq_two_step", "due": due},
                  headers=TK).status_code == 409                     # yayında soru yok
    assert c.post(f"/classrooms/{cid}/assignments", json={"node_id": "frac_add_diff", "due": "2026-01-01"},
                  headers=TK).status_code == 422                     # geçmiş tarih
    outsider, _ = minor(c, "Cem")
    assert c.post(f"/classrooms/{cid}/assignments",
                  json={"node_id": "frac_add_diff", "due": due, "learner_ids": [outsider]},
                  headers=TK).status_code == 422

    # öğrenci tarafı: ödev önce gelir, çözülünce tamamlanır
    clk.now = T0 + timedelta(minutes=5)
    assert c.get(f"/learners/{b}/assignments").json()[0]["durum"] == "baslamadi"
    for expected in (iid, iid2):
        nxt = c.get(f"/learners/{b}/next-item").json()
        assert (nxt["kaynak"], nxt["item_id"], nxt["odev_id"]) == ("odev", expected, asg["id"])
        solve(c, b, expected, idx(store, expected))
    nxt = c.get(f"/learners/{b}/next-item").json()
    assert nxt.get("kaynak") != "odev", nxt                       # ödev bitti: normal akışa döner
    mine = c.get(f"/learners/{b}/assignments").json()
    assert (mine[0]["durum"], mine[0]["cozulen"], mine[0]["dogru"]) == ("tamamlandi", 2, 2)
    assert c.get(f"/learners/{a}/assignments").json() == []

    lst = c.get(f"/classrooms/{cid}/assignments", headers=TK).json()
    assert (lst[0]["tamamlayan"], lst[0]["hedef"]) == (1, 1)

    # herkes ustalaştıysa hedef yok
    while solve(c, b, iid, ok)["p_known"] < 0.8:
        pass
    assert c.post(f"/classrooms/{cid}/assignments", json={"node_id": "frac_add_diff", "due": due},
                  headers=TK).status_code == 409


def test_class_size_limit(env):
    c, _, _ = env
    a, _ = minor(c)
    cid = make_class(c, a)
    many = [str(uuid.uuid4()) for _ in range(60)]
    assert c.post(f"/classrooms/{cid}/members", json={"learner_ids": many}, headers=TK).status_code == 422


# ---------------- PostgreSQL'e özgü garantiler ----------------
@pytest.mark.pg
def test_pg_classrooms_isolated_and_history_append_only(pg_db):
    psycopg = pytest.importorskip("psycopg")
    from tymm.db.bootstrap import create_tenant
    from tymm.store.postgres import PostgresStore

    admin, app_dsn = pg_db
    s1 = PostgresStore(app_dsn, create_tenant(admin, f"a-{uuid.uuid4().hex[:6]}"), max_size=2)
    s2 = PostgresStore(app_dsn, create_tenant(admin, f"b-{uuid.uuid4().hex[:6]}"), max_size=2)
    try:
        l = s1.create_learner("Ada", 6, 2014, True, T0)
        cls = s1.create_classroom("6-A", "Ayşe", 6, T0)
        s1.add_members(cls.id, [l.id], T0)
        assert s2.get_classroom(cls.id) is None                         # RLS: başka kiracı göremez
        with pytest.raises(NotFound):
            s2.add_members(cls.id, [l.id], T0)
        s2_class = s2.create_classroom("6-B", "Can", 6, T0)
        with pytest.raises(NotFound):                                  # başka kiracının öğrencisi eklenemez
            s2.add_members(s2_class.id, [l.id], T0)
        assert s2.get_classroom(s2_class.id).members == []
        assert s1.guardian_children(s1.approve_guardian(l.id, T0)) == [l.id]
        with psycopg.connect(app_dsn) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE mastery_event SET p_after = 1")
    finally:
        s1.close()
        s2.close()


# ---------------- ön yüz uçları ----------------
def test_progress_nodes_and_diagnostic_current(env):
    c, _, store = env
    iid = publish(c)
    lid, _ = minor(c)
    nodes = c.get("/curriculum/nodes").json()
    assert {"id": "frac_add_diff", "ad": "Paydaları farklı kesirleri toplama", "sinif": 6, "feynman": True,
                    "ders": True, "taslak": True} in nodes
    assert [n["id"] for n in nodes].index("int_ops") < [n["id"] for n in nodes].index("frac_add_diff")  # önkoşul önce

    rows = {r["dugum"]: r for r in c.get(f"/learners/{lid}/progress").json()}
    assert rows["frac_add_diff"]["durum"] == "baslamadi" and rows["frac_add_diff"]["p"] is None
    solve(c, lid, iid, idx(store, iid))
    rows = {r["dugum"]: r for r in c.get(f"/learners/{lid}/progress").json()}
    assert rows["frac_add_diff"]["durum"] == "kuruluyor" and rows["frac_add_diff"]["etiket"] == "Öğreniyor"
    text = json.dumps(rows, ensure_ascii=False).casefold()
    assert not any(w in text for w in panels.FORBIDDEN_WORDS)

    assert c.get(f"/learners/{lid}/diagnostics-current").json() is None          # açık yok: 404 değil null
    did = c.post(f"/learners/{lid}/diagnostics").json()["id"]
    assert c.get(f"/learners/{lid}/diagnostics-current").json()["id"] == did
    pending = c.post("/learners", json={"name": "X", "grade": 6, "birth_year": 2014}).json()["id"]
    assert c.get(f"/learners/{pending}/progress").status_code == 403                 # veli onayı yok
    assert c.get(f"/learners/{uuid.uuid4()}/progress").status_code == 404


def test_attempt_returns_misconception_text(env):
    c, _, store = env
    iid = publish(c)
    lid, _ = minor(c)
    r = solve(c, lid, iid, idx(store, iid, correct=False, misconception=True))
    assert r["misconception"] and r["misconception_text"]
    assert solve(c, lid, iid, idx(store, iid)).get("misconception_text") is None


def test_web_mount_security_headers_and_missing_build(store, tmp_path):
    with pytest.raises(RuntimeError, match="ön yüz derlemesi yok"):
        create_app(store=store, web_dir=str(tmp_path))
    (tmp_path / "index.html").write_text("<!doctype html><title>x</title>")
    c = TestClient(create_app(store=store, web_dir=str(tmp_path)))
    r = c.get("/app/")
    assert r.status_code == 200
    assert "script-src 'self'" in r.headers["content-security-policy"] and r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    api = c.get("/healthz")
    assert api.headers["x-content-type-options"] == "nosniff" and "content-security-policy" not in api.headers
    assert c.get("/app/../../etc/passwd").status_code in (404, 400)
    assert c.get("/app/yok.js").status_code == 404
