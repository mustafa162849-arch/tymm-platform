from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tymm import live
from tymm.api import create_app
from tymm.store import NotFound

TK = {"X-Teacher-Key": "t"}
T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


def test_status_window():
    s = T0 + timedelta(hours=1)
    assert live.status(T0, s, 40, False) == "planli"
    assert live.status(s - timedelta(minutes=10), s, 40, False) == "acik"
    assert live.status(s + timedelta(minutes=40 + 30), s, 40, False) == "acik"
    assert live.status(s + timedelta(minutes=40 + 31), s, 40, False) == "bitti"
    assert live.status(s, s, 40, True) == "iptal"


def test_room_url_is_unguessable_and_stable():
    a, b = live.room_url("h", b"k1", "L1"), live.room_url("h", b"k1", "L1")
    assert a == b and a != live.room_url("h", b"k2", "L1") and a != live.room_url("h", b"k1", "L2")
    assert a.startswith("https://h/tymm-") and len(a.rsplit("-", 1)[1]) == 20


@pytest.fixture()
def env(store):
    clk = Clock()
    c = TestClient(create_app(auth=False, clock=clk, editor_key="k", teacher_key="t", store=store))
    cid = c.post("/classrooms", json={"name": "6A", "teacher_name": "Ayşe", "grade": 6}, headers=TK).json()["id"]
    lids = []
    for n in ("Ada", "Efe"):
        lid = c.post("/learners", json={"name": n, "grade": 6, "birth_year": 2014}).json()["id"]
        c.post(f"/learners/{lid}/guardian-approval")
        lids.append(lid)
    store.add_members(cid, lids[:1], T0)             # yalnız Ada sınıfta
    return c, clk, store, cid, lids


def mk(c, cid, minutes=60, **kw):
    body = {"title": "Denklemler", "starts_at": (T0 + timedelta(minutes=minutes)).isoformat(), "duration_min": 40, **kw}
    return c.post(f"/classrooms/{cid}/live-lessons", json=body, headers=TK)


def test_create_validations(env):
    c, _, _, cid, _ = env
    assert mk(c, cid).status_code == 201
    assert mk(c, cid, minutes=-60).status_code == 422                          # geçmiş
    assert c.post(f"/classrooms/{cid}/live-lessons", headers=TK,
                  json={"title": "x", "starts_at": "2026-03-02T15:00:00"}).status_code == 422    # saat dilimi yok
    assert mk(c, cid, duration_min=5).status_code == 422
    assert mk(c, "yok").status_code == 404
    assert c.post(f"/classrooms/{cid}/live-lessons", json={}).status_code == 401      # öğretmen anahtarı yok


def test_join_window_membership_and_attendance(env):
    c, clk, _store, cid, (ada, efe) = env
    lesson = mk(c, cid).json()
    lid_ = lesson["id"]
    assert lesson["durum"] == "planli"
    assert c.post(f"/learners/{ada}/live-lessons/{lid_}/join").status_code == 409      # henüz açık değil
    assert c.post(f"/classrooms/{cid}/live-lessons/{lid_}/join", headers=TK).status_code == 409

    clk.now = T0 + timedelta(minutes=55)                                                  # pencere açıldı
    assert c.get(f"/learners/{ada}/live-lessons").json()[0]["durum"] == "acik"
    r = c.post(f"/learners/{ada}/live-lessons/{lid_}/join")
    assert r.status_code == 200 and r.json()["url"].startswith("https://meet.jit.si/tymm-")
    assert c.post(f"/learners/{ada}/live-lessons/{lid_}/join").json() == r.json()          # idempotent, tek yoklama
    assert c.post(f"/learners/{efe}/live-lessons/{lid_}/join").status_code == 404          # sınıfta değil
    assert c.get(f"/learners/{efe}/live-lessons").json() == []
    t = c.post(f"/classrooms/{cid}/live-lessons/{lid_}/join", headers=TK).json()
    assert t["url"] == r.json()["url"]                                                    # aynı oda

    att = c.get(f"/classrooms/{cid}/live-lessons/{lid_}/attendance", headers=TK).json()
    assert [x["ogrenci_id"] for x in att["katildi"]] == [ada] and att["katilmadi"] == []
    assert c.get(f"/classrooms/{cid}/live-lessons", headers=TK).json()[0]["katilan"] == 1

    clk.now = T0 + timedelta(hours=3)                                                     # bitti
    assert c.post(f"/learners/{ada}/live-lessons/{lid_}/join").status_code == 409
    assert c.get(f"/learners/{ada}/live-lessons").json() == []


def test_cancel_hides_and_blocks_join(env):
    c, clk, _, cid, (ada, _) = env
    lid_ = mk(c, cid).json()["id"]
    d = c.delete(f"/classrooms/{cid}/live-lessons/{lid_}", headers=TK)
    assert d.status_code == 200 and d.json()["durum"] == "iptal"
    assert c.delete(f"/classrooms/{cid}/live-lessons/{lid_}", headers=TK).status_code == 200   # eşgüçlü
    clk.now = T0 + timedelta(minutes=55)
    assert c.get(f"/learners/{ada}/live-lessons").json() == []
    assert c.post(f"/learners/{ada}/live-lessons/{lid_}/join").status_code == 404


def test_lesson_of_other_class_is_404(env):
    c, _, _, cid, _ = env
    other = c.post("/classrooms", json={"name": "7B", "teacher_name": "Ali", "grade": 7}, headers=TK).json()["id"]
    lid_ = mk(c, cid).json()["id"]
    assert c.delete(f"/classrooms/{other}/live-lessons/{lid_}", headers=TK).status_code == 404
    assert c.get(f"/classrooms/{other}/live-lessons/{lid_}/attendance", headers=TK).status_code == 404


def test_store_unknowns(store):
    with pytest.raises(NotFound):
        store.create_live_lesson("00000000-0000-0000-0000-000000000000", "x", T0, 40, T0)
    with pytest.raises(NotFound):
        store.record_attendance("00000000-0000-0000-0000-000000000000", "00000000-0000-0000-0000-000000000001", T0)
    with pytest.raises(NotFound):
        store.cancel_live_lesson("nope", T0)
    assert store.get_live_lesson("nope") is None and store.attendance("nope") == {}
