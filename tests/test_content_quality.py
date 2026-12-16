"""Rakip çıtası kalite kapıları: soru derinliği, zorluk katmanları, gerçek ikinci strateji, yeni nesil bağlam,
ipucu merdiveni (cevabı açık etmez), şık şık yanılgı açıklaması, soru başına video çözüm, eski sürüm arşivi."""
import re
from collections import Counter
from datetime import UTC, datetime
from fractions import Fraction

import pytest
from fastapi.testclient import TestClient

from test_content import PW, cstore  # noqa: F401  (depo fikstürü: bellek + pg)
from tymm.api import create_app
from tymm.content.catalog import CONCEPTS
from tymm.content.engine import CORE_STORY
from tymm.content.enrich import E
from tymm.content.feedback import explain, hint_ladder
from tymm.content.program import program_graph
from tymm.content.seeding import catalog, retire_stale, seed_content
from tymm.context_test import context_deletion_test
from tymm.mail import OutboxSender
from tymm.model import Item, Option, Solution, Step
from tymm.pipeline import ContentRecord
from tymm.review import review_item
from tymm.store.serde import item_from_json
from tymm.verify import steps_equivalent
from tymm.video.script import parse_script

ITEMS = [item_from_json(e["item"]) for e in catalog()["sorular"]]
KAT = [i for i in ITEMS if i.generator == "katalog:v2"]


def test_every_concept_has_18_items_in_three_tiers():
    by = Counter(i.node_id for i in KAT)
    assert set(by) == {c.node for c in CONCEPTS} and set(by.values()) == {18}
    for c in CONCEPTS:
        tiers = Counter(i.difficulty for i in KAT if i.node_id == c.node)
        assert tiers == {"temel": 4, "orta": 8, "ileri": 6}, (c.node, tiers)
    assert len(ITEMS) >= 750


def test_new_generation_items_have_functional_context_and_distractor_data():
    g = program_graph()
    story = [i for i in KAT if i.difficulty == "ileri"]
    assert all(i.context_mode == "functional" and i.cognitive_level == "muhakeme" for i in story)
    for it in story:
        assert it.core_stem == CORE_STORY
        assert context_deletion_test(it).functional, it.id
        other = {**it.params, "z": it.params["z"] + 1}
        assert E[it.node_id].story(other) != it.stem               # gereksiz veri (z) gerçekten metinde
        for sol in it.solutions:
            assert sol.steps[0].uses_context and sol.steps[0].component == "baglam_modelleme"
        assert review_item(it, g, None).axis("baglam_islevselligi").score == 1.0


def test_second_strategy_is_real_not_a_restatement():
    for it in KAT:
        main, alt = it.solutions[0], it.solutions[1]
        assert main.strategy != alt.strategy, it.id
        core_alt = [s for s in alt.steps if not s.uses_context]
        core_main = [s for s in main.steps if not s.uses_context]
        assert [(s.before, s.after) for s in core_alt] != [(s.before, s.after) for s in core_main], it.id
        # tek adımda "ifade → cevap" sahte stratejisi yok
        assert not (len(core_alt) == 1 and core_alt[0].before == it.answer_expr and it.kind == "compute"), it.id
    assert len({it.solutions[1].strategy for it in KAT}) >= 35        # kavramlara özgü strateji çeşitliliği


def test_every_concept_is_enriched():
    assert {c.node for c in CONCEPTS} <= set(E)


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"\d+(?:[,/]\d+)?", s))


def test_hint_ladder_never_reveals_the_answer():
    for it in ITEMS:
        hints = hint_ladder(it)
        assert 1 <= len(hints) <= 3, it.id
        ans = it.correct.text
        allowed = _tokens(it.stem)
        for h in hints:
            if ans not in allowed:
                assert ans not in _tokens(h), (it.id, h)    # rastlantısal ara sonuç dahil
            assert f"x = {ans}" not in h and f"x={ans}" not in h


def test_explain_covers_every_option_and_video_is_math_checked():
    g = program_graph()
    for it in ITEMS[::7]:
        out = explain(it, chosen=0)
        assert out["dogru_index"] == it.answer_index and out["dogru_metin"] == it.correct.text
        assert len(out["siklar"]) == 4 and out["siklar"][0]["secilen"] is True
        for i, o in enumerate(out["siklar"]):
            assert o["neden"] and (o["dogru"] is (i == it.answer_index))
            if not o["dogru"]:
                assert o["metin"] in o["neden"]                         # yanlış sonucu adıyla açıklar
        assert len(out["cozumler"]) >= 2 and all(s["adimlar"] for s in out["cozumler"])
        parse_script(out["video"], g)                                   # video çözümündeki her denklem denk


def test_lessons_have_summary_and_after_video_checks():
    ids = {i.id: i for i in ITEMS}
    for d in catalog()["dersler"]:
        oz = d["ozet"]
        assert oz["kural"] and oz["adimlar"] and oz["ipucu"] and 1 <= len(oz["sik_hatalar"]) <= 3
        assert d["kontrol"] and all(k in ids and ids[k].node_id == d["node_id"] for k in d["kontrol"])
    kat_lessons = [d for d in catalog()["dersler"] if ids[d["kontrol"][0]].generator == "katalog:v2"]
    assert all([ids[k].difficulty for k in d["kontrol"]] == ["temel", "orta", "ileri"] for d in kat_lessons)


def _old_item() -> Item:
    st = Step("Topla", "2+3", "5", "islem")
    return Item(id="nat_order_ops-01", node_id="nat_order_ops", kind="compute", stem="2 + 3 kaçtır?",
                core_stem="2 + 3 kaçtır?", params={"a": Fraction(2)}, answer_expr="2+3",
                options=[Option("5", Fraction(5)), Option("6", Fraction(6), "M_NAT_ORDER_OPS_SOLDAN")], answer_index=0,
                solutions=[Solution("cebirsel", (st,)), Solution("tahmin_kontrol", (st,))],
                cognitive_level="uygulama", generator="katalog:v1")


def test_retire_archives_old_catalog_version(cstore):  # noqa: F811
    seed_content(cstore)
    old = _old_item()
    rep = review_item(ITEMS[0], program_graph(), None)
    cstore.put_content(ContentRecord(old, rep, state="yayinda"))
    assert any(i.id == old.id for i in cstore.published_items())
    assert retire_stale(cstore, {i.id for i in ITEMS}) == 1
    rec = cstore.get_content(old.id)
    assert rec is not None and rec.state == "arsiv"
    assert retire_stale(cstore, {i.id for i in ITEMS}) == 0
    assert len(cstore.published_items()) == len(ITEMS)


@pytest.fixture
def client(cstore):  # noqa: F811
    seed_content(cstore)
    app = create_app(store=cstore, editor_key="k", auth=True, auth_secret=b"s" * 32, mailer=OutboxSender(),
                     register_limit=1000, clock=lambda: datetime(2026, 3, 2, 12, tzinfo=UTC))
    c = TestClient(app)
    r = c.post("/auth/register", json={"role": "ogrenci", "email": "q@x.com", "password": PW, "name": "Can",
                                       "grade": 8, "birth_year": 2000})
    assert r.status_code == 201, r.text
    return c, {"Authorization": f"Bearer {r.json()['token']}"}, r.json()["hesap"]["id"]


def test_api_hints_solution_and_hint_policy(client):
    c, h, lid = client
    q = c.get(f"/learners/{lid}/next-item", headers=h).json()
    assert q["zorluk"] == "temel" and q["ipucu_sayisi"] >= 1 and q["yeni_nesil"] is False   # başlangıç: temel
    h1 = c.get(f"/learners/{lid}/items/{q['item_id']}/hints/1", headers=h)
    assert h1.status_code == 200 and h1.json()["metin"] and h1.json()["toplam"] == q["ipucu_sayisi"]
    assert c.get(f"/learners/{lid}/items/{q['item_id']}/hints/9", headers=h).status_code == 404
    assert c.get(f"/learners/{lid}/items/yok/hints/1", headers=h).status_code == 404
    item = next(i for i in ITEMS if i.id == q["item_id"])
    before = c.get(f"/learners/{lid}/mastery", headers=h).json().get(item.node_id)
    r = c.post(f"/learners/{lid}/attempts", headers=h, json={"item_id": item.id, "chosen_index": item.answer_index,
                                                              "duration_ms": 3000, "hints_used": 2}).json()
    assert r["correct"] is True and r["cozum"]["dogru_index"] == item.answer_index
    assert r["cozum"]["video"]["beats"] and len(r["cozum"]["siklar"]) == 4
    after = c.get(f"/learners/{lid}/mastery", headers=h).json().get(item.node_id)
    assert (after or 0.2) == pytest.approx(before or 0.2)             # ipucuyla doğru: ustalık artmaz
    wrong = (item.answer_index + 1) % 4
    r = c.post(f"/learners/{lid}/attempts", headers=h, json={"item_id": item.id, "chosen_index": wrong,
                                                              "duration_ms": 3000}).json()
    assert r["correct"] is False and r["cozum"]["siklar"][wrong]["secilen"] is True
    assert r["misconception"] == item.options[wrong].misconception
    one = c.get(f"/learners/{lid}/items/{item.id}", headers=h).json()
    assert one["item_id"] == item.id and "answer_index" not in one and one["kaynak"] == "ders"
    assert c.get(f"/learners/{lid}/items/{item.id}").status_code == 401


def test_unit_steps_equivalence_sanity():
    assert steps_equivalent("2*x=6", "x=3") and not steps_equivalent("2+2", "5")
