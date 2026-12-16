"""Süreli deneme sınavı ve konu testi: kurulum, süre, net, karne, ustalık/hata defteri bağlantısı, API."""
import random
from collections import Counter
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from test_content import cstore  # noqa: F401  (bellek + PostgreSQL gerçek içerik deposu)
from tymm import exam as ex
from tymm.api import create_app
from tymm.content.program import program_graph
from tymm.content.seeding import catalog, seed_content
from tymm.store.serde import item_from_json

NOW = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def items():
    return [item_from_json(q["item"]) for q in catalog()["sorular"]]


@pytest.fixture(scope="module")
def graph():
    return program_graph()


# ---------------- kurulum ----------------
def test_lgs_has_lgs_shape(items, graph):
    out = ex.build_lgs(items, graph, Counter(), random.Random(1))
    assert len(out) == ex.LGS_QUESTIONS == 20
    assert len({i.id for i in out}) == 20
    assert all(graph.nodes[i.node_id].grade == 8 for i in out)
    assert len({i.node_id for i in out}) >= 10                       # konu dengesi: tek konuya yığılmaz
    assert max(Counter(i.node_id for i in out).values()) <= 2
    levels = Counter(ex._level(i) for i in out)
    assert levels["ileri"] >= 8 and levels["temel"] >= 2              # yeni nesil/ileri ağırlıklı
    rank = {"temel": 0, "orta": 1, "ileri": 2}
    assert [rank[ex._level(i)] for i in out] == sorted(rank[ex._level(i)] for i in out)   # kolaydan zora


def test_lgs_prefers_unseen_and_varies(items, graph):
    first = ex.build_lgs(items, graph, Counter(), random.Random(1))
    seen = Counter({i.id: 1 for i in first})
    second = ex.build_lgs(items, graph, seen, random.Random(2))
    assert not {i.id for i in first} & {i.id for i in second}


def test_lgs_needs_grade8_items(items, graph):
    with pytest.raises(ex.ExamError):
        ex.build_lgs([i for i in items if graph.nodes[i.node_id].grade != 8], graph, Counter(), random.Random(1))


def test_topic_test_balances_and_validates(items):
    out = ex.build_topic(items, ["pythagoras", "sqrt_eval"], 10, Counter(), random.Random(3))
    assert len(out) == 10 and Counter(i.node_id for i in out) == {"pythagoras": 5, "sqrt_eval": 5}
    assert {ex._level(i) for i in out} == {"temel", "orta", "ileri"}
    for bad in ([], ["a", "b", "c", "d", "e", "f"], ["pythagoras", "pythagoras"]):
        with pytest.raises(ex.ExamError):
            ex.build_topic(items, bad, 10, Counter(), random.Random(3))
    with pytest.raises(ex.ExamError):
        ex.build_topic(items, ["pythagoras"], 4, Counter(), random.Random(3))
    with pytest.raises(ex.ExamError):
        ex.build_topic(items, ["yok"], 10, Counter(), random.Random(3))
    small = ex.build_topic(items, ["pythagoras"], 20, Counter(), random.Random(3))
    assert len(small) == len([i for i in items if i.node_id == "pythagoras"])     # havuz kadar, tekrar yok


# ---------------- çözerken ----------------
def _session(items, graph, kind="lgs", timed=True):
    chosen = ex.build_lgs(items, graph, Counter(), random.Random(1)) if kind == "lgs" else \
        ex.build_topic(items, ["pythagoras"], 6, Counter(), random.Random(1))
    return ex.new_session("s1", "l1", kind, "t", chosen, NOW, timed=timed), {i.id: i for i in chosen}


def test_answers_change_flag_and_clear(items, graph):
    s, _ = _session(items, graph)
    assert s.duration_ms == 40 * 60_000 and s.remaining_ms(NOW) == 40 * 60_000
    assert ex.set_answer(s, 0, 1, True, 3000, 4, NOW)
    assert ex.set_answer(s, 0, 2, None, 2000, 4, NOW)
    q = s.questions[0]
    assert (q.chosen, q.flagged, q.ms) == (2, True, 5000)
    ex.set_answer(s, 0, None, False, 0, 4, NOW)
    assert (q.chosen, q.flagged) == (None, False)
    with pytest.raises(IndexError):
        ex.set_answer(s, 20, 0, None, 0, 4, NOW)
    with pytest.raises(ex.ExamError):
        ex.set_answer(s, 1, 4, None, 0, 4, NOW)


def test_server_clock_enforces_time(items, graph):
    s, _ = _session(items, graph)
    end = NOW + timedelta(minutes=40)
    assert ex.set_answer(s, 0, 1, None, 0, 4, end + timedelta(seconds=4))          # ağ payı içinde kabul
    assert not ex.set_answer(s, 1, 1, None, 0, 4, end + timedelta(seconds=6))      # pay aşıldı: teslim
    assert s.status == "tamamlandi" and s.finish_reason == "sure" and s.completed_at == end
    assert s.questions[1].chosen is None
    with pytest.raises(ex.ExamClosed):
        ex.set_answer(s, 1, 1, None, 0, 4, end)
    with pytest.raises(ex.ExamClosed):
        ex.finish(s, end, "teslim")


def test_untimed_topic_test_never_expires_and_can_cancel(items, graph):
    s, _ = _session(items, graph, "konu", timed=False)
    assert s.deadline is None and s.remaining_ms(NOW) is None
    assert not ex.expire_if_due(s, NOW + timedelta(days=3))
    ex.cancel(s, NOW)
    assert s.status == "iptal"
    timed, _ = _session(items, graph, "konu")
    assert timed.duration_ms == 6 * ex.PER_QUESTION_MS


def test_net_report_and_retry(items, graph):
    s, by_id = _session(items, graph)
    for k, q in enumerate(s.questions):
        it = by_id[q.item_id]
        if k < 12:
            ex.set_answer(s, k, it.answer_index, None, 30_000, len(it.options), NOW)
        elif k < 18:
            ex.set_answer(s, k, (it.answer_index + 1) % len(it.options), None, 60_000, len(it.options), NOW)
    ex.finish(s, NOW + timedelta(minutes=25), "teslim")
    assert ex.net(12, 6) == 10.0 and ex.net(1, 1) == 0.67
    r = ex.report(s, by_id, graph, {})
    assert (r["dogru"], r["yanlis"], r["bos"], r["net"]) == (12, 6, 2, 10.0)
    assert r["sure_ms"] == 25 * 60_000 and r["basari"] == 0.5
    assert sum(k["soru"] for k in r["konular"]) == 20
    assert [k["basari"] for k in r["konular"]] == sorted(k["basari"] for k in r["konular"])   # en zayıf önce
    assert set(r["zayif"]) == {k["dugum"] for k in r["konular"] if k["basari"] < ex.WEAK_RATIO}
    assert r["yanilgilar"] and sum(m["sayi"] for m in r["yanilgilar"]) <= 6
    assert sum(v["soru"] for v in r["zorluk"].values()) == 20
    graded = ex.graded(s, by_id)
    assert len(graded) == 18 and sum(ok for *_, ok in graded) == 12
    retry = ex.build_retry(s, list(by_id.values()))
    assert len(retry) == 8 and {i.id for i in retry} == {q.item_id for q in s.questions[12:]}
    back = ex.from_json(s.id, s.learner_id, s.status, s.started_at, s.completed_at, ex.to_json(s))
    assert back == s


def test_retry_requires_finished_exam_with_mistakes(items, graph):
    s, by_id = _session(items, graph, "konu")
    with pytest.raises(ex.ExamError):
        ex.build_retry(s, list(by_id.values()))
    for k, q in enumerate(s.questions):
        ex.set_answer(s, k, by_id[q.item_id].answer_index, None, 1, 4, NOW)
    ex.finish(s, NOW, "teslim")
    with pytest.raises(ex.ExamError):
        ex.build_retry(s, list(by_id.values()))


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self) -> None:
        self.now = NOW

    def __call__(self) -> datetime:
        return self.now


def _client(store, clock, **kw):
    seed_content(store)
    return TestClient(create_app(auth=False, clock=clock, editor_key="k", store=store, **kw))


def _learner(c, grade=8):
    return c.post("/learners", json={"name": "A", "grade": grade, "birth_year": 2000}).json()["id"]


def test_api_lgs_full_flow(cstore):  # noqa: F811
    clock = Clock()
    c = _client(cstore, clock)
    lid = _learner(c)
    home = c.get(f"/learners/{lid}/exams").json()
    assert home["acik"] is None and home["gecmis"] == [] and home["bicimler"]["lgs"]["soru"] == 20
    weekly = [t for t in c.get(f"/learners/{lid}/plan/today?minutes=90").json()["gorevler"] if t["tur"] == "deneme"]
    assert weekly and weekly[0]["dk"] == ex.LGS_MINUTES                  # 8. sınıfa haftalık deneme görevi
    r = c.post(f"/learners/{lid}/exams", json={"tur": "lgs"})
    assert r.status_code == 201, r.text
    e = r.json()
    assert e["durum"] == "devam" and e["kalan_ms"] == 40 * 60_000 and len(e["sorular"]) == 20
    assert all("dogru_index" not in q and "cozum" not in q for q in e["sorular"])        # cevap sızmaz
    assert c.post(f"/learners/{lid}/exams", json={"tur": "lgs"}).status_code == 409    # tek açık sınav
    assert c.get(f"/learners/{lid}/exams").json()["acik"]["id"] == e["id"]
    eid = e["id"]
    answer_of = {q["item_id"]: cstore.get_content(q["item_id"]).item.answer_index for q in e["sorular"]}
    before = c.get(f"/learners/{lid}/mastery").json()
    for q in e["sorular"]:
        k, right = q["sira"], answer_of[q["item_id"]]
        if k < 10:
            pick = right
        elif k < 13:
            pick = (right + 1) % len(q["options"])
        else:
            continue
        clock.now += timedelta(seconds=30)
        a = c.post(f"/learners/{lid}/exams/{eid}/answers", json={"sira": k, "chosen_index": pick, "sure_ms": 30000})
        assert a.status_code == 200, a.text
    a = c.post(f"/learners/{lid}/exams/{eid}/answers", json={"sira": 15, "isaretli": True}).json()
    assert a["isaretli"] is True and a["secilen"] is None and a["cevaplanan"] == 13
    assert c.post(f"/learners/{lid}/exams/{eid}/answers", json={"sira": 20, "chosen_index": 0}).status_code == 422
    assert c.post(f"/learners/{lid}/exams/{eid}/answers", json={"sira": 0, "chosen_index": 7}).status_code == 422
    mid = c.get(f"/learners/{lid}/exams/{eid}").json()             # sayfa yenilense de kaldığı yerden
    assert mid["cevaplanan"] == 13 and mid["sorular"][15]["isaretli"] and mid["kalan_ms"] == 40 * 60_000 - 390_000
    assert c.get(f"/learners/{lid}/mastery").json() == before       # bitmeden ustalık değişmez
    done = c.post(f"/learners/{lid}/exams/{eid}/submit").json()
    res = done["sonuc"]
    assert done["durum"] == "tamamlandi" and done["bitis_nedeni"] == "teslim"
    assert (res["dogru"], res["yanlis"], res["bos"], res["net"]) == (10, 3, 7, 9.0)
    assert all(q["cozum"]["cozumler"] and q["durum"] in ("dogru", "yanlis", "bos") for q in done["sorular"])
    assert [q["durum"] for q in done["sorular"]].count("yanlis") == 3
    assert res["zayif"] and {p["dugum"] for p in res["calisma_plani"]} == set(res["zayif"])
    assert all(p["ders"] for p in res["calisma_plani"])
    after = c.get(f"/learners/{lid}/mastery").json()
    answered_nodes = {q["dugum"] for q in done["sorular"] if q["secilen"] is not None}
    assert set(after) == answered_nodes                             # yalnız cevaplanan kavramlar işlendi
    plan = c.get(f"/learners/{lid}/plan/today").json()
    assert any(t["tur"] == "hata_defteri" for t in plan["gorevler"])            # yanlışlar hata defterinde
    assert c.post(f"/learners/{lid}/exams/{eid}/answers", json={"sira": 0, "chosen_index": 0}).status_code == 409
    assert c.post(f"/learners/{lid}/exams/{eid}/submit").status_code == 409
    assert not [t for t in c.get(f"/learners/{lid}/plan/today?minutes=90").json()["gorevler"] if t["tur"] == "deneme"]
    hist = c.get(f"/learners/{lid}/exams").json()
    assert hist["acik"] is None and hist["gecmis"][0]["net"] == 9.0
    retry = c.post(f"/learners/{lid}/exams", json={"tur": "yanlis", "kaynak_sinav": eid})
    assert retry.status_code == 201 and len(retry.json()["sorular"]) == 10
    assert retry.json()["kalan_ms"] == 10 * ex.PER_QUESTION_MS
    other = _learner(c)
    assert c.get(f"/learners/{other}/exams/{eid}").status_code == 404            # başkasının sınavı görünmez
    assert c.post(f"/learners/{other}/exams", json={"tur": "yanlis", "kaynak_sinav": eid}).status_code == 404


def test_api_time_runs_out_on_server(cstore):  # noqa: F811
    clock = Clock()
    c = _client(cstore, clock)
    lid = _learner(c)
    e = c.post(f"/learners/{lid}/exams", json={"tur": "konu", "dugumler": ["pythagoras"], "soru_sayisi": 5}).json()
    assert e["kalan_ms"] == 5 * ex.PER_QUESTION_MS and e["baslik"].startswith("Konu testi")
    c.post(f"/learners/{lid}/exams/{e['id']}/answers", json={"sira": 0, "chosen_index": 0, "sure_ms": 1000})
    clock.now += timedelta(milliseconds=5 * ex.PER_QUESTION_MS + ex.GRACE_MS + 1)
    late = c.post(f"/learners/{lid}/exams/{e['id']}/answers", json={"sira": 1, "chosen_index": 0})
    assert late.status_code == 409 and "Süre doldu" in late.json()["detail"]
    got = c.get(f"/learners/{lid}/exams/{e['id']}").json()
    assert got["durum"] == "tamamlandi" and got["bitis_nedeni"] == "sure"
    assert got["sonuc"]["bos"] == 4 and got["sonuc"]["dogru"] + got["sonuc"]["yanlis"] == 1
    assert len(c.get(f"/learners/{lid}/mastery").json()) == 1


def test_api_expired_exam_closes_when_listed(cstore):  # noqa: F811
    clock = Clock()
    c = _client(cstore, clock)
    lid = _learner(c)
    e = c.post(f"/learners/{lid}/exams", json={"tur": "lgs"}).json()
    clock.now += timedelta(hours=2)                                 # öğrenci sekmeyi kapatıp gitti
    assert c.get(f"/learners/{lid}/exams").json()["acik"] is None
    assert c.get(f"/learners/{lid}/exams/{e['id']}").json()["bitis_nedeni"] == "sure"
    assert c.post(f"/learners/{lid}/exams", json={"tur": "lgs"}).status_code == 201


def test_api_topic_validation_and_cancel(cstore):  # noqa: F811
    clock = Clock()
    c = _client(cstore, clock)
    lid = _learner(c, grade=6)
    for body in ({"tur": "konu"}, {"tur": "konu", "dugumler": ["yok"]}, {"tur": "konu", "dugumler": ["int_ops"],
                                                                         "soru_sayisi": 3},
                 {"tur": "sinav"}, {"tur": "yanlis"}):
        assert c.post(f"/learners/{lid}/exams", json=body).status_code in (404, 422), body
    e = c.post(f"/learners/{lid}/exams", json={"tur": "konu", "dugumler": ["int_ops", "frac_equiv"],
                                              "soru_sayisi": 8, "sureli": False}).json()
    assert e["sure_ms"] is None and e["kalan_ms"] is None and len(e["sorular"]) == 8
    c.post(f"/learners/{lid}/exams/{e['id']}/answers", json={"sira": 0, "chosen_index": 0})
    assert c.post(f"/learners/{lid}/exams/{e['id']}/cancel").json()["durum"] == "iptal"
    assert c.get(f"/learners/{lid}/exams/{e['id']}").status_code == 404
    assert c.get(f"/learners/{lid}/mastery").json() == {}           # vazgeçilen sınav ustalığa yazılmaz
    assert c.get(f"/learners/{lid}/exams").json()["gecmis"] == []
    assert c.post(f"/learners/{lid}/exams/{e['id']}/cancel").status_code == 409


def test_api_paywall_one_free_exam_per_week_and_no_practice_quota_use(cstore):  # noqa: F811
    clock = Clock()
    c = _client(cstore, clock, paywall=True)
    lid = _learner(c)
    assert c.get(f"/learners/{lid}/exams").json()["ucretsiz_kalan"] == 1
    e = c.post(f"/learners/{lid}/exams", json={"tur": "konu", "dugumler": ["pythagoras"], "soru_sayisi": 5}).json()
    for k in range(5):
        c.post(f"/learners/{lid}/exams/{e['id']}/answers", json={"sira": k, "chosen_index": 0})
    c.post(f"/learners/{lid}/exams/{e['id']}/submit")
    r = c.post(f"/learners/{lid}/exams", json={"tur": "lgs"})
    assert r.status_code == 402 and c.get(f"/learners/{lid}/exams").json()["ucretsiz_kalan"] == 0
    q = c.get(f"/learners/{lid}/next-item").json()                  # deneme cevapları günlük soru hakkını yemez
    assert c.post(f"/learners/{lid}/attempts", json={"item_id": q["item_id"], "chosen_index": 0,
                                                     "duration_ms": 1}).status_code == 200
    clock.now += timedelta(days=7, minutes=1)
    assert c.post(f"/learners/{lid}/exams", json={"tur": "lgs"}).status_code == 201
