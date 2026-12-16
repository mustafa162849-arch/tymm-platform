import base64
import itertools
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.sos import problem as pb
from tymm.sos import session as sos
from tymm.sos.providers import FixedOcr
from tymm.verify import steps_equivalent

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
KEY = {"X-Editor-Key": "k"}


@pytest.mark.parametrize("a,b,c,d", list(itertools.product((1, 2, 3, 5), (2, 3, 4, 6), (1, 2, 5), (3, 4, 9))))
def test_fraction_hints_never_leak_and_steps_are_equivalent(a, b, c, d):
    p = pb.parse(f"{a}/{b} + {c}/{d}")
    hs = pb.hints(p)
    assert [h.level for h in hs] == [1, 2, 3]
    for h in hs:
        assert not pb._leaks(h.text, p, pb.given_numbers(p.shown) | pb.given_numbers(h.step or ""))
        if h.step:
            assert steps_equivalent(p.expr, h.step)


@pytest.mark.parametrize("a,b,c", [(3, 4, 19), (2, -6, 10), (7, 5, 40), (4, 9, 1)])
def test_equation_hints_verified(a, b, c):
    sign = "+" if b >= 0 else "-"
    p = pb.parse(f"{a}x {sign} {abs(b)} = {c} kaç?")
    hs = pb.hints(p)
    assert hs and all(steps_equivalent(p.expr, h.step) for h in hs if h.step)
    ans = pb._fmt(p.answer)
    assert all(ans not in pb._NUM.findall(h.text) or ans in pb._NUM.findall(p.shown + (h.step or "")) for h in hs)


def test_step_check_names_misconceptions():
    p = pb.parse("3x + 4 = 19")
    assert pb.check_step(p, "3x = 15").verdict == "dogru_yonde"
    assert pb.check_step(p, "x=5").verdict == "cozuldu"
    r = pb.check_step(p, "3x = 23")
    assert r.verdict == "denk_degil" and r.misconception == "M_EQ_SIGN"
    assert pb.check_step(p, "__import__('os')").verdict == "okunamadi"
    f = pb.parse("1/2 + 1/3")
    assert pb.check_step(f, "2/5").misconception == "M_FRAC_ADD_PARTS"
    assert pb.check_step(f, "3/6+2/6").verdict == "dogru_yonde"
    assert pb.parse("bugün hava güzel") is None


def T(i, rating=4.0, online=True, cap=1, subjects=("matematik",)):
    return sos.Tutor(f"t{i}", f"Öğretmen {i}", list(subjects), online, cap, rating, 1)


def queued(i, minute):
    s = sos.open_session(f"s{i}", "l", "3x+4=19", NOW)
    sos.escalate(s, NOW + timedelta(minutes=minute))
    return s


def test_matching_prefers_rating_then_load_and_respects_capacity():
    tutors = [T(1, 4.2), T(2, 4.9), T(3, 5.0, online=False)]
    sessions = [queued(1, 0), queued(2, 1), queued(3, 2)]
    done = sos.dispatch(tutors, sessions, NOW, lambda s, t: "room")
    assert [(s.id, t.id) for s, t in done] == [("s1", "t2"), ("s2", "t1")]   # FIFO, en yüksek puanlı önce
    assert sessions[2].status == "kuyrukta"
    est = sos.wait_estimate(tutors, sessions, sessions[2])
    assert est["sira"] == 1 and est["tahmini_bekleme_sn"] == sos.AVG_HANDLE_S // 2 and est["mesaj"]


def test_wait_estimate_without_tutors_is_honest():
    s = queued(1, 0)
    est = sos.wait_estimate([T(1, online=False)], [s], s)
    assert est["tahmini_bekleme_sn"] is None and "çevrimiçi öğretmen yok" in est["mesaj"]


def test_state_machine_guards():
    s = sos.open_session("s", "l", "1/2+1/3", NOW)
    with pytest.raises(sos.SosStateError):
        sos.board_note(s, "x", "ogrenci", NOW)
    for _ in range(3):
        assert sos.next_hint(s, NOW) is not None
    assert sos.next_hint(s, NOW) is None
    sos.escalate(s, NOW)
    with pytest.raises(sos.SosStateError):
        sos.next_hint(s, NOW)
    with pytest.raises(sos.SosStateError):
        sos.escalate(s, NOW)
    sos.close(s, None, NOW)
    with pytest.raises(sos.SosStateError):
        sos.rate(s, 5, T(1), NOW)          # öğretmensiz oturum puanlanmaz
    back = sos.from_json(s.id, s.learner_id, s.node_id, s.status, s.created_at, s.tutor_id, s.escalated_at,
                         s.assigned_at, s.closed_at, sos.to_json(s))
    assert sos.to_json(back) == sos.to_json(s)


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self):
        self.now = NOW

    def __call__(self):
        return self.now


@pytest.fixture()
def env(store):
    clk = Clock()
    return TestClient(create_app(auth=False, clock=clk, editor_key="k", store=store, ocr=FixedOcr("2x + 6 = 20"))), clk


def learner(c, year=2000):
    return c.post("/learners", json={"name": "A", "grade": 7, "birth_year": year}).json()["id"]


def test_sos_end_to_end(env):
    c, clk = env
    lid = learner(c)
    s = c.post(f"/learners/{lid}/sos", json={"text": "3x + 4 = 19 çözemedim"})
    assert s.status_code == 201 and s.json()["dugum"] == "eq_two_step" and s.json()["durum"] == "yz"
    sid = s.json()["id"]
    levels = [c.post(f"/learners/{lid}/sos/{sid}/hint").json()["ipucu"]["seviye"] for _ in range(3)]
    assert levels == [1, 2, 3]
    last = c.post(f"/learners/{lid}/sos/{sid}/hint").json()
    assert last["ipucu"] is None and "öğretmene" in last["oneri"]
    st = c.post(f"/learners/{lid}/sos/{sid}/step", json={"text": "3x = 23"}).json()
    assert st["adim"]["yanilgi"] == "M_EQ_SIGN" and st["yanilgilar"] == ["M_EQ_SIGN"]

    q = c.post(f"/learners/{lid}/sos/{sid}/escalate").json()
    assert q["durum"] == "kuyrukta" and "çevrimiçi öğretmen yok" in q["kuyruk"]["mesaj"]
    t1 = c.post("/tutors", json={"name": "Ayşe Hoca"}, headers=KEY).json()["id"]
    assert c.post("/tutors", json={"name": "x"}).status_code == 401
    clk.now += timedelta(seconds=45)
    pres = c.post(f"/tutors/{t1}/presence", json={"online": True}, headers=KEY).json()
    assert pres["aktif_oturumlar"] == [sid]
    view = c.get(f"/learners/{lid}/sos/{sid}").json()
    assert view["durum"] == "ogretmende" and view["oda"].startswith("mock-room-") and view["bekleme_sn"] == 45

    # ikinci öğrenci: öğretmen dolu, kuyrukta bekler; birincisi kapanınca otomatik atanır
    lid2 = learner(c)
    sid2 = c.post(f"/learners/{lid2}/sos", json={"text": "1/2 + 1/3"}).json()["id"]
    assert c.post(f"/learners/{lid2}/sos/{sid2}/escalate").json()["kuyruk"]["sira"] == 1
    c.post(f"/tutors/{t1}/sessions/{sid}/board", json={"text": "İki taraftan 4 çıkaralım"}, headers=KEY)
    c.post(f"/learners/{lid}/sos/{sid}/board", json={"text": "3x = 15"})
    assert c.post(f"/tutors/{t1}/sessions/{sid2}/board", json={"text": "x"}, headers=KEY).status_code == 404

    closed = c.post(f"/learners/{lid}/sos/{sid}/close", json={"rewrite": "Önce 4 çıkardım, sonra 3'e böldüm."}).json()
    assert closed["durum"] == "kapandi" and "ikiz_soru" in closed
    assert c.get(f"/learners/{lid2}/sos/{sid2}").json()["durum"] == "ogretmende"
    assert c.post(f"/learners/{lid}/sos/{sid}/rate", json={"stars": 5}).status_code == 200
    assert c.post(f"/learners/{lid}/sos/{sid}/rate", json={"stars": 4}).status_code == 409
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert any(t["tur"] == "hata_defteri" and "M_EQ_SIGN" in t["neden"] for t in plan["gorevler"])
    assert c.get("/sos/metrics", headers=KEY).json() == {"kuyruk": 0, "aktif": 1, "cevrimici_ogretmen": 1}
    fin = c.post(f"/tutors/{t1}/sessions/{sid2}/finish", headers=KEY).json()
    assert fin["durum"] == "kapandi"


def test_sos_ownership_ocr_and_consent(env):
    c, _ = env
    lid, other = learner(c), learner(c)
    sid = c.post(f"/learners/{lid}/sos", json={"text": "3x+4=19"}).json()["id"]
    assert c.get(f"/learners/{other}/sos/{sid}").status_code == 404
    assert c.post(f"/learners/{other}/sos/{sid}/hint").status_code == 404
    img = base64.b64encode(b"\x89PNG...").decode()
    r = c.post(f"/learners/{lid}/sos", json={"image_base64": img, "mime": "image/png"})
    assert r.status_code == 201 and r.json()["dugum"] == "eq_two_step"
    assert c.post(f"/learners/{lid}/sos", json={"image_base64": "%%%"}).status_code == 422
    assert c.post(f"/learners/{lid}/sos", json={}).status_code == 422
    unknown = c.post(f"/learners/{lid}/sos", json={"text": "üçgenin iç açıları"}).json()
    assert unknown["dugum"] is None and "öğretmene" in unknown["olaylar"][-1]["metin"]
    kid = learner(c, year=2014)
    assert c.post(f"/learners/{kid}/sos", json={"text": "3x+4=19"}).status_code == 403


def test_ocr_disabled_by_default(store):
    c = TestClient(create_app(auth=False, editor_key="k", store=store))
    lid = learner(c)
    r = c.post(f"/learners/{lid}/sos", json={"image_base64": base64.b64encode(b"x").decode()})
    assert r.status_code == 422 and "yazarak" in r.json()["detail"]
