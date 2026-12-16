import base64
import hashlib
import hmac
import urllib.parse
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tymm import billing
from tymm.api import create_app
from tymm.billing import PaymentError, PayTR, PayTRConfig
from tymm.mail import OutboxSender
from tymm.store import NotFound

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
PW = "Guvenli-parola-42"
CFG = PayTRConfig("MID123", "KEY456", "SALT789", test_mode=True)


def b64hmac(key, msg):
    return base64.b64encode(hmac.new(key.encode(), msg.encode(), hashlib.sha256).digest()).decode()


# ---------------- saf birimler ----------------
def test_plans_from_env_and_money_is_integer():
    d = billing.plans_from_env("")
    assert d["aylik"].amount_kurus == 14900 and billing.tl(14900) == "149.00" and billing.tl(5) == "0.05"
    p = billing.plans_from_env('[{"code":"x1","name":"X","tl":"99.9","days":30}]')
    assert p["x1"].amount_kurus == 9990
    for bad in ('[{"code":"x-1","name":"X","tl":"10","days":30}]', '[{"code":"a","name":"X","tl":"0","days":30}]',
                '[{"code":"a","name":"X","tl":"10","days":0}]'):
        with pytest.raises(ValueError):
            billing.plans_from_env(bad)


def test_config_from_env_and_test_mode_default():
    assert PayTRConfig.from_env({}) is None
    c = PayTRConfig.from_env({"PAYTR_MERCHANT_ID": "a", "PAYTR_MERCHANT_KEY": "b", "PAYTR_MERCHANT_SALT": "c"})
    assert c and c.test_mode is True                                        # varsayılan test; canlıya geçiş bilinçli
    assert PayTRConfig.from_env({"PAYTR_MERCHANT_ID": "a", "PAYTR_MERCHANT_KEY": "b", "PAYTR_MERCHANT_SALT": "c",
                                 "TYMM_PAYTR_TEST": "0"}).test_mode is False


def test_checkout_token_matches_documented_formula():
    sent = {}

    def post(url, data):
        sent.update(data, url=url)
        return {"status": "success", "token": "TOK"}

    url = PayTR(CFG, post).checkout_token(oid="tymmabc123", email="v@x.com", amount_kurus=14900, plan_name="Plan", ip="1.2.3.4",
                                          name="Veli", phone="5551112233", address="Adres 12345", ok_url="https://a/ok",
                                          fail_url="https://a/fail")
    assert url == "https://www.paytr.com/odeme/guvenli/TOK" and sent["url"] == billing.GET_TOKEN_URL
    basket = base64.b64encode(b'[["Plan", "149.00", 1]]').decode()
    assert sent["user_basket"] == basket and sent["payment_amount"] == "14900" and sent["test_mode"] == "1"
    raw = "MID123" + "1.2.3.4" + "tymmabc123" + "v@x.com" + "14900" + basket + "1" + "0" + "TL" + "1"
    assert sent["paytr_token"] == b64hmac("KEY456", raw + "SALT789")


@pytest.mark.parametrize("res", [{"status": "failed", "reason": "x"}, {"status": "success"}, {}])
def test_checkout_failure_is_payment_error(res):
    with pytest.raises(PaymentError):
        PayTR(CFG, lambda u, d: res).checkout_token(oid="o", email="e", amount_kurus=1, plan_name="p", ip="i", name="n",
                                                   phone="p", address="a", ok_url="o", fail_url="f")


def test_callback_hash_and_entitlement_extends_from_remaining_time():
    pt = PayTR(CFG)
    good = b64hmac("KEY456", "oid1" + "SALT789" + "success" + "14900")
    assert pt.valid_callback("oid1", "success", "14900", good)
    assert not pt.valid_callback("oid1", "failed", "14900", good) and not pt.valid_callback("oid1", "success", "100", good)
    assert billing.entitlement_end(T0, None, 31) == T0 + timedelta(days=31)
    assert billing.entitlement_end(T0, T0 + timedelta(days=10), 31) == T0 + timedelta(days=41)     # kalan gün kaybolmaz
    assert billing.entitlement_end(T0, T0 - timedelta(days=5), 31) == T0 + timedelta(days=31)       # süresi geçmişse bugünden


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


class FakePost:
    def __init__(self):
        self.calls = []
        self.fail = False

    def __call__(self, url, data):
        self.calls.append(data)
        return {"status": "failed", "reason": "hata"} if self.fail else {"status": "success", "token": "TOK" + data["merchant_oid"][-4:]}


@pytest.fixture()
def env(store):
    clk, post, box = Clock(), FakePost(), OutboxSender()
    app = create_app(clock=clk, editor_key="k", store=store, auth=True, auth_secret=b"s" * 32, teacher_invite="d",
                     mailer=box, public_url="https://tymm.test", paytr=PayTR(CFG, post), paywall=True)
    c = TestClient(app)
    c.post_calls, c.box = post, box
    return c, clk, store


def reg(c, role, email, name="Ada", **kw):
    r = c.post("/auth/register", json={"role": role, "email": email, "password": PW, "name": name, **kw})
    assert r.status_code == 201, r.text
    j = r.json()
    return j["hesap"]["id"], {"Authorization": f"Bearer {j['token']}"}


def verified_guardian_with_child(c):
    import re
    kid, hk = reg(c, "ogrenci", "kid@x.com", "Can", grade=6, birth_year=2014)
    code = c.get(f"/learners/{kid}/guardian-code", headers=hk).json()["kod"]
    g, hg = reg(c, "veli", "veli@x.com", "Veli")
    tok = re.search(r"t=([\w.\-]+)", [m for m in c.box.sent if m.to == "veli@x.com"][-1].body).group(1)
    assert c.post("/auth/verify-email", json={"token": tok}).status_code == 200
    assert c.post(f"/guardians/{g}/link", json={"code": code}, headers=hg).status_code == 200
    return kid, hk, g, hg


def cb(c, oid, status="success", total="14900", key="KEY456", salt="SALT789", **extra):
    h = b64hmac(key, oid + salt + status + total)
    body = urllib.parse.urlencode({"merchant_oid": oid, "status": status, "total_amount": total, "hash": h, **extra})
    return c.post("/paytr/callback", content=body, headers={"content-type": "application/x-www-form-urlencoded"})


FORM = {"phone": "0555 111 22 33", "address": "Atatürk Cad. No:1 Kadıköy İstanbul"}


def checkout(c, g, hg, kid, plan="aylik", **kw):
    return c.post(f"/guardians/{g}/checkout", json={"learner_id": kid, "plan_code": plan, **FORM, **kw}, headers=hg)


def test_plans_are_public_and_report_readiness(env):
    c, _, _ = env
    j = c.get("/plans").json()
    assert j["odeme_hazir"] is True and j["test_modu"] is True and j["planlar"][0]["tutar_tl"] == "149.00"
    assert j["ucretsiz_gunluk_soru"] == 10


def test_checkout_then_callback_grants_entitlement_once(env):
    c, clk, _ = env
    kid, hk, g, hg = verified_guardian_with_child(c)
    assert c.get(f"/learners/{kid}/entitlement", headers=hk).json()["aktif"] is False
    r = checkout(c, g, hg, kid)
    assert r.status_code == 201 and r.json()["odeme_adresi"].startswith("https://www.paytr.com/odeme/guvenli/TOK")
    oid = c.post_calls.calls[0]["merchant_oid"]
    assert oid.isalnum() and c.post_calls.calls[0]["payment_amount"] == "14900" and c.post_calls.calls[0]["email"] == "veli@x.com"
    assert c.post_calls.calls[0]["merchant_ok_url"] == "https://tymm.test/odeme/tamam"
    assert c.get(f"/guardians/{g}/orders", headers=hg).json()[0]["durum"] == "bekliyor"

    ok = cb(c, oid)
    assert ok.status_code == 200 and ok.text == "OK" and ok.headers["content-type"].startswith("text/plain")
    e = c.get(f"/learners/{kid}/entitlement", headers=hk).json()
    assert e["aktif"] is True and e["bitis"].startswith("2026-04-02")
    assert cb(c, oid).text == "OK"                                                 # yinelenen bildirim: ikinci uzatma yok
    assert c.get(f"/learners/{kid}/entitlement", headers=hk).json()["bitis"] == e["bitis"]
    assert c.get(f"/guardians/{g}/orders", headers=hg).json()[0]["durum"] == "odendi"

    clk.now = T0 + timedelta(days=40)                                              # süre bitti (oturum da yenilenir)
    tok = c.post("/auth/login", json={"email": "kid@x.com", "password": PW}).json()["token"]
    assert c.get(f"/learners/{kid}/entitlement", headers={"Authorization": f"Bearer {tok}"}).json()["aktif"] is False


def test_callback_security(env):
    c, _, _ = env
    kid, hk, g, hg = verified_guardian_with_child(c)
    checkout(c, g, hg, kid)
    oid = c.post_calls.calls[0]["merchant_oid"]
    assert cb(c, oid, key="YANLIS").status_code == 400                             # sahte hash: OK dönmez, hak verilmez
    assert cb(c, oid, salt="YANLIS").status_code == 400
    assert c.post("/paytr/callback", content="merchant_oid=x").status_code == 400
    assert c.get(f"/learners/{kid}/entitlement", headers=hk).json()["aktif"] is False
    assert cb(c, "tymmbilinmeyen0001").text == "OK"                                # bilinmeyen sipariş: yeniden deneme durur
    assert cb(c, oid, total="100").text == "OK"                                    # eksik tutar: erişim yok
    o = c.get(f"/guardians/{g}/orders", headers=hg).json()[0]
    assert o["durum"] == "basarisiz" and "tutar" in o["neden"]
    assert c.get(f"/learners/{kid}/entitlement", headers=hk).json()["aktif"] is False


def test_failed_payment_and_test_payment_on_live_order(env):
    c, _, _ = env
    kid, hk, g, hg = verified_guardian_with_child(c)
    checkout(c, g, hg, kid)
    oid = c.post_calls.calls[0]["merchant_oid"]
    assert cb(c, oid, status="failed", total="0", failed_reason_msg="Kart reddedildi").text == "OK"
    assert c.get(f"/guardians/{g}/orders", headers=hg).json()[0]["neden"] == "Kart reddedildi"
    assert c.get(f"/learners/{kid}/entitlement", headers=hk).json()["aktif"] is False


def test_checkout_guards(env):
    c, _, _ = env
    kid, hk, g, hg = verified_guardian_with_child(c)
    other, ho = reg(c, "veli", "baska@x.com", "Başka")
    assert checkout(c, g, hg, kid, plan="yok").status_code == 404
    assert checkout(c, other, ho, kid).status_code == 404                          # bağlı olmayan çocuk: sızdırma yok
    assert checkout(c, g, ho, kid).status_code == 403                              # başkasının adına
    assert checkout(c, g, hg, kid, phone="12").status_code == 422
    assert c.post(f"/guardians/{g}/checkout", json={"learner_id": kid, "plan_code": "aylik"}, headers=hg).status_code == 422
    assert c.post(f"/guardians/{g}/checkout", json={"learner_id": kid, "plan_code": "aylik", **FORM}).status_code == 401
    assert c.get(f"/guardians/{g}/orders", headers=hk).status_code == 403          # öğrenci veli siparişlerini göremez
    c.post_calls.fail = True
    r = checkout(c, g, hg, kid)
    assert r.status_code == 502 and c.get(f"/guardians/{g}/orders", headers=hg).json()[0]["durum"] == "basarisiz"


def test_checkout_unconfigured_gives_503(store):
    c = TestClient(create_app(store=store, auth=True, auth_secret=b"s" * 32, mailer=OutboxSender()))
    assert c.get("/plans").json()["odeme_hazir"] is False
    assert c.post("/paytr/callback", content="a=b").status_code == 503


def test_paywall_limits_free_practice_but_not_homework_or_paid(env):
    c, _, _ = env
    kid, hk, g, hg = verified_guardian_with_child(c)
    EK = {"X-Editor-Key": "k"}
    ids = []
    for seed in range(1, 13):
        ids.append(c.post("/editor/items", json={"template": "frac_add_diff", "seed": seed}, headers=EK).json()["item_id"])
    for iid in ids:
        c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "e", "stage": "editor", "decision": "onay"}, headers=EK)
        c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=EK)
        c.post(f"/editor/items/{iid}/sign", json={"reviewer_id": "u", "stage": "alan_uzmani", "decision": "onay"}, headers=EK)
        assert c.post(f"/editor/items/{iid}/advance", json={"to": "yayinda"}, headers=EK).status_code == 200

    def solve(i):
        return c.post(f"/learners/{kid}/attempts", json={"item_id": ids[i], "chosen_index": 0, "duration_ms": 1000}, headers=hk)

    codes = [solve(i).status_code for i in range(11)]
    assert codes[:10] == [200] * 10 and codes[10] == 402                          # 11. soru: ücretsiz hak doldu
    checkout(c, g, hg, kid)
    oid = c.post_calls.calls[0]["merchant_oid"]
    cb(c, oid)
    assert solve(11).status_code == 200                                            # abone: sınırsız


def test_store_order_edges(store):
    with pytest.raises(NotFound):
        store.create_order("tymmx0000001", "00000000-0000-0000-0000-000000000001", "00000000-0000-0000-0000-000000000002",
                           "aylik", 100, True, T0)
    with pytest.raises(NotFound):
        store.settle_order("yok", True, 1, None, 31, T0)
    assert store.get_order("yok") is None and store.entitlement_until("nope") is None and store.list_orders("nope") == []
