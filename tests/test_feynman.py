from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.feynman import RuleEvaluator

KEY = {"X-Editor-Key": "k"}
GOOD = ("Paydaları farklı iki kesri toplamak için önce ortak payda buluruz. Her kesri genişletiriz, yani pay ve "
        "paydayı aynı sayıyla çarparız. Bu bir denk kesir olur, değeri değişmez. Paydalar eşit olunca payları "
        "toplarız, payda aynı kalır. Örneğin 1/2 + 1/3 = 5/6 olur.")
PARTS = "Payları toplarız, paydaları da toplarız. Mesela 1/2 + 1/3 = 2/5 olur. Bu çok kolay bir işlemdir bence gerçekten."
EQ = ("Denklemde x'i yalnız bırakmak için ters işlem yaparız. Eşitliğin iki tarafına aynı işlemi yaparız, terazi "
      "gibi. Önce sabiti çıkarırız sonra katsayıya böleriz. Örnek: 3x + 4 = 19 ise x = 5 olur. Yerine koyup kontrol "
      "ederiz. Tek adım denklem gibi düşün. Sabit karşıya geçince işareti değişir.")
E = RuleEvaluator()


def test_good_explanation_passes():
    a = E.evaluate("frac_add_diff", GOOD)
    assert a.passed and a.scores["kavram_dogrulugu"] == 1.0 and a.scores["ornek_kullanimi"] == 1.0
    assert a.gaps == [] and a.questions == []


def test_misconception_detected_from_text_and_from_wrong_example():
    a = E.evaluate("frac_add_diff", PARTS)
    assert not a.passed and a.scores["kavram_dogrulugu"] <= 0.4
    assert {g.code for g in a.gaps if g.kind == "yanilgi"} == {"M_FRAC_ADD_PARTS"}
    assert a.examples[0].misconception == "M_FRAC_ADD_PARTS"     # 2/5 tam olarak bu kuralın ürettiği değer
    assert "Yarım ile yarım" in a.questions[0] and len(a.questions) <= 2


def test_negated_statement_is_not_a_misconception():
    a = E.evaluate("frac_add_diff", GOOD + " Paydaları toplamayız, çünkü parça büyüklüğü değişmez.")
    assert a.passed and not [g for g in a.gaps if g.kind == "yanilgi"]


def test_arithmetic_slip_is_wrong_not_misconception():
    a = E.evaluate("frac_add_diff", GOOD.replace("5/6", "7/6"))
    assert not a.passed
    assert any(g.kind == "yanlis" for g in a.gaps) and not any(g.kind == "yanilgi" for g in a.gaps)


def test_no_example_and_too_short():
    a = E.evaluate("frac_add_diff", "Ortak payda bul, topla.")
    codes = {g.code for g in a.gaps}
    assert {"ornek_yok", "kisa"} <= codes and not a.passed


def test_equation_example_checked_and_sign_misconception_named():
    assert E.evaluate("eq_two_step", EQ).passed
    bad = E.evaluate("eq_two_step", EQ.replace("x = 5", "x = 23/3"))
    assert not bad.passed and bad.examples[0].misconception == "M_EQ_SIGN"


def test_turkish_casing_and_input_bound():
    assert E.evaluate("frac_add_diff", GOOD.upper().replace("I", "I")).scores["kavram_dogrulugu"] >= 0.75
    E.evaluate("frac_add_diff", "1/2 + " * 5000)   # sınırlı girdi: hızlı döner, hata atmaz


def test_unknown_node_raises():
    with pytest.raises(KeyError):
        E.evaluate("int_ops", GOOD)


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self):
        self.now = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.now


@pytest.fixture()
def c(store):
    return TestClient(create_app(auth=False, clock=Clock(), editor_key="k", store=store))


def adult(c):
    return c.post("/learners", json={"name": "A", "grade": 7, "birth_year": 2000}).json()["id"]


def publish(c, template="frac_add_diff", seed=1):
    iid = c.post("/editor/items", json={"template": template, "seed": seed}, headers=KEY).json()["item_id"]
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "e", "stage": "editor", "decision": "onay"}, headers=KEY)
    c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY)
    c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": "alan_uzmani", "decision": "onay"},
           headers=KEY)
    c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=KEY)
    return iid


def master(c, lid, iid):
    item = c.get(f"/learners/{lid}/next-item").json()
    assert item["item_id"] == iid
    for idx in range(4):   # doğru şıkkı bul
        r = c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": idx, "duration_ms": 10}).json()
        if r["correct"]:
            break
    p = c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"]
    while p < 0.8:     # eşiği az farkla geç: bonus görünür kalsın (1,0'a doymasın)
        p = c.post(f"/learners/{lid}/attempts", json={"item_id": iid, "chosen_index": idx, "duration_ms": 10}).json()[
            "p_known"]
    return c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"]


def test_session_flow_questions_then_pass_with_bonus(c):
    iid, lid = publish(c), None
    lid = adult(c)
    p_before = master(c, lid, iid)
    assert 0.8 <= p_before < 0.99
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert any(t["tur"] == "feynman" and t["dugum"] == "frac_add_diff" for t in plan["gorevler"])

    s = c.post(f"/learners/{lid}/feynman", json={"node_id": "frac_add_diff"})
    assert s.status_code == 201 and "iki yaş küçüğüm" in s.json()["turlar"][0]["metin"]
    sid = s.json()["id"]
    r1 = c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": PARTS, "duration_ms": 30000}).json()
    assert r1["durum"] == "acik" and r1["degerlendirme"]["sorular"] and r1["turlar"][-1]["rol"] == "yz"
    r2 = c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": GOOD + " Paydaları toplamayız.",
                                                               "duration_ms": 40000}).json()
    # birikmiş anlatımda yanlış örnek (2/5) hâlâ var: geçemez; dürüst değerlendirme
    assert r2["degerlendirme"]["gecti"] is False
    r3 = c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": "Düzeltiyorum.", "duration_ms": 1}).json()
    assert r3["durum"] == "tamamlandi" and r3["ustalik_bonusu"] == 0 and r3["aktif_sure_ms"] == 70001
    assert c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": "x", "duration_ms": 1}).status_code == 409

    s2 = c.post(f"/learners/{lid}/feynman", json={"node_id": "frac_add_diff"}).json()["id"]
    done = c.post(f"/learners/{lid}/feynman/{s2}/turns", json={"text": GOOD, "duration_ms": 60000}).json()
    assert done["durum"] == "tamamlandi" and done["degerlendirme"]["gecti"] and done["ustalik_bonusu"] > 0
    assert c.get(f"/learners/{lid}/mastery").json()["frac_add_diff"] > p_before
    cards = c.get(f"/learners/{lid}/teaching-cards").json()
    assert [x["id"] for x in cards] == [s2]
    assert c.get(f"/learners/{lid}/feynman/{s2}").json()["degerlendirme"]["toplam"] == done["degerlendirme"]["toplam"]
    plan = c.get(f"/learners/{lid}/plan/today", params={"minutes": 60}).json()
    assert not any(t["tur"] == "feynman" for t in plan["gorevler"])       # öğretti: tekrar önerilmez


def test_no_bonus_without_established_mastery(c):
    lid = adult(c)
    sid = c.post(f"/learners/{lid}/feynman", json={"node_id": "frac_add_diff"}).json()["id"]
    r = c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": GOOD, "duration_ms": 1}).json()
    assert r["degerlendirme"]["gecti"] and r["ustalik_bonusu"] == 0 and "pekiştir" in r["nedenler"][0]
    assert "frac_add_diff" not in c.get(f"/learners/{lid}/mastery").json()


def test_feynman_guards(c):
    lid = adult(c)
    assert c.post(f"/learners/{lid}/feynman", json={"node_id": "int_ops"}).status_code == 422
    assert c.post(f"/learners/{lid}/feynman/yok/turns", json={"text": "a", "duration_ms": 1}).status_code == 404
    other = adult(c)
    sid = c.post(f"/learners/{lid}/feynman", json={"node_id": "eq_two_step"}).json()["id"]
    assert c.get(f"/learners/{other}/feynman/{sid}").status_code == 404          # başkasının oturumu
    assert c.post(f"/learners/{lid}/feynman/{sid}/turns", json={"text": "", "duration_ms": 1}).status_code == 422
    kid = c.post("/learners", json={"name": "K", "grade": 6, "birth_year": 2015}).json()["id"]
    assert c.post(f"/learners/{kid}/feynman", json={"node_id": "eq_two_step"}).status_code == 403
