import re
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient

from tymm import auth as authn
from tymm.api import create_app
from tymm.mail import OutboxSender

T0 = datetime(2026, 3, 2, 12, 0, tzinfo=UTC)
PW = "Guvenli-parola-42"


# ---------------- saf birimler ----------------
def test_password_hash_roundtrip_and_unknown_account_costs_same():
    h = authn.hash_password(PW)
    assert h != authn.hash_password(PW)                       # tuzlu
    assert authn.verify_password(PW, h) and not authn.verify_password(PW + "x", h)
    assert not authn.verify_password(PW, None)                # hesap yok: False (sahte hash çalışır)
    assert not authn.verify_password(PW, "bozuk$hash")


@pytest.mark.parametrize("pw,ok", [("kisa", False), ("1234567890123", False), ("aaaaaaaaaaaa", False),
                                   ("x" * 129, False), (PW, True)])
def test_password_policy(pw, ok):
    assert (authn.password_problem(pw) is None) is ok


def test_signer_tamper_purpose_expiry():
    now = [1000.0]
    sg = authn.Signer(b"0123456789abcdef", lambda: now[0])
    t = sg.issue("u1", "ogrenci", "session", 60)
    assert sg.verify(t, "session").sub == "u1"
    with pytest.raises(authn.TokenError):
        sg.verify(t, "guardian-link")                          # başka amaçla kullanılamaz
    body, sig = t.split(".")
    for bad in (f"{body}.{sig[:-2]}AA", f"{body[:-2]}AA.{sig}", "x", "", "a.b.c"):
        with pytest.raises(authn.TokenError):
            sg.verify(bad, "session")
    now[0] += 61
    with pytest.raises(authn.TokenError):
        sg.verify(t, "session")
    with pytest.raises(authn.TokenError):
        authn.Signer(b"0123456789abcdef").verify(sg.issue("u", "r", "session", 99), "session")  # başka anahtar
    with pytest.raises(ValueError):
        authn.Signer(b"kisa")


def test_limiter_window():
    now = [0.0]
    lim = authn.LoginLimiter(lambda: now[0])
    for _ in range(authn.MAX_FAILS):
        assert not lim.blocked("k")
        lim.fail("k")
    assert lim.blocked("k") and not lim.blocked("baska")
    now[0] += authn.FAIL_WINDOW + 1
    assert not lim.blocked("k")
    lim.fail("k")
    lim.ok("k")
    assert not lim.blocked("k")


# ---------------- API (bellek + PostgreSQL) ----------------
class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now


@pytest.fixture()
def env(store):
    clk = Clock()
    box = OutboxSender()
    app = create_app(clock=clk, editor_key="k", store=store, auth=True, auth_secret=b"s" * 32,
                     teacher_invite="davet-kodu", mailer=box, public_url="https://tymm.test")
    c = TestClient(app)
    c.outbox = box          # type: ignore[attr-defined]
    return c, clk, app


def token_from_mail(c, to, subject_part):
    mails = [m for m in c.outbox.sent if m.to == to and subject_part in m.subject]
    assert mails, f"{to} için {subject_part} e-postası yok"
    m = re.search(r"#/[a-z-]+\?t=([\w.\-]+)", mails[-1].body)
    assert m and mails[-1].body.count("https://tymm.test/app/#/") == 1
    return m.group(1)


def verify(c, email):
    r = c.post("/auth/verify-email", json={"token": token_from_mail(c, email, "doğrula")})
    assert r.status_code == 200, r.text


def reg(c, role, email, name="Ada", **kw):
    body = {"role": role, "email": email, "password": PW, "name": name, **kw}
    r = c.post("/auth/register", json=body)
    assert r.status_code == 201, r.text
    j = r.json()
    return j["hesap"]["id"], {"Authorization": f"Bearer {j['token']}"}


def student(c, email, birth=2014, name="Ada"):
    return reg(c, "ogrenci", email, name, grade=6, birth_year=birth)


def teacher(c, email="o@x.com"):
    return reg(c, "ogretmen", email, "Ayşe", invite="davet-kodu")


def test_register_login_me_and_generic_errors(env):
    c, _, _ = env
    lid, h = student(c, "Ada@Okul.com", 2000)
    assert c.get("/auth/me", headers=h).json() == {"id": lid, "rol": "ogrenci", "ad": "Ada", "sinif": 6, "aktif": True,
                                                         "eposta_dogrulandi": False}
    ok = c.post("/auth/login", json={"email": "ada@okul.COM", "password": PW})
    assert ok.status_code == 200 and ok.json()["hesap"]["id"] == lid        # e-posta büyük/küçük harfsiz
    assert "password" not in ok.text and "hash" not in ok.text.lower()
    bad_pw = c.post("/auth/login", json={"email": "ada@okul.com", "password": "yanlis-parola-1"})
    no_user = c.post("/auth/login", json={"email": "yok@okul.com", "password": "yanlis-parola-1"})
    assert bad_pw.status_code == no_user.status_code == 401 and bad_pw.json() == no_user.json()


def test_register_validation_and_duplicates(env):
    c, _, _ = env
    student(c, "a@x.com")
    dup = c.post("/auth/register", json={"role": "veli", "email": "A@X.com", "password": PW, "name": "V"})
    assert dup.status_code == 409
    assert c.post("/auth/register", json={"role": "veli", "email": "bozuk", "password": PW, "name": "V"}).status_code == 422
    assert c.post("/auth/register", json={"role": "veli", "email": "v@x.com", "password": "123",
                                          "name": "V"}).status_code == 422
    assert c.post("/auth/register", json={"role": "ogrenci", "email": "s@x.com", "password": PW,
                                          "name": "S"}).status_code == 422         # sınıf/doğum yılı yok
    for invite in (None, "yanlis"):
        r = c.post("/auth/register", json={"role": "ogretmen", "email": "t@x.com", "password": PW, "name": "T",
                                           "invite": invite})
        assert r.status_code == 403
    assert c.post("/auth/register", json={"role": "yonetici", "email": "y@x.com", "password": PW,
                                          "name": "Y"}).status_code == 422          # rol yükseltme yok


def test_login_lockout_then_expires(env):
    c, clk, _ = env
    student(c, "a@x.com")
    for _ in range(authn.MAX_FAILS):
        assert c.post("/auth/login", json={"email": "a@x.com", "password": "yanlis-parola-1"}).status_code == 401
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 429   # doğru parola da kilitli
    clk.now += timedelta(seconds=authn.FAIL_WINDOW + 1)
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 200


def test_every_route_denies_anonymous_by_default(env):
    c, _, app = env
    public = {"/healthz", "/auth/login", "/auth/register", "/curriculum/nodes", "/auth/verify-email",
              "/auth/password-reset/request", "/auth/password-reset/confirm", "/plans", "/paytr/callback",
              "/odeme/tamam", "/odeme/basarisiz"}
    own_key = ("/editor", "/tutors", "/sos/")
    checked = 0
    for r in app.routes:
        if not isinstance(r, APIRoute) or r.path in public or r.path.startswith(own_key):
            continue
        path = re.sub(r"\{[^}]+\}", "00000000-0000-0000-0000-000000000000", r.path)
        for m in r.methods - {"HEAD", "OPTIONS"}:
            assert c.request(m, path, json={}).status_code == 401, (m, r.path)
            checked += 1
    assert checked > 30
    for bad in ("Bearer x", "Basic abc", "Bearer "):
        assert c.get("/auth/me", headers={"Authorization": bad}).status_code == 401


def test_roles_are_isolated(env):
    c, _, _ = env
    a, ha = student(c, "a@x.com", 2000, "Ada")
    b, hb = student(c, "b@x.com", 2000, "Bora")
    g, hg = reg(c, "veli", "g@x.com", "Veli")
    _, ht = teacher(c)
    assert c.get(f"/learners/{a}/mastery", headers=ha).status_code == 200
    assert c.get(f"/learners/{a}/mastery", headers=hb).status_code == 403          # başkasının verisi
    assert c.get(f"/learners/{a}/mastery", headers=hg).status_code == 403
    assert c.get(f"/learners/{a}/mastery", headers=ht).status_code == 403
    assert c.get(f"/guardians/{g}/children", headers=ha).status_code == 403
    assert c.get(f"/guardians/{b}/children", headers=hg).status_code == 403
    assert c.post("/classrooms", json={"name": "x", "teacher_name": "y", "grade": 6}, headers=ha).status_code == 403
    assert c.post("/classrooms", json={"name": "x", "teacher_name": "y", "grade": 6}, headers=hg).status_code == 403
    assert c.post("/learners", json={"name": "z", "grade": 6, "birth_year": 2014}, headers=ha).status_code == 403
    assert c.post(f"/learners/{a}/guardian-approval", headers=ha).status_code == 404   # kendi kendine onay yok


def test_session_expiry_and_token_purpose(env):
    c, clk, _ = env
    a, ha = student(c, "a@x.com", 2000)
    code = c.get(f"/learners/{a}/guardian-code", headers=ha).json()["kod"]
    g, hg = reg(c, "veli", "g@x.com", "Veli")
    verify(c, "g@x.com")
    assert c.post(f"/guardians/{g}/link", json={"code": ha["Authorization"][7:]}, headers=hg).status_code == 422
    assert c.get("/auth/me", headers={"Authorization": f"Bearer {code}"}).status_code == 401   # kod oturum olmaz
    clk.now += timedelta(seconds=authn.SESSION_TTL + 1)
    assert c.get(f"/learners/{a}/mastery", headers=ha).status_code == 401


def test_minor_guardian_link_flow_and_weekly_report(env):
    c, clk, _ = env
    kid, hk = student(c, "kid@x.com", 2014)
    assert c.get("/auth/me", headers=hk).json()["aktif"] is False
    assert c.get(f"/learners/{kid}/mastery", headers=hk).status_code == 403          # onay yok: veri işlenmez
    code = c.get(f"/learners/{kid}/guardian-code", headers=hk).json()["kod"]

    g, hg = reg(c, "veli", "veli@x.com", "Veli")
    other, ho = reg(c, "veli", "baska@x.com", "Başka")
    assert c.post(f"/guardians/{g}/link", json={"code": code}, headers=hg).status_code == 403   # e-posta doğrulanmadı
    verify(c, "veli@x.com")
    verify(c, "baska@x.com")
    assert c.get(f"/guardians/{g}/children", headers=hg).json() == []
    assert c.get(f"/guardians/{g}/children/{kid}/weekly", headers=hg).status_code == 404
    r = c.post(f"/guardians/{g}/link", json={"code": code}, headers=hg)
    assert r.status_code == 200 and r.json()["ogrenci"]["id"] == kid
    assert c.post(f"/guardians/{g}/link", json={"code": code}, headers=hg).status_code == 200   # eşgüçlü
    assert c.post(f"/guardians/{g}/link", json={"code": "x" * 40}, headers=hg).status_code == 422
    assert c.post(f"/guardians/{other}/link", json={"code": code}, headers=hg).status_code == 403  # başkası adına bağlama

    assert c.get("/auth/me", headers=hk).json()["aktif"] is True
    assert c.get(f"/learners/{kid}/mastery", headers=hk).status_code == 200
    assert [x["id"] for x in c.get(f"/guardians/{g}/children", headers=hg).json()] == [kid]
    rep = c.get(f"/guardians/{g}/children/{kid}/weekly", headers=hg)
    assert rep.status_code == 200 and rep.json()["ogrenci"]["id"] == kid
    assert c.get(f"/guardians/{other}/children/{kid}/weekly", headers=ho).status_code == 404
    other_code = c.post(f"/guardians/{other}/link", json={"code": code}, headers=ho)    # ikinci veli
    assert other_code.status_code == 200
    assert [x["id"] for x in c.get(f"/guardians/{other}/children", headers=ho).json()] == [kid]
    stale = c.get(f"/learners/{kid}/guardian-code", headers=hk).json()["kod"]
    clk.now += timedelta(days=8)                                                      # kodun süresi (7 gün) doldu
    hg2 = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "veli@x.com", "password": PW}).json()["token"]}
    assert c.post(f"/guardians/{g}/link", json={"code": stale}, headers=hg2).status_code == 422


def test_teacher_ownership_join_code_and_no_manual_members(env):
    c, _, _ = env
    _, h1 = teacher(c, "t1@x.com")
    _, h2 = teacher(c, "t2@x.com")
    cid = c.post("/classrooms", json={"name": "6-A", "teacher_name": "Ayşe", "grade": 6}, headers=h1).json()["id"]
    for path in ("", "/heatmap", "/misconceptions", "/assignments", "/join-code"):
        assert c.get(f"/classrooms/{cid}{path}", headers=h2).status_code == 404, path    # başka öğretmenin sınıfı
        assert c.get(f"/classrooms/{cid}{path}", headers=h1).status_code == 200, path
    kid, hk = student(c, "k@x.com", 2000)
    assert c.post(f"/classrooms/{cid}/members", json={"learner_ids": [kid]}, headers=h1).status_code == 404
    code = c.get(f"/classrooms/{cid}/join-code", headers=h1).json()["kod"]
    r = c.post(f"/learners/{kid}/classrooms/join", json={"code": code}, headers=hk)
    assert r.status_code == 200 and r.json()["sinif"]["ad"] == "6-A"
    assert c.post(f"/learners/{kid}/classrooms/join", json={"code": code}, headers=hk).status_code == 200
    assert c.get(f"/classrooms/{cid}", headers=h1).json()["ogrenciler"] == [kid]
    assert [x["id"] for x in c.get("/classrooms", headers=h1).json()] == [cid]
    assert c.get("/classrooms", headers=h2).json() == []
    assert c.post(f"/learners/{kid}/classrooms/join", json={"code": "y" * 30}, headers=hk).status_code == 422
    heat = c.get(f"/classrooms/{cid}/heatmap", headers=h1).json()
    assert [r["ad"] for r in heat["satirlar"]] == ["Ada"]


def test_auth_off_keeps_legacy_endpoints(store):
    c = TestClient(create_app(auth=False, store=store))
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 404
    assert c.post("/learners", json={"name": "A", "grade": 6, "birth_year": 2000}).status_code == 201


def test_email_verification_flow(env):
    c, _, _ = env
    _, h = reg(c, "veli", "v@x.com", "Veli")
    assert c.get("/auth/me", headers=h).json()["eposta_dogrulandi"] is False
    tok = token_from_mail(c, "v@x.com", "doğrula")
    assert c.post("/auth/verify-email", json={"token": "x" * 20}).status_code == 422
    assert c.post("/auth/verify-email", json={"token": h["Authorization"][7:]}).status_code == 422   # oturum jetonu olmaz
    assert c.post("/auth/verify-email", json={"token": tok}).status_code == 200
    assert c.post("/auth/verify-email", json={"token": tok}).status_code == 200                       # eşgüçlü
    assert c.get("/auth/me", headers=h).json()["eposta_dogrulandi"] is True
    assert c.post("/auth/verify-email/send", headers=h).json() == {"dogrulandi": True}
    n = len(c.outbox.sent)
    assert c.post("/auth/verify-email/send", headers=h).status_code == 200 and len(c.outbox.sent) == n   # tekrar mail yok


def test_verification_resend_is_rate_limited(env):
    c, _, _ = env
    _, h = reg(c, "veli", "v@x.com", "Veli")
    codes = [c.post("/auth/verify-email/send", headers=h).status_code for _ in range(authn.MAX_FAILS + 1)]
    assert codes[:authn.MAX_FAILS] == [200] * authn.MAX_FAILS and codes[-1] == 429


def test_password_reset_flow_revokes_sessions_and_is_single_use(env):
    c, _, _ = env
    _, h = student(c, "a@x.com", 2000)
    unknown = c.post("/auth/password-reset/request", json={"email": "yok@x.com"})
    known = c.post("/auth/password-reset/request", json={"email": "A@X.com"})
    assert unknown.status_code == known.status_code == 202 and unknown.json() == known.json()   # sızıntı yok
    assert [m.to for m in c.outbox.sent if "sıfırlama" in m.subject] == ["a@x.com"]
    tok = token_from_mail(c, "a@x.com", "sıfırlama")

    assert c.post("/auth/password-reset/confirm", json={"token": tok, "password": "kisa"}).status_code == 422
    assert c.post("/auth/password-reset/confirm", json={"token": h["Authorization"][7:],
                                                        "password": "Yeni-parola-77"}).status_code == 422
    ok = c.post("/auth/password-reset/confirm", json={"token": tok, "password": "Yeni-parola-77"})
    assert ok.status_code == 200
    assert c.post("/auth/password-reset/confirm", json={"token": tok, "password": "Baska-parola-88"}).status_code == 422
    assert c.get("/auth/me", headers=h).status_code == 401                          # eski oturum düştü
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 401
    login = c.post("/auth/login", json={"email": "a@x.com", "password": "Yeni-parola-77"})
    assert login.status_code == 200 and login.json()["hesap"]["eposta_dogrulandi"] is True


def test_reset_link_expires_and_requests_are_limited(env):
    c, clk, _ = env
    student(c, "a@x.com", 2000)
    c.post("/auth/password-reset/request", json={"email": "a@x.com"})
    tok = token_from_mail(c, "a@x.com", "sıfırlama")
    clk.now += timedelta(seconds=authn.RESET_TTL + 1)
    assert c.post("/auth/password-reset/confirm", json={"token": tok, "password": "Yeni-parola-77"}).status_code == 422
    for _ in range(10):
        assert c.post("/auth/password-reset/request", json={"email": "a@x.com"}).status_code == 202
    assert len([m for m in c.outbox.sent if "sıfırlama" in m.subject]) == 1 + authn.MAX_FAILS   # posta bombası yok


def test_logout_all_revokes_every_session(env):
    c, _, _ = env
    _, h1 = student(c, "a@x.com", 2000)
    h2 = {"Authorization": "Bearer " + c.post("/auth/login", json={"email": "a@x.com", "password": PW}).json()["token"]}
    assert c.get("/auth/me", headers=h2).status_code == 200
    assert c.post("/auth/logout-all", headers=h1).status_code == 200
    assert c.get("/auth/me", headers=h1).status_code == 401 and c.get("/auth/me", headers=h2).status_code == 401
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 200


# ---------------- güvenlik denetimi: kayıt sınırı, KVKK, başlıklar ----------------
def test_register_rate_limited_per_ip(store):
    app = create_app(clock=Clock(), editor_key="k", store=store, auth=True, auth_secret=b"s" * 32,
                     mailer=OutboxSender(), public_url="https://tymm.test", register_limit=3)
    c = TestClient(app)
    for i in range(3):
        assert c.post("/auth/register", json={"role": "veli", "email": f"v{i}@x.com", "password": PW,
                                              "name": "V"}).status_code == 201
    r = c.post("/auth/register", json={"role": "veli", "email": "v9@x.com", "password": PW, "name": "V"})
    assert r.status_code == 429
    spoof = c.post("/auth/register", headers={"X-Forwarded-For": "9.9.9.9"},
                   json={"role": "veli", "email": "v8@x.com", "password": PW, "name": "V"})
    assert spoof.status_code == 429                              # sahte başlık sınırı aşamaz


def test_security_headers_hsts_and_body_limit(env):
    c, _, _ = env
    assert "max-age" in c.get("/healthz").headers["strict-transport-security"]
    big = c.post("/auth/login", content=b"x" * (300 * 1024), headers={"content-type": "application/json"})
    assert big.status_code == 413


def test_export_and_delete_account(env):
    c, _, _ = env
    lid, h = student(c, "a@x.com", 2000, "Ada")
    ex = c.get("/auth/me/export", headers=h)
    assert ex.status_code == 200 and ex.json()["hesap"]["id"] == lid and "hash" not in ex.text.lower()
    assert c.request("DELETE", "/auth/me", json={"password": "yanlis-parola-1"}, headers=h).status_code == 403
    assert c.request("DELETE", "/auth/me", json={"password": PW}, headers=h).json() == {"silindi": True}
    assert c.get("/auth/me", headers=h).status_code == 401                       # oturum düştü
    assert c.post("/auth/login", json={"email": "a@x.com", "password": PW}).status_code == 401
    student(c, "a@x.com", 2000, "Yeni")                                          # e-posta yeniden kullanılabilir
    _gid, hg = reg(c, "veli", "g@x.com", "Veli")
    assert c.get("/auth/me/export", headers=hg).json()["cocuklar"] == []
    assert c.request("DELETE", "/auth/me", json={"password": PW}, headers=hg).status_code == 200
