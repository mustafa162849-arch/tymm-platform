"""HTTP API: editör hattı (üret, imzala, yayınla) ve öğrenci döngüsü (ustalık, tekrar, plan, bildirim).

Depolama `Store` arayüzüyle soyutlanır: TYMM_DATABASE_URL + TYMM_TENANT_ID verilirse PostgreSQL, yoksa
bellek içi depo kullanılır. Editör uçları `X-Editor-Key` ile korunur; öğrenci/veli/öğretmen uçları hesap oturumuyla (bkz. `authz`).
"""
from __future__ import annotations

import hmac
import logging
import os
import re
import secrets
import threading
import urllib.parse
from collections import Counter
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, timedelta, timezone
from typing import Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.encoders import jsonable_encoder
from fastapi.responses import HTMLResponse, PlainTextResponse
from pydantic import BaseModel, Field

from . import auth as authn
from . import billing, live, panels
from . import diagnostic as dx
from . import exam as ex
from .author import AuthorError, ItemAuthor, author_from_env, build_request, generate_with_author
from .billing import PaymentError, PayTR, PayTRConfig, Plan
from .content.feedback import explain, hint_ladder
from .content.seeding import lessons as lesson_catalog
from .content.seeding import seed_content
from .feynman import RUBRICS, FeynmanEvaluator, FeynmanSession, RuleEvaluator, SessionClosed, opening, respond
from .graph import GraphError, remediation_plan
from .learner import bkt, notify, planner, srs
from .mail import Mail, MailSender, sender_from_env
from .misconception import REGISTRY as MISCONCEPTIONS
from .model import Item
from .pipeline import STATES, ContentRecord, GenerationFailed, Signature, TransitionError, generate
from .seed import seed_graph, seed_rules
from .sos import session as sos
from .sos.providers import MockRealtime, NoOcr, OcrProvider, ProviderUnavailable, RealtimeProvider
from .store import (
    Activity,
    Assignment,
    Classroom,
    Conflict,
    ConsentRequired,
    Credential,
    InMemoryStore,
    InvalidChoice,
    Learner,
    LiveLesson,
    Mastery,
    NotFound,
    Order,
    SosWorld,
    Store,
)

MASTERY_THRESHOLD = 0.8
LEVELS = ("temel", "orta", "ileri")
FEYNMAN_REFRESH_DAYS = 30
MAX_CLASS_SIZE = 60
CSP = ("default-src 'self'; img-src 'self' data: blob:; style-src 'self'; script-src 'self'; connect-src 'self'; frame-src https://www.paytr.com; "
       "frame-ancestors 'none'; base-uri 'none'; form-action 'self'")
log = logging.getLogger("tymm.api")


def store_from_env() -> Store:
    dsn = os.environ.get("TYMM_DATABASE_URL")
    if not dsn:
        log.warning("TYMM_DATABASE_URL yok: bellek içi depo kullanılıyor, veri kalıcı değil")
        return InMemoryStore(seed_graph())
    from .store.postgres import PostgresStore  # psycopg yalnız gerektiğinde yüklenir

    return PostgresStore(dsn, os.environ.get("TYMM_TENANT_ID", ""),
                         max_size=int(os.environ.get("TYMM_DB_POOL_MAX", "10")))


def _target_level(p: float) -> int:
    """Ustalığa göre hedef zorluk: < 0,4 temel, < 0,65 orta, üstü ileri (yeni nesil)."""
    return 0 if p < 0.4 else (1 if p < 0.65 else 2)


class LearnerIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    grade: int = Field(ge=1, le=12)
    birth_year: int = Field(ge=1990, le=2100)


class GenerateIn(BaseModel):
    template: str
    seed: int
    context: str = "none"


class AuthorIn(BaseModel):
    node_id: str = Field(min_length=1, max_length=64)
    seed: int = 0
    context: Literal["none", "functional", "costume"] = "none"


class FeynmanStartIn(BaseModel):
    node_id: str = Field(min_length=1, max_length=64)


class FeynmanTurnIn(BaseModel):
    text: str = Field(min_length=1, max_length=4000)
    duration_ms: int = Field(ge=0, le=3_600_000)


class DiagnosticAnswerIn(BaseModel):
    item_id: str = Field(min_length=1, max_length=200)
    chosen_index: int = Field(ge=0, le=9)
    duration_ms: int = Field(ge=0, le=3_600_000)


class ExamStartIn(BaseModel):
    tur: Literal["lgs", "konu", "yanlis"]
    dugumler: list[str] = Field(default_factory=list, max_length=ex.TOPIC_MAX_NODES)
    soru_sayisi: int = Field(10, ge=ex.TOPIC_MIN, le=ex.TOPIC_MAX)
    sureli: bool = True
    kaynak_sinav: str | None = Field(None, max_length=64)


class ExamAnswerIn(BaseModel):
    sira: int = Field(ge=0, le=99)
    chosen_index: int | None = Field(None, ge=0, le=9)
    isaretli: bool | None = None
    sure_ms: int = Field(0, ge=0, le=3_600_000)


class SosIn(BaseModel):
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    image_base64: str | None = Field(default=None, max_length=8_000_000)
    mime: str = Field(default="image/jpeg", pattern=r"^image/(jpeg|png|webp)$")


class TextIn(BaseModel):
    text: str = Field(min_length=1, max_length=2000)


class SosCloseIn(BaseModel):
    rewrite: str | None = Field(default=None, max_length=4000)


class RateIn(BaseModel):
    stars: int = Field(ge=1, le=5)


class TutorIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    subjects: list[str] = Field(default_factory=lambda: ["matematik"], max_length=20)
    capacity: int = Field(default=1, ge=1, le=5)


class PresenceIn(BaseModel):
    online: bool


class SignIn(BaseModel):
    reviewer_id: str = Field(min_length=1)
    stage: str
    decision: str


class AdvanceIn(BaseModel):
    to: str


class AttemptIn(BaseModel):
    item_id: str
    chosen_index: int = Field(ge=0, le=9)
    duration_ms: int = Field(ge=0, le=3_600_000)
    hints_used: int = Field(0, ge=0, le=5)


EMAIL_RE = re.compile(r"^[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}$")


MAX_BODY = 256 * 1024          # JSON uçları için istek gövdesi üst sınırı


class DeleteAccountIn(BaseModel):
    password: str = Field(max_length=authn.MAX_PASSWORD)


class RegisterIn(BaseModel):
    role: Literal["ogrenci", "veli", "ogretmen"]
    email: str = Field(max_length=254)
    password: str = Field(max_length=authn.MAX_PASSWORD)
    name: str = Field(min_length=1, max_length=80)
    grade: int | None = Field(default=None, ge=1, le=12)
    birth_year: int | None = Field(default=None, ge=1990, le=2100)
    invite: str | None = Field(default=None, max_length=200)


class LoginIn(BaseModel):
    email: str = Field(max_length=254)
    password: str = Field(max_length=authn.MAX_PASSWORD)


class TokenIn(BaseModel):
    token: str = Field(min_length=10, max_length=800)


class ResetRequestIn(BaseModel):
    email: str = Field(max_length=254)


class ResetConfirmIn(BaseModel):
    token: str = Field(min_length=10, max_length=800)
    password: str = Field(max_length=authn.MAX_PASSWORD)


class CodeIn(BaseModel):
    code: str = Field(min_length=10, max_length=600)


class ClassroomIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    teacher_name: str = Field(min_length=1, max_length=80)
    grade: int = Field(ge=1, le=12)


class MembersIn(BaseModel):
    learner_ids: list[str] = Field(min_length=1, max_length=MAX_CLASS_SIZE)


class AssignmentIn(BaseModel):
    node_id: str = Field(min_length=1, max_length=64)
    due: date
    n_items: int = Field(default=5, ge=1, le=20)
    learner_ids: list[str] | None = Field(default=None, max_length=MAX_CLASS_SIZE)


class CheckoutIn(BaseModel):
    learner_id: str = Field(min_length=1, max_length=64)
    plan_code: str = Field(min_length=1, max_length=32)
    phone: str = Field(min_length=7, max_length=20)
    address: str = Field(min_length=10, max_length=200)


class LiveLessonIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    starts_at: datetime
    duration_min: int = Field(default=40, ge=10, le=240)


def create_app(
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    editor_key: str | None = None,
    teacher_key: str | None = None,
    web_dir: str | None = None,
    auth: bool | None = None,
    auth_secret: bytes | None = None,
    teacher_invite: str | None = None,
    mailer: MailSender | None = None,
    paytr: PayTR | None = None,
    plans: dict[str, Plan] | None = None,
    paywall: bool | None = None,
    register_limit: int | None = None,
    seed_catalog: bool | None = None,
    public_url: str | None = None,
    store: Store | None = None,
    author: ItemAuthor | None = None,
    feynman_evaluator: FeynmanEvaluator | None = None,
    ocr: OcrProvider | None = None,
    realtime: RealtimeProvider | None = None,
) -> FastAPI:
    db: Store = store if store is not None else store_from_env()
    writer: ItemAuthor = author if author is not None else author_from_env()
    judge: FeynmanEvaluator = feynman_evaluator or RuleEvaluator()
    reader: OcrProvider = ocr or NoOcr()
    rooms: RealtimeProvider = realtime or MockRealtime()

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        if seed_catalog if seed_catalog is not None else os.environ.get("TYMM_SEED_CONTENT", "") == "1":
            threading.Thread(target=_seed_catalog, daemon=True, name="icerik-tohumu").start()
        yield
        db.close()

    def _seed_catalog() -> None:
        try:
            seed_content(db)
        except Exception:
            log.exception("taslak içerik yüklenemedi")

    auth_on = auth if auth is not None else os.environ.get("TYMM_AUTH", "required") != "off"
    secret = auth_secret or os.environ.get("TYMM_AUTH_SECRET", "").encode() or secrets.token_bytes(32)
    if auth_on and not auth_secret and not os.environ.get("TYMM_AUTH_SECRET"):
        log.warning("TYMM_AUTH_SECRET yok: oturumlar bu süreçle sınırlı (yeniden başlatınca herkes çıkış yapar)")
    signer = authn.Signer(secret, lambda: clock().timestamp())
    limiter = authn.LoginLimiter(lambda: clock().timestamp())
    reg_limiter = authn.LoginLimiter(lambda: clock().timestamp(), max_fails=register_limit or int(os.environ.get("TYMM_REGISTER_PER_HOUR", "20")),
                                    window=3600)      # IP başına saatlik kayıt sınırı
    mail: MailSender = mailer if mailer is not None else sender_from_env()
    base_url = (public_url if public_url is not None else os.environ.get("TYMM_PUBLIC_URL", "http://localhost:8000")
                ).rstrip("/")
    invite = teacher_invite if teacher_invite is not None else os.environ.get("TYMM_TEACHER_INVITE", "")
    def _client_ip(request: Request) -> str:
        """İstemci adresi: yalnızca sunucunun çözdüğü bağlantı adresi (uvicorn --proxy-headers
        güvenilir ara sunucudan gelen X-Forwarded-For'u zaten işler); istemcinin yazdığı başlığa güvenilmez."""
        return request.client.host if request.client else "127.0.0.1"

    own_key_prefixes = ("/editor", "/tutors", "/sos/")          # kendi anahtarlarıyla korunur
    public = ("/plans", "/paytr/callback", "/odeme/tamam", "/odeme/basarisiz", "/healthz", "/auth/login", "/auth/register", "/auth/verify-email", "/auth/password-reset/request",
              "/auth/password-reset/confirm", "/curriculum/nodes", "/app", "/docs", "/openapi.json")

    def authz(request: Request) -> None:
        """Varsayılan ret: yeni eklenen bir uç, burada açıkça kapsanmadıkça kimliksiz erişilemez."""
        if not auth_on:
            return
        path = request.url.path
        if path in public or path.startswith("/app/") or path.startswith(own_key_prefixes):
            return
        h = request.headers.get("authorization", "")
        if not h.lower().startswith("bearer "):
            raise HTTPException(401, "giriş gerekli")
        try:
            c = signer.verify(h[7:].strip(), "session")
        except authn.TokenError as exc:
            raise HTTPException(401, "oturum geçersiz veya süresi dolmuş") from exc
        acct = db.account(c.sub)       # iptal edilen/silinen hesap ve eski epoch'taki jetonlar burada düşer
        if acct is None or acct.epoch != c.ver:
            raise HTTPException(401, "oturum geçersiz veya süresi dolmuş")
        c = authn.Claims(c.sub, acct.role, c.purpose, c.exp, c.ver)     # rol jetondan değil kayıttan
        request.state.session = c
        parts = path.strip("/").split("/")
        head, who = parts[0], (parts[1] if len(parts) > 1 else "")
        if head in ("auth", "lessons"):
            return
        if head == "learners" and c.role == "ogrenci" and who == c.sub:
            return
        if head == "guardians" and c.role == "veli" and who == c.sub:
            return
        if head == "classrooms" and c.role == "ogretmen":
            return
        raise HTTPException(403, "bu işlem için yetkin yok")

    plan_catalog = plans if plans is not None else billing.plans_from_env()
    pay_cfg = PayTRConfig.from_env()
    pay: PayTR | None = paytr if paytr is not None else (PayTR(pay_cfg) if pay_cfg else None)
    paywall_on = paywall if paywall is not None else os.environ.get("TYMM_PAYWALL", "").lower() == "on"

    app = FastAPI(title="TYMM platform", version="0.4.0", lifespan=lifespan, dependencies=[Depends(authz)])

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        try:
            too_big = int(request.headers.get("content-length", "0")) > MAX_BODY
        except ValueError:
            too_big = True
        if too_big:
            return Response("istek çok büyük", status_code=413, media_type="text/plain; charset=utf-8")
        resp = await call_next(request)
        if base_url.startswith("https://"):
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/app"):
            resp.headers.setdefault("Content-Security-Policy", CSP)
            resp.headers.setdefault("X-Frame-Options", "DENY")
        return resp
    graph = db.graph
    rules = seed_rules()
    key = editor_key if editor_key is not None else os.environ.get("TYMM_EDITOR_KEY", "")

    def require_editor(x_editor_key: str = Header(default="")) -> None:
        if not key or not hmac.compare_digest(x_editor_key, key):
            raise HTTPException(401, "editör anahtarı geçersiz")

    tkey = teacher_key if teacher_key is not None else os.environ.get("TYMM_TEACHER_KEY", "")

    def require_teacher(x_teacher_key: str = Header(default="")) -> None:
        if auth_on:
            return          # kimlik doğrulamalıyken öğretmen oturumu authz'de denetlenir
        if not tkey or not hmac.compare_digest(x_teacher_key, tkey):
            raise HTTPException(401, "öğretmen anahtarı geçersiz")

    def get_learner(lid: str) -> Learner:
        l = db.get_learner(lid)
        if l is None:
            raise HTTPException(404, "öğrenci yok")
        return l

    def active_learner(lid: str) -> Learner:
        l = get_learner(lid)
        if not l.active:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez")
        return l

    # ---------------- kimlik ----------------
    def _session(request: Request) -> authn.Claims:
        c: authn.Claims | None = getattr(request.state, "session", None)
        if c is None:
            raise HTTPException(401, "giriş gerekli")
        return c

    def _account_out(cr: Credential) -> dict[str, object]:
        base: dict[str, object] = {"id": cr.account_id, "rol": cr.role, "ad": cr.name, "eposta_dogrulandi": cr.verified}
        if cr.role == "ogrenci":
            l = db.get_learner(cr.account_id)
            if l is not None:
                base.update(ad=l.name, sinif=l.grade, aktif=l.active)
        return base

    def _send_verification(cr: Credential) -> None:
        if cr.email is None or cr.verified:
            return
        tok = signer.issue(cr.account_id, cr.email, "verify-email", authn.VERIFY_TTL)
        mail.send(Mail(cr.email, "TYMM: e-postanı doğrula",
                       f"Merhaba {cr.name},\n\nE-postanı doğrulamak için bağlantıya tıkla (2 gün geçerli):\n"
                       f"{base_url}/app/#/eposta-dogrula?t={tok}\n\nBu isteği sen yapmadıysan görmezden gel."))

    def _login_out(cr: Credential) -> dict[str, object]:
        return {"token": signer.issue(cr.account_id, cr.role, "session", authn.SESSION_TTL, cr.epoch),
                "hesap": _account_out(cr)}

    @app.post("/auth/register", status_code=201)
    def register(body: RegisterIn, request: Request) -> dict[str, object]:
        if not auth_on:
            raise HTTPException(404, "kimlik doğrulama kapalı")
        ip_key = f"reg|{_client_ip(request)}"
        if reg_limiter.blocked(ip_key):
            raise HTTPException(429, "Bu adresten çok fazla kayıt denemesi. Daha sonra tekrar dene.")
        reg_limiter.fail(ip_key)          # her deneme sayılır (davet kodu tahmini ve toplu kayıt için)
        email = body.email.strip().lower()
        if not EMAIL_RE.match(email):
            raise HTTPException(422, "e-posta geçersiz")
        problem = authn.password_problem(body.password)
        if problem:
            raise HTTPException(422, problem)
        now, name = clock(), body.name.strip()
        pw = authn.hash_password(body.password)
        try:
            if body.role == "ogrenci":
                if body.grade is None or body.birth_year is None:
                    raise HTTPException(422, "sınıf ve doğum yılı gerekli")
                age = now.year - body.birth_year
                if age < 4:
                    raise HTTPException(422, "geçersiz doğum yılı")
                l = db.create_learner(name, body.grade, body.birth_year, age >= 18, now,
                                      email=email, password_hash=pw)
                cr = Credential(l.id, "ogrenci", name, pw)
            else:
                if body.role == "ogretmen" and (not invite or not hmac.compare_digest(body.invite or "", invite)):
                    raise HTTPException(403, "öğretmen kaydı için geçerli davet kodu gerekli")
                cr = db.create_staff(body.role, name, email, pw, now)
        except Conflict as exc:
            raise HTTPException(409, "bu e-posta zaten kayıtlı") from exc
        _send_verification(db.account(cr.account_id) or cr)
        return _login_out(cr)

    @app.post("/auth/login")
    def login(body: LoginIn, request: Request) -> dict[str, object]:
        if not auth_on:
            raise HTTPException(404, "kimlik doğrulama kapalı")
        email = body.email.strip().lower()
        lk = f"{email}|{_client_ip(request)}"
        if limiter.blocked(lk):
            raise HTTPException(429, "Çok fazla hatalı deneme. 15 dakika sonra tekrar dene.")
        cr = db.credentials(email)
        if not authn.verify_password(body.password, cr.password_hash if cr else None) or cr is None:
            limiter.fail(lk)
            raise HTTPException(401, "E-posta veya parola hatalı.")
        limiter.ok(lk)
        return _login_out(cr)

    @app.get("/auth/me")
    def me(request: Request) -> dict[str, object]:
        c = _session(request)
        cr = db.account(c.sub)
        if cr is None:
            raise HTTPException(401, "hesap yok")
        return _account_out(cr)

    @app.get("/auth/me/export")
    def export_me(request: Request) -> dict[str, object]:
        """KVKK veri taşınabilirliği: hesabın ve bağlı öğrenme verisinin tamamı."""
        c = _session(request)
        cr = db.account(c.sub)
        if cr is None:
            raise HTTPException(401, "hesap yok")
        out: dict[str, object] = {"hesap": _account_out(cr), "olusturma": clock().isoformat()}
        if cr.role == "ogrenci":
            l = db.get_learner(cr.account_id)
            out["ogrenme"] = jsonable_encoder(l)
            out["feynman"] = jsonable_encoder(db.list_feynman(cr.account_id))
            out["odevler"] = jsonable_encoder(db.learner_assignments(cr.account_id))
        elif cr.role == "veli":
            out["cocuklar"] = db.guardian_children(cr.account_id)
            out["siparisler"] = jsonable_encoder(db.list_orders(cr.account_id))
        return dict(jsonable_encoder(out))

    @app.delete("/auth/me")
    def delete_me(body: DeleteAccountIn, request: Request) -> dict[str, object]:
        """KVKK silme hakkı: parola onayıyla hesabı anonimleştirir; oturumlar düşer."""
        c = _session(request)
        cr = db.account(c.sub)
        if cr is None:
            raise HTTPException(401, "hesap yok")
        key = f"del|{c.sub}"
        if limiter.blocked(key):
            raise HTTPException(429, "Çok fazla hatalı deneme. 15 dakika sonra tekrar dene.")
        if not authn.verify_password(body.password, cr.password_hash):
            limiter.fail(key)
            raise HTTPException(403, "Parola hatalı.")
        limiter.ok(key)
        db.delete_account(cr.account_id, clock())
        return {"silindi": True}

    @app.post("/auth/verify-email/send")
    def verify_send(request: Request) -> dict[str, object]:
        c = _session(request)
        cr = db.account(c.sub)
        if cr is None:
            raise HTTPException(401, "hesap yok")
        if cr.verified:
            return {"dogrulandi": True}
        if limiter.blocked(f"verify|{c.sub}"):
            raise HTTPException(429, "Çok sık istedin. Biraz sonra tekrar dene.")
        limiter.fail(f"verify|{c.sub}")                   # istek sayacı: pencerede en fazla MAX_FAILS gönderim
        _send_verification(cr)
        return {"dogrulandi": False, "mesaj": "Doğrulama bağlantısı e-postana gönderildi."}

    @app.post("/auth/verify-email")
    def verify_confirm(body: TokenIn) -> dict[str, object]:
        try:
            c = signer.verify(body.token, "verify-email")
        except authn.TokenError as exc:
            raise HTTPException(422, "bağlantı geçersiz veya süresi dolmuş") from exc
        cr = db.account(c.sub)
        if cr is None or (cr.email or "") != c.role:      # e-posta sonradan değiştiyse bağlantı geçersiz
            raise HTTPException(422, "bağlantı geçersiz veya süresi dolmuş")
        db.mark_verified(c.sub, clock())
        return {"dogrulandi": True}

    @app.post("/auth/password-reset/request", status_code=202)
    def reset_request(body: ResetRequestIn, request: Request) -> dict[str, str]:
        """Hesap var/yok bilgisini sızdırmaz: her durumda aynı yanıt."""
        if not auth_on:
            raise HTTPException(404, "kimlik doğrulama kapalı")
        email = body.email.strip().lower()
        out = {"mesaj": "Bu e-posta kayıtlıysa sıfırlama bağlantısı gönderildi."}
        key = f"reset|{email}"
        if limiter.blocked(key):
            return out
        limiter.fail(key)
        cr = db.credentials(email)
        if cr is not None:
            tok = signer.issue(cr.account_id, "reset", "pw-reset", authn.RESET_TTL, cr.epoch)
            mail.send(Mail(email, "TYMM: parola sıfırlama",
                           f"Merhaba {cr.name},\n\nParolanı sıfırlamak için bağlantıya tıkla (1 saat geçerli, tek kullanımlık):\n"
                           f"{base_url}/app/#/sifre-sifirla?t={tok}\n\nBu isteği sen yapmadıysan görmezden gel; "
                           "parolan değişmez."))
        return out

    @app.post("/auth/password-reset/confirm")
    def reset_confirm(body: ResetConfirmIn) -> dict[str, bool]:
        if not auth_on:
            raise HTTPException(404, "kimlik doğrulama kapalı")
        try:
            c = signer.verify(body.token, "pw-reset")
        except authn.TokenError as exc:
            raise HTTPException(422, "bağlantı geçersiz veya süresi dolmuş") from exc
        problem = authn.password_problem(body.password)
        if problem:
            raise HTTPException(422, problem)
        cr = db.account(c.sub)
        if cr is None or cr.epoch != c.ver:                 # kullanılmış veya iptal edilmiş bağlantı
            raise HTTPException(422, "bağlantı geçersiz veya süresi dolmuş")
        db.set_password(c.sub, authn.hash_password(body.password))      # epoch artar: tüm oturumlar düşer
        db.mark_verified(c.sub, clock())                                # bağlantıya e-postadan ulaştı
        return {"tamam": True}

    @app.post("/auth/logout-all")
    def logout_all(request: Request) -> dict[str, bool]:
        db.revoke_sessions(_session(request).sub)
        return {"tamam": True}

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        try:
            db.ping()
        except Exception as exc:
            log.exception("depo erişilemiyor")
            raise HTTPException(503, "depo erişilemiyor") from exc
        return {"status": "ok"}

    # ---------------- editör hattı ----------------
    @app.post("/editor/items", status_code=201, dependencies=[Depends(require_editor)])
    def editor_generate(body: GenerateIn) -> dict[str, str | float]:
        if body.context not in ("none", "functional", "costume"):
            raise HTTPException(422, "geçersiz bağlam kipi")
        try:
            rec = generate(body.template, graph, rules.get(body.template if body.template in rules else ""),
                           seed=body.seed, context=body.context)  # type: ignore[arg-type]
        except GenerationFailed as exc:
            last = exc.attempts[-1] if exc.attempts else None
            raise HTTPException(422, {
                "hata": "kapıları geçen soru üretilemedi",
                "bulgular": [f"{a.axis}: {f}" for a in (last.axes if last else []) for f in a.findings],
            }) from exc
        except KeyError as exc:
            raise HTTPException(422, "bilinmeyen şablon") from exc
        rec, _created = db.put_content(rec)
        return {"item_id": rec.item.id, "state": rec.state, "decision": rec.report.decision,
                "confidence": rec.report.confidence}

    @app.post("/editor/items/ai", status_code=201, dependencies=[Depends(require_editor)])
    def editor_author(body: AuthorIn) -> dict[str, str | float]:
        """Model yazar, kapılar denetler. Yayın yine iki insan imzası ister."""
        try:
            req = build_request(graph, rules.get(body.node_id), body.node_id, context=body.context, seed=body.seed)
        except KeyError as exc:
            raise HTTPException(422, "bilinmeyen düğüm") from exc
        try:
            rec = generate_with_author(writer, req, graph, rules.get(body.node_id))
        except GenerationFailed as exc:
            last = exc.attempts[-1] if exc.attempts else None
            raise HTTPException(422, {
                "hata": "kapıları geçen soru yazılamadı",
                "bulgular": [f"{a.axis}: {f}" for a in (last.axes if last else []) for f in a.findings],
            }) from exc
        except AuthorError as exc:
            log.warning("yazar hatası: %s", exc)
            raise HTTPException(502, "soru yazar servisi yanıt vermedi") from exc
        rec, _created = db.put_content(rec)
        return {"item_id": rec.item.id, "state": rec.state, "decision": rec.report.decision,
                "confidence": rec.report.confidence, "generator": rec.item.generator}

    @app.post("/editor/items/{item_id}/sign", dependencies=[Depends(require_editor)])
    def editor_sign(item_id: str, body: SignIn) -> dict[str, str]:
        if body.decision not in ("onay", "red"):
            raise HTTPException(422, "geçersiz karar")

        def apply(rec: ContentRecord) -> str:
            rec.sign(Signature(body.reviewer_id, body.stage, body.decision, at=clock()))
            return rec.state
        try:
            return {"state": db.mutate_content(item_id, apply)}
        except NotFound as exc:
            raise HTTPException(404, "soru yok") from exc
        except TransitionError as exc:
            raise HTTPException(422, str(exc)) from exc

    @app.post("/editor/items/{item_id}/advance", dependencies=[Depends(require_editor)])
    def editor_advance(item_id: str, body: AdvanceIn) -> dict[str, str]:
        if body.to not in STATES:
            raise HTTPException(422, "bilinmeyen durum")

        def apply(rec: ContentRecord) -> str:
            rec.advance(body.to, actor="editor")
            return rec.state
        try:
            return {"state": db.mutate_content(item_id, apply)}
        except NotFound as exc:
            raise HTTPException(404, "soru yok") from exc
        except TransitionError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.get("/curriculum/nodes")
    def curriculum_nodes() -> list[dict[str, object]]:
        lessons_ = lesson_catalog()
        return [{"id": n, "ad": graph.nodes[n].name, "sinif": graph.nodes[n].grade, "feynman": n in RUBRICS,
                 "ders": n in lessons_, "taslak": graph.nodes[n].source_ref.startswith(("TASLAK", "ÖRNEK"))}
                for n in graph.topological_order(set(graph.nodes))]

    @app.get("/lessons")
    def list_lessons() -> list[dict[str, object]]:
        ls = lesson_catalog()
        return [{"node_id": n, "ad": graph.nodes[n].name, "sinif": graph.nodes[n].grade,
                 "baslik": ls[n]["title"], "sahne": len(ls[n]["beats"])}
                for n in graph.topological_order(set(graph.nodes)) if n in ls]

    @app.get("/lessons/{node_id}")
    def get_lesson(node_id: str) -> dict[str, object]:
        ls = lesson_catalog()
        if node_id not in ls or node_id not in graph.nodes:
            raise HTTPException(404, "bu konu için ders anlatımı yok")
        return {**ls[node_id], "ad": graph.nodes[node_id].name, "sinif": graph.nodes[node_id].grade,
                "taslak": graph.nodes[node_id].source_ref.startswith(("TASLAK", "ÖRNEK"))}

    # ---------------- öğrenci döngüsü ----------------
    @app.post("/learners", status_code=201)
    def create_learner(body: LearnerIn) -> dict[str, str | bool]:
        if auth_on:
            raise HTTPException(404, "kayıt için /auth/register kullanın")
        now = clock()
        age = now.year - body.birth_year
        if age < 4:
            raise HTTPException(422, "geçersiz doğum yılı")
        approved = age >= 18
        lid = db.create_learner(body.name, body.grade, body.birth_year, approved, now).id
        return {"id": lid, "status": "aktif" if approved else "beklemede", "veli_onayi_gerekli": not approved}

    @app.post("/learners/{lid}/guardian-approval")
    def guardian_approval(lid: str) -> dict[str, str]:
        if auth_on:
            raise HTTPException(404, "veli onayı için /guardians/{id}/link kullanın")
        try:
            gid = db.approve_guardian(lid, clock())
        except NotFound as exc:
            raise HTTPException(404, "öğrenci yok") from exc
        return {"status": "aktif", "veli_id": gid}

    @app.get("/learners/{lid}/guardian-code")
    def guardian_code(lid: str) -> dict[str, object]:
        """Öğrencinin velisiyle paylaşacağı 7 günlük bağlantı kodu (yalnız öğrencinin kendi oturumuyla)."""
        get_learner(lid)
        return {"kod": signer.issue(lid, "ogrenci", "guardian-link", authn.LINK_TTL), "gun": authn.LINK_TTL // 86400}

    @app.post("/guardians/{gid}/link")
    def guardian_link(gid: str, body: CodeIn) -> dict[str, object]:
        g = db.account(gid)
        if g is not None and not g.verified:        # onay veren velinin e-postası doğrulanmış olmalı
            raise HTTPException(403, "Önce e-postanı doğrula: gelen kutundaki bağlantıya tıkla.")
        try:
            c = signer.verify(body.code.strip(), "guardian-link")
        except authn.TokenError as exc:
            raise HTTPException(422, "kod geçersiz veya süresi dolmuş") from exc
        try:
            db.approve_guardian(c.sub, clock(), gid)
        except NotFound as exc:
            raise HTTPException(404, "öğrenci veya veli yok") from exc
        l = get_learner(c.sub)
        return {"ogrenci": {"id": l.id, "ad": l.name, "sinif": l.grade}}

    @app.get("/learners/{lid}/next-item")
    def next_item(lid: str) -> dict[str, object]:
        l = active_learner(lid)
        published = db.published_items()
        by_id = {i.id: i for i in published}
        assigned = db.learner_assignments(l.id)
        if assigned:   # öğretmen ödevi önce: en eski son günlü, henüz çözülmemiş soru
            now = clock()
            acts = db.activity(l.id, min(a.created_at for a in assigned), now + timedelta(microseconds=1))
            for a in sorted(assigned, key=lambda a: (a.due, a.created_at)):
                done = {x.item_id for x in acts if x.at > a.created_at}
                for iid in a.item_ids:
                    if iid not in done and iid in by_id:
                        it = by_id[iid]
                        return {**_q_out(it), "kaynak": "odev", "odev_id": a.id}
        now = clock()
        ready = [n for n in graph.topological_order(set(graph.nodes))
                 if l.mastery.get(n, Mastery()).p < MASTERY_THRESHOLD]
        grade_ok = [n for n in ready if _in_grade(n, l)]
        seen = Counter(a.item_id for a in db.activity(l.id, now - timedelta(days=30), now + timedelta(microseconds=1)))
        for node in (*grade_ok, *[n for n in ready if n not in grade_ok]):
            cands = [i for i in published if i.node_id == node]
            if cands:       # en az çözülmüş soru önce, sonra ustalığa uygun zorluk (temel → orta → ileri)
                target = _target_level(l.mastery.get(node, Mastery()).p)
                item = min(cands, key=lambda i: (seen[i.id], abs(LEVELS.index(i.difficulty) - target)))
                return {**_q_out(item), "kaynak": "uyarlanabilir"}
        raise HTTPException(404, "yayınlanmış uygun soru yok")

    def _q_out(it: Item) -> dict[str, object]:
        return {"item_id": it.id, "stem": it.stem, "options": [o.text for o in it.options], "dugum": it.node_id,
                "zorluk": it.difficulty, "yeni_nesil": it.context_mode == "functional",
                "ipucu_sayisi": len(hint_ladder(it))}

    def _published(iid: str) -> Item:
        rec = db.get_content(iid)
        if rec is None or rec.state != "yayinda":
            raise HTTPException(404, "yayınlanmış soru yok")
        return rec.item

    @app.get("/learners/{lid}/items/{iid}")
    def get_item(lid: str, iid: str) -> dict[str, object]:
        active_learner(lid)
        return {**_q_out(_published(iid)), "kaynak": "ders"}

    @app.get("/learners/{lid}/items/{iid}/hints/{level}")
    def get_hint(lid: str, iid: str, level: int) -> dict[str, object]:
        active_learner(lid)
        hints = hint_ladder(_published(iid))
        if not 1 <= level <= len(hints):
            raise HTTPException(404, "bu düzeyde ipucu yok")
        return {"seviye": level, "toplam": len(hints), "metin": hints[level - 1]}

    @app.post("/learners/{lid}/attempts")
    def attempt(lid: str, body: AttemptIn) -> dict[str, object]:
        l0 = active_learner(lid)
        now = clock()
        if paywall_on and not _entitled(l0.id, now) and not any(
                body.item_id in a.item_ids for a in db.learner_assignments(l0.id)):      # öğretmen ödevi her zaman açık
            day0 = now.astimezone(TRT).replace(hour=0, minute=0, second=0, microsecond=0)
            if sum(1 for x in db.activity(l0.id, day0, now + timedelta(microseconds=1)) if x.kind == "calisma") \
                    >= FREE_DAILY_ATTEMPTS:
                raise HTTPException(402, "Bugünkü ücretsiz soru hakkın doldu. Aboneliği velin başlatabilir.")

        def update(m: Mastery, correct: bool) -> None:
            if correct and body.hints_used > 0:     # ipucuyla doğru: ustalık artmaz (Khan tarzı), tekrar takvimi korunur
                m.last = now
                return
            m.p = bkt.update(m.p, correct)
            m.stability = srs.update_stability(m.stability, correct)
            m.last = now
        try:
            res = db.record_attempt(lid, body.item_id, body.chosen_index, body.duration_ms, now, update)
        except NotFound as exc:
            raise HTTPException(404, "yayınlanmış soru yok") from exc
        except InvalidChoice as exc:
            raise HTTPException(422, "şık yok") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        out: dict[str, object] = {"correct": res.correct, "p_known": round(res.mastery.p, 4),
                                  "next_review": srs.next_review(now, res.mastery.stability).isoformat()}
        rec = db.get_content(body.item_id)
        if rec is not None:
            out["cozum"] = explain(rec.item, body.chosen_index)
        if not res.correct:
            out["misconception"] = res.misconception
            known = MISCONCEPTIONS.get(res.misconception or "")
            out["misconception_text"] = known.description if known else None
            learner = get_learner(lid)
            out["remediation"] = remediation_plan(
                graph, {n: v.p for n, v in learner.mastery.items()}, res.node_id, threshold=MASTERY_THRESHOLD)
        return out

    @app.get("/learners/{lid}/mastery")
    def mastery(lid: str) -> dict[str, float]:
        return {n: round(m.p, 4) for n, m in active_learner(lid).mastery.items()}

    def _in_grade(n: str, l: Learner) -> bool:
        g = graph.nodes[n].grade
        return g is None or g <= l.grade

    def _tasks(l: Learner, now: datetime) -> tuple[list[planner.Task], list[planner.Task], list[planner.Task]]:
        due = [planner.Task("tekrar", n, 5, f"R<0,85: {n}") for n, m in l.mastery.items()
               if m.last and srs.is_due(now, m.last, m.stability) and m.p >= 0.5]
        errs = [planner.Task("hata_defteri", e.node_id, 4, f"yanılgı: {e.misconception or 'bilinmiyor'}")
                for e in l.errors if not e.closed]
        pm = {n: m.p for n, m in l.mastery.items()}
        new = []
        for n in graph.topological_order(set(graph.nodes)):
            if pm.get(n, 0.0) >= MASTERY_THRESHOLD:
                continue
            pre_ok = all(pm.get(e.src, 0.0) >= MASTERY_THRESHOLD for e in graph.prerequisites(n, 0.3))
            if pre_ok and _in_grade(n, l):
                new.append(planner.Task("yeni_konu", n, 20, "önkoşulları tamam, sıradaki konu"))
        return due, errs, new

    def _feynman_task(l: Learner, now: datetime) -> planner.Task | None:
        taught = {s.node_id for s in db.list_feynman(l.id)
                  if s.assessment and s.assessment.passed and s.completed_at
                  and (now - s.completed_at).days < FEYNMAN_REFRESH_DAYS}
        for n, m in sorted(l.mastery.items(), key=lambda kv: -kv[1].p):
            if m.p >= MASTERY_THRESHOLD and n in RUBRICS and n not in taught:
                return planner.Task("feynman", n, 10, "ustalık kuruldu: bana öğret ile kalıcılaştır")
        return None

    def _session_out(s: FeynmanSession) -> dict[str, object]:
        a = s.assessment
        return {
            "id": s.id, "node_id": s.node_id, "durum": s.status, "aktif_sure_ms": s.active_ms,
            "ustalik_bonusu": s.mastery_bonus, "nedenler": s.reasons,
            "turlar": [{"rol": t.role, "metin": t.text} for t in s.turns],
            "degerlendirme": None if a is None else {
                "puanlar": a.scores, "toplam": a.total, "gecti": a.passed,
                "bosluklar": [{"tur": g.kind, "kod": g.code, "ayrinti": g.detail} for g in a.gaps],
                "ornekler": [{"metin": e.text, "dogru": e.correct, "yanilgi": e.misconception} for e in a.examples],
                "sorular": a.questions,
            },
        }

    @app.post("/learners/{lid}/feynman", status_code=201)
    def feynman_start(lid: str, body: FeynmanStartIn) -> dict[str, object]:
        active_learner(lid)
        if body.node_id not in RUBRICS or body.node_id not in graph.nodes:
            raise HTTPException(422, "bu düğüm için Feynman rubriği yok")
        try:
            s = db.create_feynman(lid, body.node_id, opening(body.node_id), clock())
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        return _session_out(s)

    @app.post("/learners/{lid}/feynman/{sid}/turns")
    def feynman_turn(lid: str, sid: str, body: FeynmanTurnIn) -> dict[str, object]:
        active_learner(lid)
        now = clock()

        def apply(s: FeynmanSession, m: Mastery) -> FeynmanSession:
            respond(s, body.text, body.duration_ms, now, judge, m)
            return s
        try:
            return _session_out(db.mutate_feynman(lid, sid, apply))
        except NotFound as exc:
            raise HTTPException(404, "oturum yok") from exc
        except SessionClosed as exc:
            raise HTTPException(409, "oturum tamamlandı") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc

    @app.get("/learners/{lid}/feynman/{sid}")
    def feynman_get(lid: str, sid: str) -> dict[str, object]:
        active_learner(lid)
        s = db.get_feynman(lid, sid)
        if s is None:
            raise HTTPException(404, "oturum yok")
        return _session_out(s)

    @app.get("/learners/{lid}/teaching-cards")
    def teaching_cards(lid: str) -> list[dict[str, object]]:
        active_learner(lid)
        return [{"id": s.id, "node_id": s.node_id, "toplam": s.assessment.total,
                 "anlatim": " ".join(t.text for t in s.turns if t.role == "ogrenci"),
                 "tarih": s.completed_at.isoformat() if s.completed_at else None}
                for s in db.list_feynman(lid) if s.assessment and s.assessment.passed and s.status == "tamamlandi"]

    def _question(item: Item | None) -> dict[str, object] | None:
        return None if item is None else {"item_id": item.id, "stem": item.stem,
                                          "options": [o.text for o in item.options]}

    def _diag_out(d: dx.DiagnosticSession, nxt: Item | None) -> dict[str, object]:
        out: dict[str, object] = {"id": d.id, "durum": d.status, "madde_sayisi": len(d.answers),
                                  "aktif_sure_ms": d.active_ms, "soru": _question(nxt)}
        if d.status == "tamamlandi":
            mastery = {n: st.p for n, st in d.nodes.items()}
            out["sonuc"] = [{"dugum": n, "ad": graph.nodes[n].name, "durum": st.status, "etiket": dx.LABEL[st.status],
                             "p": round(st.p, 4), "madde": st.n, "neden": st.reason}
                            for n, st in sorted(d.nodes.items())]
            out["yanilgi_profili"] = d.misconceptions
            gaps = [n for n, st in d.nodes.items() if st.status in ("bilmiyor", "kararli_degil")
                    and graph.nodes[n].grade == d.grade]
            out["ogrenme_yolu"] = {t: [vars(step) for step in dx.learning_path(graph, mastery, t)]
                                   for t in sorted(gaps)}
        return out

    @app.post("/learners/{lid}/diagnostics", status_code=201)
    def diagnostic_start(lid: str) -> dict[str, object]:
        active_learner(lid)
        now = clock()
        published = db.published_items()
        def make(did: str, grade: int) -> dx.DiagnosticSession:
            d = dx.start(did, lid, grade, graph, now)
            dx.select_next(d, published, now)
            return d
        try:
            d = db.create_diagnostic(lid, make)
        except Conflict as exc:
            raise HTTPException(409, "açık bir tanılama var; devam edin veya tamamlayın") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        return _diag_out(d, next((i for i in published if i.id == d.pending_item), None))

    @app.get("/learners/{lid}/diagnostics/{did}")
    def diagnostic_get(lid: str, did: str) -> dict[str, object]:
        active_learner(lid)
        d = db.get_diagnostic(lid, did)
        if d is None:
            raise HTTPException(404, "tanılama yok")
        by_id = {i.id: i for i in db.published_items()} if d.pending_item else {}
        return _diag_out(d, by_id.get(d.pending_item or ""))

    @app.post("/learners/{lid}/diagnostics/{did}/answers")
    def diagnostic_answer(lid: str, did: str, body: DiagnosticAnswerIn) -> dict[str, object]:
        active_learner(lid)
        now = clock()
        published = db.published_items()
        by_id = {i.id: i for i in published}

        def apply(d: dx.DiagnosticSession) -> tuple[dx.DiagnosticSession, Item | None]:
            item = by_id.get(body.item_id)
            if item is None:
                raise dx.WrongItem(body.item_id)
            dx.record(d, graph, item, body.chosen_index, body.duration_ms, now)
            return d, dx.select_next(d, published, now)
        try:
            d, nxt = db.mutate_diagnostic(lid, did, apply)
        except NotFound as exc:
            raise HTTPException(404, "tanılama yok") from exc
        except dx.DiagnosticClosed as exc:
            raise HTTPException(409, "tanılama tamamlandı") from exc
        except dx.WrongItem as exc:
            raise HTTPException(409, "bu soru şu an bekleyen soru değil") from exc
        except IndexError as exc:
            raise HTTPException(422, "şık yok") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        return _diag_out(d, nxt)

    @app.post("/learners/{lid}/diagnostics/{did}/pause")
    def diagnostic_pause(lid: str, did: str) -> dict[str, str]:
        active_learner(lid)
        try:
            db.mutate_diagnostic(lid, did, dx.pause)
        except NotFound as exc:
            raise HTTPException(404, "tanılama yok") from exc
        except dx.DiagnosticClosed as exc:
            raise HTTPException(409, "tanılama tamamlandı") from exc
        return {"durum": "duraklatildi", "mesaj": "Dinlenmek iyi fikir. Kaldığın yerden devam edebilirsin."}

    @app.get("/learners/{lid}/diagnostics-current")
    def diagnostic_current(lid: str) -> dict[str, object] | None:
        """Açık (devam eden/duraklatılmış) tanılama; yoksa null. Ön yüz kaldığı yerden sürdürmek için kullanır."""
        active_learner(lid)
        d = db.open_diagnostic(lid)
        if d is None:
            return None
        by_id = {i.id: i for i in db.published_items()} if d.pending_item else {}
        return _diag_out(d, by_id.get(d.pending_item or ""))

    @app.get("/learners/{lid}/learning-path")
    def learning_path(lid: str, target: str = Query(min_length=1, max_length=64)) -> list[dict[str, object]]:
        l = active_learner(lid)
        try:
            steps = dx.learning_path(graph, {n: m.p for n, m in l.mastery.items()}, target,
                                     threshold=MASTERY_THRESHOLD)
        except GraphError as exc:
            raise HTTPException(422, "bilinmeyen hedef") from exc
        return [vars(s) for s in steps]

    # ---------------- SOS ----------------
    def _dispatch(w: SosWorld, at: datetime) -> None:
        sos.dispatch(list(w.tutors.values()), list(w.sessions.values()), at,
                     lambda s, t: rooms.create_room(s.id, t.id))

    def _sos_out(s: sos.SosSession, w: SosWorld | None = None) -> dict[str, object]:
        out: dict[str, object] = {
            "id": s.id, "durum": s.status, "dugum": s.node_id, "ipucu_sayisi": s.hints_used,
            "ogretmen": s.tutor_id, "oda": s.room, "bekleme_sn": s.wait_seconds, "yanilgilar": s.misconceptions,
            "olaylar": [{"tur": e.kind, "kimden": e.by, "metin": e.text, **e.meta} for e in s.events],
        }
        if w is not None and s.status == "kuyrukta":
            out["kuyruk"] = sos.wait_estimate(list(w.tutors.values()), list(w.sessions.values()), s)
        return out

    def _own(lid: str, sid: str, w: SosWorld) -> sos.SosSession:
        s = w.sessions.get(sid)
        if s is None or s.learner_id != lid:
            raise NotFound(sid)
        return s

    def _sos_call(lid: str, sid: str, fn: Callable[[SosWorld, sos.SosSession], dict[str, object]]) -> dict[str, object]:
        active_learner(lid)
        try:
            return db.sos_tx(lambda w: fn(w, _own(lid, sid, w)), include=sid)
        except NotFound as exc:
            raise HTTPException(404, "SOS oturumu yok") from exc
        except sos.SosStateError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/learners/{lid}/sos", status_code=201)
    def sos_open(lid: str, body: SosIn) -> dict[str, object]:
        active_learner(lid)
        text = body.text
        if text is None and body.image_base64:
            import base64
            import binascii

            try:
                text = reader.read(base64.b64decode(body.image_base64, validate=True), body.mime)
            except ProviderUnavailable as exc:
                raise HTTPException(422, str(exc)) from exc
            except binascii.Error as exc:
                raise HTTPException(422, "görsel okunamadı") from exc
        if not text:
            raise HTTPException(422, "soru metni veya görseli gerekli")
        now, question = clock(), text
        try:
            s = db.create_sos(lid, lambda sid: sos.open_session(sid, lid, question, now))
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        return _sos_out(s)

    @app.get("/learners/{lid}/sos/{sid}")
    def sos_get(lid: str, sid: str) -> dict[str, object]:
        return _sos_call(lid, sid, lambda w, s: _sos_out(s, w))

    @app.post("/learners/{lid}/sos/{sid}/hint")
    def sos_hint(lid: str, sid: str) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            h = sos.next_hint(s, clock())
            out = _sos_out(s, w)
            out["ipucu"] = None if h is None else {"seviye": h.level, "metin": h.text}
            if h is None:
                out["oneri"] = "İpuçları bitti. İstersen bir öğretmene bağlanabilirsin."
            return out
        return _sos_call(lid, sid, fn)

    @app.post("/learners/{lid}/sos/{sid}/step")
    def sos_step(lid: str, sid: str, body: TextIn) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            r = sos.submit_step(s, body.text, clock())
            out = _sos_out(s, w)
            out["adim"] = {"sonuc": r.verdict, "mesaj": r.message, "yanilgi": r.misconception}
            return out
        return _sos_call(lid, sid, fn)

    @app.post("/learners/{lid}/sos/{sid}/escalate")
    def sos_escalate(lid: str, sid: str) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            now = clock()
            sos.escalate(s, now)
            _dispatch(w, now)
            return _sos_out(s, w)
        return _sos_call(lid, sid, fn)

    @app.post("/learners/{lid}/sos/{sid}/board")
    def sos_board_student(lid: str, sid: str, body: TextIn) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            sos.board_note(s, body.text, "ogrenci", clock())
            return _sos_out(s, w)
        return _sos_call(lid, sid, fn)

    @app.post("/learners/{lid}/sos/{sid}/close")
    def sos_close(lid: str, sid: str, body: SosCloseIn) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            now = clock()
            sos.close(s, body.rewrite, now)
            _dispatch(w, now)              # boşalan öğretmene kuyruktaki ilk öğrenci
            return _sos_out(s, w)
        out = _sos_call(lid, sid, fn)
        node = out.get("dugum")
        if node:
            seen = {s.item_id for s in (get_learner(lid).errors or [])}
            twin = next((i for i in db.published_items() if i.node_id == node and i.id not in seen), None)
            out["ikiz_soru"] = _question(twin)
        return out

    @app.post("/learners/{lid}/sos/{sid}/rate")
    def sos_rate(lid: str, sid: str, body: RateIn) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            t = w.tutors.get(s.tutor_id or "")
            if t is None:
                raise sos.SosStateError("puanlanacak öğretmen yok")
            sos.rate(s, body.stars, t, clock())
            return _sos_out(s, w)
        return _sos_call(lid, sid, fn)

    @app.post("/tutors", status_code=201, dependencies=[Depends(require_editor)])
    def tutor_create(body: TutorIn) -> dict[str, object]:
        t = db.create_tutor(body.name, body.subjects, body.capacity)
        return {"id": t.id, "ad": t.name, "dersler": t.subjects, "kapasite": t.capacity}

    def _tutor(w: SosWorld, tid: str) -> sos.Tutor:
        t = w.tutors.get(tid)
        if t is None:
            raise NotFound(tid)
        return t

    @app.post("/tutors/{tid}/presence", dependencies=[Depends(require_editor)])
    def tutor_presence(tid: str, body: PresenceIn) -> dict[str, object]:
        def fn(w: SosWorld) -> dict[str, object]:
            t = _tutor(w, tid)
            t.online = body.online
            if body.online:
                _dispatch(w, clock())
            mine = [s.id for s in w.sessions.values() if s.tutor_id == tid and s.status == "ogretmende"]
            return {"id": tid, "cevrimici": t.online, "aktif_oturumlar": mine}
        try:
            return db.sos_tx(fn)
        except NotFound as exc:
            raise HTTPException(404, "öğretmen yok") from exc

    @app.get("/tutors/{tid}/sessions", dependencies=[Depends(require_editor)])
    def tutor_sessions(tid: str) -> list[dict[str, object]]:
        def fn(w: SosWorld) -> list[dict[str, object]]:
            _tutor(w, tid)
            return [_sos_out(s) for s in w.sessions.values() if s.tutor_id == tid and s.status == "ogretmende"]
        try:
            return db.sos_tx(fn)
        except NotFound as exc:
            raise HTTPException(404, "öğretmen yok") from exc

    def _tutor_call(tid: str, sid: str, fn: Callable[[SosWorld, sos.SosSession], dict[str, object]]
                    ) -> dict[str, object]:
        def wrap(w: SosWorld) -> dict[str, object]:
            _tutor(w, tid)
            s = w.sessions.get(sid)
            if s is None or s.tutor_id != tid:
                raise NotFound(sid)
            return fn(w, s)
        try:
            return db.sos_tx(wrap, include=sid)
        except NotFound as exc:
            raise HTTPException(404, "oturum yok") from exc
        except sos.SosStateError as exc:
            raise HTTPException(409, str(exc)) from exc

    @app.post("/tutors/{tid}/sessions/{sid}/board", dependencies=[Depends(require_editor)])
    def sos_board_tutor(tid: str, sid: str, body: TextIn) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            sos.board_note(s, body.text, "ogretmen", clock())
            return _sos_out(s)
        return _tutor_call(tid, sid, fn)

    @app.post("/tutors/{tid}/sessions/{sid}/finish", dependencies=[Depends(require_editor)])
    def sos_finish(tid: str, sid: str) -> dict[str, object]:
        def fn(w: SosWorld, s: sos.SosSession) -> dict[str, object]:
            now = clock()
            sos.close(s, None, now)
            _dispatch(w, now)
            return _sos_out(s)
        return _tutor_call(tid, sid, fn)

    @app.get("/sos/metrics", dependencies=[Depends(require_editor)])
    def sos_metrics() -> dict[str, object]:
        def fn(w: SosWorld) -> dict[str, object]:
            ss = list(w.sessions.values())
            return {"kuyruk": sum(s.status == "kuyrukta" for s in ss),
                    "aktif": sum(s.status == "ogretmende" for s in ss),
                    "cevrimici_ogretmen": sum(t.online for t in w.tutors.values())}
        return db.sos_tx(fn)

    @app.get("/learners/{lid}/plan/today")
    def plan_today(lid: str, minutes: int = Query(60, ge=0, le=600)) -> dict[str, object]:
        l = active_learner(lid)
        now = clock()
        due, errs, new = _tasks(l, now)
        weekly: list[planner.Task] = []
        if l.grade >= ex.LGS_GRADE and not any(x.kind == "lgs" and x.started_at > now - timedelta(days=7)
                                               for x in db.list_exams(l.id, 10)):
            weekly = [planner.Task("deneme", None, ex.LGS_MINUTES, "haftalık LGS denemesi: netini takip et")]
        plan = planner.daily_plan(minutes, due, errs, new[:2] + weekly, _feynman_task(l, now))
        days_missed = (now.date() - l.last_activity.date()).days if l.last_activity else 0
        out: dict[str, object] = {
            "kapasite_dk": plan.capacity_minutes, "not": plan.note,
            "gorevler": [{"tur": t.kind, "dugum": t.node_id, "dk": t.minutes, "neden": t.reason} for t in plan.tasks],
            "ertelenen": len(plan.deferred),
        }
        if days_missed >= 2 and plan.tasks:
            r = planner.restart_task(days_missed, min(plan.tasks, key=lambda t: t.minutes))
            out["yeniden_baslat"] = {"tur": r.kind, "dk": r.minutes, "neden": r.reason}
        return out

    @app.get("/learners/{lid}/notifications")
    def notifications(lid: str, now: datetime | None = None) -> list[dict[str, str]]:
        l = active_learner(lid)
        at = now or clock()
        due, errs, _ = _tasks(l, at)
        missed = (at.date() - l.last_activity.date()).days if l.last_activity else 0

        def compute(sent_today: int) -> list[notify.Notification]:
            return notify.evaluate(notify.Signals(
                now=at, age=l.age(at), due_reviews=len(due), open_errors=len(errs),
                streak_broken=missed >= 2, days_missed=missed, sent_today=sent_today))
        out = db.deliver_notifications(lid, at.date(), at, compute)
        return [{"tetikleyici": n.trigger, "oncelik": n.priority, "mesaj": n.message, "neden": n.reason} for n in out]

    # ---------------- veli paneli ----------------
    def _weekly(l: Learner) -> dict[str, object]:
        now = clock()
        end = now + timedelta(microseconds=1)
        week = db.activity(l.id, now - timedelta(days=7), end)
        prev = db.activity(l.id, now - timedelta(days=14), now - timedelta(days=7))
        return panels.weekly_report(l, week, prev, db.mastery_at(l.id, now - timedelta(days=7)), graph, now)

    def _child(gid: str, lid: str) -> Learner:
        # Bağlı olmayan öğrenci için 404: varlığı sızdırılmaz.
        if lid not in db.guardian_children(gid):
            raise HTTPException(404, "öğrenci yok")
        return get_learner(lid)

    @app.get("/guardians/{gid}/children")
    def guardian_children(gid: str) -> list[dict[str, object]]:
        out: list[dict[str, object]] = []
        for lid in db.guardian_children(gid):
            l = db.get_learner(lid)
            if l is not None:
                out.append({"id": l.id, "ad": l.name, "sinif": l.grade})
        return out

    @app.get("/guardians/{gid}/children/{lid}/weekly")
    def guardian_weekly(gid: str, lid: str) -> dict[str, object]:
        return _weekly(_child(gid, lid))

    # ---------------- öğretmen paneli ----------------
    def _class(cid: str, request: Request) -> Classroom:
        """Sınıfı getirir; kimlik doğrulamalıyken yalnız sahibi görebilir (başkasının sınıfı için 404)."""
        c = db.get_classroom(cid)
        if c is None or (auth_on and c.owner_id != _session(request).sub):
            raise HTTPException(404, "sınıf yok")
        return c

    Owned = Depends(_class)

    def _members(c: Classroom) -> list[Learner]:
        return [l for l in (db.get_learner(lid) for lid in c.members) if l is not None]

    def _class_out(c: Classroom) -> dict[str, object]:
        return {"id": c.id, "ad": c.name, "ogretmen": c.teacher_name, "sinif": c.grade,
                "ogrenciler": c.members, "olusturuldu": c.created_at.isoformat()}

    def _assignment_out(a: Assignment) -> dict[str, object]:
        return {"id": a.id, "sinif_id": a.classroom_id, "dugum": a.node_id, "ad": graph.nodes[a.node_id].name,
                "sorular": list(a.item_ids), "son_gun": a.due.isoformat(), "neden": a.reason,
                "olusturuldu": a.created_at.isoformat()}

    @app.get("/classrooms")
    def list_classrooms(request: Request) -> list[dict[str, object]]:
        if not auth_on:
            raise HTTPException(404, "sınıf listesi için kimlik doğrulama gerekir")
        return [_class_out(c) for c in db.list_classrooms(_session(request).sub)]

    @app.post("/classrooms", status_code=201, dependencies=[Depends(require_teacher)])
    def create_classroom(body: ClassroomIn, request: Request) -> dict[str, object]:
        owner = _session(request).sub if auth_on else None
        return _class_out(db.create_classroom(body.name, body.teacher_name, body.grade, clock(), owner))

    @app.get("/classrooms/{cid}", dependencies=[Depends(require_teacher)])
    def get_classroom(c: Classroom = Owned) -> dict[str, object]:
        return _class_out(c)

    @app.post("/classrooms/{cid}/members", dependencies=[Depends(require_teacher)])
    def add_members(body: MembersIn, c: Classroom = Owned) -> dict[str, object]:
        if auth_on:
            raise HTTPException(404, "öğrenciler sınıf koduyla kendileri katılır")
        cid = c.id
        if len(set(c.members) | set(body.learner_ids)) > MAX_CLASS_SIZE:
            raise HTTPException(422, f"sınıf en fazla {MAX_CLASS_SIZE} öğrenci olabilir")
        try:
            return _class_out(db.add_members(cid, body.learner_ids, clock()))
        except NotFound as exc:
            raise HTTPException(404, f"öğrenci yok: {exc.args[0]}") from exc

    @app.get("/classrooms/{cid}/join-code", dependencies=[Depends(require_teacher)])
    def join_code(c: Classroom = Owned) -> dict[str, object]:
        """Öğrencilerin sınıfa katılması için 30 günlük kod; öğretmen sınıfta paylaşır."""
        return {"kod": signer.issue(c.id, "ogretmen", "class-join", 30 * 86400), "gun": 30}

    @app.get("/classrooms/{cid}/heatmap", dependencies=[Depends(require_teacher)])
    def class_heatmap(c: Classroom = Owned, nodes: str | None = Query(default=None, max_length=2000)
                      ) -> dict[str, object]:
        cols = [n for n in (nodes or "").split(",") if n] or None
        unknown = [n for n in cols or [] if n not in graph.nodes]
        if unknown:
            raise HTTPException(422, f"bilinmeyen düğüm: {unknown[0]}")
        return panels.heatmap(_members(c), graph, clock(), cols)

    @app.get("/classrooms/{cid}/misconceptions", dependencies=[Depends(require_teacher)])
    def class_misconceptions(c: Classroom = Owned) -> list[dict[str, object]]:
        return panels.class_misconceptions(_members(c))

    @app.post("/classrooms/{cid}/assignments", status_code=201, dependencies=[Depends(require_teacher)])
    def create_assignment(body: AssignmentIn, c: Classroom = Owned) -> dict[str, object]:
        cid = c.id
        now = clock()
        if body.node_id not in graph.nodes:
            raise HTTPException(404, "düğüm yok")
        if body.due < now.date():
            raise HTTPException(422, "son gün geçmişte olamaz")
        items = [i.id for i in db.published_items() if i.node_id == body.node_id][: body.n_items]
        if not items:
            raise HTTPException(409, "bu kazanım için yayında soru yok")
        if body.learner_ids is not None:
            targets, reason = sorted(set(body.learner_ids)), "öğretmen seçimi"
        else:
            targets = panels.assignment_targets(_members(c), body.node_id)
            reason = f"ustalık {panels.MASTERY_THRESHOLD:.0%} altında"
        if not targets:
            raise HTTPException(409, "hedef öğrenci yok: herkes bu kazanımda ustalaşmış")
        try:
            a = db.create_assignment(cid, body.node_id, items, targets, body.due, reason, now)
        except InvalidChoice as exc:
            raise HTTPException(422, f"öğrenci bu sınıfta değil: {exc.args[0]}") from exc
        return {**_assignment_out(a), "ogrenciler": list(a.learner_ids)}

    @app.get("/classrooms/{cid}/assignments", dependencies=[Depends(require_teacher)])
    def list_assignments(c: Classroom = Owned) -> list[dict[str, object]]:
        cid = c.id
        now = clock()
        out: list[dict[str, object]] = []
        assigned = db.list_assignments(cid)
        if not assigned:
            return out
        since = min(a.created_at for a in assigned)
        names = {m.id: m.name for m in _members(c)}
        acts: dict[str, list[Activity]] = {}
        for a in assigned:
            rows = []
            for lid in a.learner_ids:
                if lid not in acts:
                    acts[lid] = db.activity(lid, since, now + timedelta(microseconds=1))
                rows.append({"ogrenci_id": lid, "ad": names.get(lid, "?"),
                             **panels.assignment_progress(a, acts[lid], now.date())})
            done = sum(1 for r in rows if r["durum"] == "tamamlandi")
            out.append({**_assignment_out(a), "ilerleme": rows, "tamamlayan": done, "hedef": len(rows)})
        return out

    # ---------------- abonelik ve ödeme (PayTR) ----------------
    FREE_DAILY_ATTEMPTS = 10
    TRT = timezone(timedelta(hours=3))

    def _entitled(lid: str, now: datetime) -> bool:
        until = db.entitlement_until(lid)
        return until is not None and until > now

    @app.get("/plans")
    def list_plans() -> dict[str, object]:
        return {"planlar": [{"kod": p.code, "ad": p.name, "tutar_tl": billing.tl(p.amount_kurus), "gun": p.days}
                            for p in plan_catalog.values()],
                "odeme_hazir": pay is not None, "test_modu": bool(pay and pay.cfg.test_mode),
                "ucretsiz_gunluk_soru": FREE_DAILY_ATTEMPTS if paywall_on else None}

    @app.get("/learners/{lid}/entitlement")
    def entitlement(lid: str) -> dict[str, object]:
        l = get_learner(lid)
        until = db.entitlement_until(l.id)
        now = clock()
        return {"aktif": until is not None and until > now, "bitis": until.isoformat() if until else None,
                "ucretsiz_sinir": FREE_DAILY_ATTEMPTS if paywall_on else None}

    def _order_out(o: Order) -> dict[str, object]:
        return {"id": o.id, "ogrenci_id": o.learner_id, "plan": o.plan_code, "tutar_tl": billing.tl(o.amount_kurus),
                "durum": o.status, "test": o.test_mode, "tarih": o.created_at.isoformat(), "neden": o.failed_reason}

    @app.post("/guardians/{gid}/checkout", status_code=201)
    def checkout(gid: str, body: CheckoutIn, request: Request) -> dict[str, object]:
        l = _child(gid, body.learner_id)
        plan = plan_catalog.get(body.plan_code)
        if plan is None:
            raise HTTPException(404, "plan yok")
        if pay is None:
            raise HTTPException(503, "ödeme henüz yapılandırılmadı")
        buyer = db.account(gid)
        if buyer is None or not buyer.email:
            raise HTTPException(409, "ödeme için hesapta e-posta gerekli")
        phone = re.sub(r"[\s()+-]", "", body.phone)
        if not phone.isdigit() or not 10 <= len(phone) <= 15:
            raise HTTPException(422, "telefon geçersiz")
        now = clock()
        oid = "tymm" + secrets.token_hex(12)
        base = base_url.rstrip("/")
        order = db.create_order(oid, gid, l.id, plan.code, plan.amount_kurus, pay.cfg.test_mode, now)
        try:
            url = pay.checkout_token(oid=oid, email=buyer.email, amount_kurus=plan.amount_kurus, plan_name=plan.name,
                                     ip=_client_ip(request), name=buyer.name, phone=phone, address=body.address.strip(),
                                     ok_url=f"{base}/odeme/tamam", fail_url=f"{base}/odeme/basarisiz")
        except PaymentError as exc:
            db.settle_order(oid, False, 0, str(exc), 0, now)
            log.error("PayTR jeton hatası: %s", exc)
            raise HTTPException(502, "ödeme sağlayıcısına ulaşılamadı, biraz sonra tekrar dene") from exc
        return {"siparis": _order_out(order), "odeme_adresi": url}

    @app.get("/guardians/{gid}/children/{lid}/entitlement")
    def child_entitlement(gid: str, lid: str) -> dict[str, object]:
        l = _child(gid, lid)
        until = db.entitlement_until(l.id)
        return {"aktif": until is not None and until > clock(), "bitis": until.isoformat() if until else None}

    @app.get("/guardians/{gid}/orders")
    def guardian_orders(gid: str) -> list[dict[str, object]]:
        return [_order_out(o) for o in db.list_orders(gid)]

    @app.post("/paytr/callback", response_class=PlainTextResponse)
    async def paytr_callback(request: Request) -> str:
        """PayTR bildirimi. Yalnız geçerli hash 'OK' alır; yinelenenler idempotent (tek uygulama)."""
        if pay is None:
            raise HTTPException(503, "ödeme yapılandırılmadı")
        raw = (await request.body())[:8192].decode("utf-8", "replace")
        f = {k: v[0] for k, v in urllib.parse.parse_qs(raw, keep_blank_values=True).items()}
        oid, status, total, given = (f.get("merchant_oid", ""), f.get("status", ""), f.get("total_amount", ""),
                                     f.get("hash", ""))
        if not (oid and status and given) or not pay.valid_callback(oid, status, total, given):
            log.warning("PayTR bildirimi geçersiz hash: oid=%s", oid[:40])
            raise HTTPException(400, "hash geçersiz")
        order = db.get_order(oid)
        if order is None:
            log.warning("PayTR bildirimi bilinmeyen sipariş: %s", oid)
            return "OK"                    # yeniden denemeyi durdur; elle incelenir
        ok = status == "success"
        reason = f.get("failed_reason_msg") or f.get("failed_reason_code")
        if ok and f.get("test_mode") == "1" and not order.test_mode:
            ok, reason = False, "canlı siparişe test ödemesi geldi"
        try:
            total_kurus = int(total)
        except ValueError:
            total_kurus, ok, reason = -1, False, "tutar okunamadı"
        days = plan_catalog[order.plan_code].days if order.plan_code in plan_catalog else 31
        db.settle_order(oid, ok, total_kurus, reason, days, clock())
        return "OK"

    def _return_page(msg: str) -> HTMLResponse:
        return HTMLResponse(f"<!doctype html><meta charset=utf-8><body style='font-family:sans-serif;padding:1.5rem'><p>{msg}</p>")

    @app.get("/odeme/tamam", response_class=HTMLResponse)
    def pay_ok() -> HTMLResponse:
        return _return_page("Ödemen alındı. Onay birkaç saniye içinde uygulamaya yansır; bu pencereyi kapatabilirsin.")

    @app.get("/odeme/basarisiz", response_class=HTMLResponse)
    def pay_fail() -> HTMLResponse:
        return _return_page("Ödeme tamamlanamadı. Kartından para çekilmedi; tekrar deneyebilirsin.")

    # ---------------- deneme sınavı / konu testi ----------------
    FREE_EXAMS_PER_WEEK = 1

    def _exam_update(now: datetime) -> Callable[[Mastery, bool], None]:
        def update(m: Mastery, correct: bool) -> None:
            m.p = bkt.update(m.p, correct)
            m.stability = srs.update_stability(m.stability, correct)
            m.last = now
        return update

    def _exam_items(e: ex.ExamSession) -> dict[str, Item]:
        """Sınavın soruları; sonradan arşivlenen soru da karnede görünür."""
        out: dict[str, Item] = {}
        for q in e.questions:
            rec = db.get_content(q.item_id)
            if rec is not None:
                out[q.item_id] = rec.item
        return out

    def _exam_summary(e: ex.ExamSession, by_id: dict[str, Item] | None = None) -> dict[str, object]:
        out: dict[str, object] = {"id": e.id, "tur": e.kind, "baslik": e.title, "durum": e.status,
                                  "soru_sayisi": len(e.questions), "baslangic": e.started_at.isoformat(),
                                  "bitis": e.completed_at.isoformat() if e.completed_at else None}
        if e.status == "tamamlandi":
            out.update(ex.summary(e, by_id if by_id is not None else _exam_items(e)))
        return out

    def _exam_out(e: ex.ExamSession, now: datetime) -> dict[str, object]:
        by_id = _exam_items(e)
        done = e.status == "tamamlandi"
        qs: list[dict[str, object]] = []
        for k, q in enumerate(e.questions):
            it = by_id.get(q.item_id)
            if it is None:
                continue
            row: dict[str, object] = {"sira": k, "item_id": it.id, "stem": it.stem, "options": [o.text for o in it.options],
                                      "dugum": it.node_id, "zorluk": it.difficulty,
                                      "yeni_nesil": it.context_mode == "functional",
                                      "secilen": q.chosen, "isaretli": q.flagged, "sure_ms": q.ms}
            if done:
                row["dogru_index"] = it.answer_index
                row["durum"] = "bos" if q.chosen is None else ("dogru" if q.chosen == it.answer_index else "yanlis")
                row["cozum"] = explain(it, q.chosen)
            qs.append(row)
        out: dict[str, object] = {
            "id": e.id, "tur": e.kind, "baslik": e.title, "durum": e.status, "sure_ms": e.duration_ms,
            "kalan_ms": e.remaining_ms(now) if e.status == "devam" else None,
            "baslangic": e.started_at.isoformat(), "bitis_nedeni": e.finish_reason,
            "cevaplanan": sum(1 for q in e.questions if q.chosen is not None), "sorular": qs}
        if done:
            texts = {c: m.description for c, m in MISCONCEPTIONS.items()}
            rep = ex.report(e, by_id, graph, texts)
            l = get_learner(e.learner_id)
            pm = {n: v.p for n, v in l.mastery.items()}
            ls = lesson_catalog()
            plan = []
            for n in rep["zayif"]:
                m = l.mastery.get(n)
                path = [x for x in remediation_plan(graph, pm, n, threshold=MASTERY_THRESHOLD) if x != n] \
                    if n in graph.nodes else []
                plan.append({"dugum": n, "ad": graph.nodes[n].name if n in graph.nodes else n,
                             "ustalik": round(m.p, 4) if m else None, "ders": n in ls,
                             "once": [{"dugum": x, "ad": graph.nodes[x].name} for x in path[-3:]],
                             "sonraki_tekrar": srs.next_review(m.last, m.stability).isoformat()
                             if m and m.last else None})
            rep["calisma_plani"] = plan
            out["sonuc"] = rep
        return out

    def _exam_call(lid: str, eid: str, fn: Callable[[ex.ExamSession], object]) -> ex.ExamSession:
        now = clock()

        def apply(e: ex.ExamSession) -> ex.ExamSession:
            fn(e)
            return e
        try:
            return db.mutate_exam(lid, eid, apply, _exam_update(now))
        except NotFound as exc:
            raise HTTPException(404, "sınav yok") from exc
        except ex.ExamClosed as exc:
            raise HTTPException(409, "sınav tamamlandı") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc

    def _fresh(lid: str, e: ex.ExamSession | None) -> ex.ExamSession | None:
        """Süresi dolan açık sınavı (kimse istek atmasa da) okunurken teslim eder."""
        now = clock()
        if e is not None and e.status == "devam" and e.deadline is not None \
                and now > e.deadline + timedelta(milliseconds=ex.GRACE_MS):
            return _exam_call(lid, e.id, lambda x: ex.expire_if_due(x, now))
        return e

    def _open_exam(lid: str) -> ex.ExamSession | None:
        e = _fresh(lid, db.open_exam(lid))
        return e if e is not None and e.status == "devam" else None

    @app.get("/learners/{lid}/exams")
    def exams_list(lid: str) -> dict[str, object]:
        l = active_learner(lid)
        now = clock()
        cur = _open_exam(l.id)
        past = [x for x in db.list_exams(l.id, 30) if x.status == "tamamlandi"]
        free_left = None
        if paywall_on and not _entitled(l.id, now):
            week = sum(1 for x in db.list_exams(l.id, 30) if x.started_at > now - timedelta(days=7))
            free_left = max(0, FREE_EXAMS_PER_WEEK - week)
        return {"acik": _exam_summary(cur) if cur else None, "gecmis": [_exam_summary(x) for x in past],
                "ucretsiz_kalan": free_left,
                "bicimler": {"lgs": {"soru": ex.LGS_QUESTIONS, "dakika": ex.LGS_MINUTES, "sinif": ex.LGS_GRADE},
                             "konu": {"en_az": ex.TOPIC_MIN, "en_cok": ex.TOPIC_MAX, "konu_en_cok": ex.TOPIC_MAX_NODES,
                                      "soru_basi_sn": ex.PER_QUESTION_MS // 1000},
                             "net_kurali": f"{ex.WRONG_PENALTY} yanlış 1 doğruyu götürür"}}

    @app.post("/learners/{lid}/exams", status_code=201)
    def exam_start(lid: str, body: ExamStartIn) -> dict[str, object]:
        l = active_learner(lid)
        now = clock()
        if _open_exam(l.id) is not None:
            raise HTTPException(409, "Açık bir sınavın var: önce onu bitir ya da vazgeç.")
        if paywall_on and not _entitled(l.id, now) and sum(
                1 for x in db.list_exams(l.id, 30) if x.started_at > now - timedelta(days=7)) >= FREE_EXAMS_PER_WEEK:
            raise HTTPException(402, "Bu haftaki ücretsiz deneme hakkın doldu. Aboneliği velin başlatabilir.")
        published = db.published_items()
        seen: Counter[str] = Counter(a.item_id for a in db.activity(
            l.id, now - timedelta(days=60), now + timedelta(microseconds=1)) if a.item_id)
        rng = secrets.SystemRandom()
        try:
            if body.tur == "lgs":
                items = ex.build_lgs(published, graph, seen, rng)
                title, meta = "LGS Matematik Denemesi", {}
            elif body.tur == "konu":
                unknown = [n for n in body.dugumler if n not in graph.nodes]
                if unknown or not body.dugumler:
                    raise HTTPException(422, "geçersiz konu seçimi")
                items = ex.build_topic(published, body.dugumler, body.soru_sayisi, seen, rng)
                names = [graph.nodes[n].name for n in body.dugumler]
                title = "Konu testi: " + (names[0] if len(names) == 1 else f"{names[0]} +{len(names) - 1}")
                meta = {"dugumler": body.dugumler}
            else:
                prev = db.get_exam(l.id, body.kaynak_sinav or "")
                if prev is None:
                    raise HTTPException(404, "kaynak sınav yok")
                items = ex.build_retry(prev, published)
                title = f"Yanlışlarını tekrar çöz: {prev.title}"[:120]
                meta = {}
        except ex.ExamError as exc:
            raise HTTPException(422, str(exc)) from exc
        source = body.kaynak_sinav if body.tur == "yanlis" else None
        try:
            e = db.create_exam(l.id, lambda eid, _g: ex.new_session(eid, l.id, body.tur, title, items, now,
                                                                    timed=body.sureli, source_exam=source, meta=meta))
        except Conflict as exc:
            raise HTTPException(409, "Açık bir sınavın var: önce onu bitir ya da vazgeç.") from exc
        except ConsentRequired as exc:
            raise HTTPException(403, "veli onayı bekleniyor: veri işlenemez") from exc
        return _exam_out(e, now)

    @app.get("/learners/{lid}/exams/{eid}")
    def exam_get(lid: str, eid: str) -> dict[str, object]:
        active_learner(lid)
        e = _fresh(lid, db.get_exam(lid, eid))
        if e is None or e.status == "iptal":
            raise HTTPException(404, "sınav yok")
        return _exam_out(e, clock())

    @app.post("/learners/{lid}/exams/{eid}/answers")
    def exam_answer(lid: str, eid: str, body: ExamAnswerIn) -> dict[str, object]:
        active_learner(lid)
        now = clock()
        cur = db.get_exam(lid, eid)
        if cur is None:
            raise HTTPException(404, "sınav yok")
        if not 0 <= body.sira < len(cur.questions):
            raise HTTPException(422, "soru yok")
        rec = db.get_content(cur.questions[body.sira].item_id)
        n_opt = len(rec.item.options) if rec else 0
        accepted: list[bool] = []
        try:
            e = _exam_call(lid, eid, lambda x: accepted.append(
                ex.set_answer(x, body.sira, body.chosen_index, body.isaretli, body.sure_ms, n_opt, now)))
        except ex.ExamError as exc:
            raise HTTPException(422, str(exc)) from exc
        if accepted and not accepted[0]:
            raise HTTPException(409, "Süre doldu: sınavın teslim edildi.")
        return {"sira": body.sira, "secilen": e.questions[body.sira].chosen,
                "isaretli": e.questions[body.sira].flagged, "kalan_ms": e.remaining_ms(now),
                "cevaplanan": sum(1 for q in e.questions if q.chosen is not None)}

    @app.post("/learners/{lid}/exams/{eid}/submit")
    def exam_submit(lid: str, eid: str) -> dict[str, object]:
        active_learner(lid)
        now = clock()

        def go(x: ex.ExamSession) -> None:
            if not ex.expire_if_due(x, now):
                ex.finish(x, now, "teslim")
        return _exam_out(_exam_call(lid, eid, go), now)

    @app.post("/learners/{lid}/exams/{eid}/cancel")
    def exam_cancel(lid: str, eid: str) -> dict[str, str]:
        active_learner(lid)
        now = clock()
        _exam_call(lid, eid, lambda x: ex.cancel(x, now))
        return {"durum": "iptal"}

    # ---------------- canlı ders ----------------
    live_host = os.environ.get("TYMM_LIVE_HOST", "meet.jit.si")

    def _lesson_out(x: LiveLesson, now: datetime) -> dict[str, object]:
        return {"id": x.id, "sinif_id": x.classroom_id, "baslik": x.title, "baslangic": x.starts_at.isoformat(),
                "sure_dk": x.duration_min, "durum": live.status(now, x.starts_at, x.duration_min, x.cancelled_at is not None)}

    def _lesson_of(c: Classroom, lesson_id: str) -> LiveLesson:
        x = db.get_live_lesson(lesson_id)
        if x is None or x.classroom_id != c.id:
            raise HTTPException(404, "ders yok")
        return x

    def _open_url(x: LiveLesson, now: datetime) -> str:
        st = live.status(now, x.starts_at, x.duration_min, x.cancelled_at is not None)
        if st != "acik":
            raise HTTPException(409, {"planli": "ders henüz açık değil (10 dk önce açılır)", "bitti": "ders bitti",
                                      "iptal": "ders iptal edildi"}[st])
        return live.room_url(live_host, secret, x.id)

    @app.post("/classrooms/{cid}/live-lessons", status_code=201, dependencies=[Depends(require_teacher)])
    def create_live_lesson(body: LiveLessonIn, c: Classroom = Owned) -> dict[str, object]:
        now = clock()
        if body.starts_at.tzinfo is None:
            raise HTTPException(422, "başlangıç saat dilimi içermeli (ör. 2026-12-20T18:00:00+03:00)")
        starts = body.starts_at.astimezone(UTC)
        if starts < now - live.EARLY:
            raise HTTPException(422, "başlangıç geçmişte olamaz")
        return _lesson_out(db.create_live_lesson(c.id, body.title.strip(), starts, body.duration_min, now), now)

    @app.get("/classrooms/{cid}/live-lessons", dependencies=[Depends(require_teacher)])
    def list_live_lessons(c: Classroom = Owned) -> list[dict[str, object]]:
        now = clock()
        return [{**_lesson_out(x, now), "katilan": len(db.attendance(x.id)), "hedef": len(c.members)}
                for x in db.list_live_lessons(c.id)]

    @app.post("/classrooms/{cid}/live-lessons/{lesson_id}/join", dependencies=[Depends(require_teacher)])
    def teacher_join_lesson(lesson_id: str, c: Classroom = Owned) -> dict[str, str]:
        return {"url": _open_url(_lesson_of(c, lesson_id), clock())}

    @app.delete("/classrooms/{cid}/live-lessons/{lesson_id}", dependencies=[Depends(require_teacher)])
    def cancel_live_lesson(lesson_id: str, c: Classroom = Owned) -> dict[str, object]:
        x = _lesson_of(c, lesson_id)
        now = clock()
        return _lesson_out(db.cancel_live_lesson(x.id, now), now)

    @app.get("/classrooms/{cid}/live-lessons/{lesson_id}/attendance", dependencies=[Depends(require_teacher)])
    def lesson_attendance(lesson_id: str, c: Classroom = Owned) -> dict[str, object]:
        x = _lesson_of(c, lesson_id)
        seen = db.attendance(x.id)
        names = {m.id: m.name for m in _members(c)}
        return {"ders": _lesson_out(x, clock()),
                "katildi": [{"ogrenci_id": l, "ad": names.get(l, "?"), "giris": t.isoformat()}
                            for l, t in sorted(seen.items(), key=lambda kv: kv[1])],
                "katilmadi": [{"ogrenci_id": l, "ad": n} for l, n in names.items() if l not in seen]}

    @app.get("/learners/{lid}/live-lessons")
    def learner_live_lessons(lid: str) -> list[dict[str, object]]:
        l = get_learner(lid)
        now = clock()
        out = []
        for x in db.learner_live_lessons(l.id):
            o = _lesson_out(x, now)
            if o["durum"] != "bitti":
                out.append({**o, "katildi": l.id in db.attendance(x.id)})
        return out

    @app.post("/learners/{lid}/live-lessons/{lesson_id}/join")
    def learner_join_lesson(lid: str, lesson_id: str) -> dict[str, str]:
        l = active_learner(lid)
        x = db.get_live_lesson(lesson_id)
        if x is None or lesson_id not in {y.id for y in db.learner_live_lessons(l.id)}:
            raise HTTPException(404, "ders yok")
        url = _open_url(x, clock())
        db.record_attendance(x.id, l.id, clock())
        return {"url": url}

    @app.get("/learners/{lid}/progress")
    def learner_progress(lid: str) -> list[dict[str, object]]:
        l = active_learner(lid)
        now = clock()
        out: list[dict[str, object]] = []
        for n in graph.topological_order(set(graph.nodes)):
            m = l.mastery.get(n)
            status = panels.mastery_label(m, now)
            out.append({"dugum": n, "ad": graph.nodes[n].name, "durum": status, "etiket": panels.LABELS[status],
                        "p": round(m.p, 3) if m else None})
        return out

    @app.post("/learners/{lid}/classrooms/join")
    def join_classroom(lid: str, body: CodeIn) -> dict[str, object]:
        l = active_learner(lid)
        try:
            c = signer.verify(body.code.strip(), "class-join")
        except authn.TokenError as exc:
            raise HTTPException(422, "kod geçersiz veya süresi dolmuş") from exc
        try:
            room = db.add_members(c.sub, [l.id], clock())
        except NotFound as exc:
            raise HTTPException(404, "sınıf yok") from exc
        return {"sinif": {"id": room.id, "ad": room.name, "ogretmen": room.teacher_name}}

    @app.get("/learners/{lid}/assignments")
    def learner_assignments(lid: str) -> list[dict[str, object]]:
        l = active_learner(lid)
        now = clock()
        assigned = db.learner_assignments(l.id)
        if not assigned:
            return []
        acts = db.activity(l.id, min(a.created_at for a in assigned), now + timedelta(microseconds=1))
        return [{**_assignment_out(a), **panels.assignment_progress(a, acts, now.date())} for a in assigned]

    web = web_dir if web_dir is not None else os.environ.get("TYMM_WEB_DIR", "")
    if web:
        from fastapi.staticfiles import StaticFiles

        if not os.path.isfile(os.path.join(web, "index.html")):
            raise RuntimeError(f"ön yüz derlemesi yok: {web}/index.html (cd web && npm run build)")
        app.mount("/app", StaticFiles(directory=web, html=True), name="web")
    return app


