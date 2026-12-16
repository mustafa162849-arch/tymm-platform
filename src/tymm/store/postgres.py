"""PostgreSQL deposu.

- Her işlem `app.tenant_id` ayarlı tek bir veritabanı işlemidir; kiracı izolasyonunu RLS uygular.
- Uygulama rolü süper kullanıcı veya BYPASSRLS ise başlatma reddedilir (RLS sessizce devre dışı kalmasın).
- Değiştiren işlemler ilgili satırı `FOR UPDATE` ile kilitler; kayıp güncelleme olmaz.
- Yayın kapısı ve veli onayı veritabanı tetikleyicileriyle ikinci kez denetlenir.
"""
from __future__ import annotations

import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from typing import Any, TypeVar

import psycopg
from psycopg.rows import tuple_row
from psycopg.types.json import Jsonb
from psycopg_pool import ConnectionPool

from ..diagnostic import DiagnosticSession, from_json, mastery_writes, to_json
from ..feynman.session import (
    FeynmanSession,
    Turn,
    assessment_from_json,
    assessment_to_json,
    turns_from_json,
    turns_to_json,
)
from ..graph import CurriculumGraph, Edge, EdgeKind, Node, NodeKind
from ..learner import srs
from ..learner.notify import Notification
from ..model import Item
from ..pipeline import ContentRecord, Signature, TransitionError
from ..sos.session import SosSession, Tutor
from ..sos.session import from_json as sos_from_json
from ..sos.session import to_json as sos_to_json
from .base import (
    AttemptOutcome,
    Conflict,
    ConsentRequired,
    ErrorEntry,
    InvalidChoice,
    Learner,
    Mastery,
    NotFound,
    SosWorld,
)
from .serde import content_hash, item_from_json, item_to_json, report_from_json, report_to_json

T = TypeVar("T")
Conn = psycopg.Connection[tuple[Any, ...]]

_LATEST = ("JOIN LATERAL (SELECT id, payload FROM item_version WHERE item_id = i.id "
           "ORDER BY version_no DESC LIMIT 1) v ON true")


class StoreConfigError(RuntimeError):
    pass


def _uuid(s: str) -> uuid.UUID | None:
    try:
        return uuid.UUID(s)
    except (ValueError, AttributeError, TypeError):
        return None


class PostgresStore:
    def __init__(self, dsn: str, tenant_id: str, *, min_size: int = 1, max_size: int = 10,
                 allow_rls_bypass: bool = False) -> None:
        tid = _uuid(tenant_id)
        if tid is None:
            raise StoreConfigError("TYMM_TENANT_ID geçerli bir UUID olmalı")
        self._tenant = str(tid)
        self._pool: ConnectionPool[Conn] = ConnectionPool(
            dsn, min_size=min_size, max_size=max_size, open=True, kwargs={"row_factory": tuple_row})
        try:
            self._check_role(allow_rls_bypass)
            self._load_catalog()
        except Exception:
            self._pool.close()
            raise

    # ---------------- altyapı ----------------
    @contextmanager
    def _tx(self) -> Iterator[Conn]:
        with self._pool.connection() as conn, conn.transaction():
            conn.execute("SELECT set_config('app.tenant_id', %s, true)", (self._tenant,))
            yield conn

    def _check_role(self, allow_bypass: bool) -> None:
        with self._tx() as conn:
            row = conn.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user").fetchone()
            if row and (row[0] or row[1]) and not allow_bypass:
                raise StoreConfigError("veritabanı kullanıcısı RLS'yi atlıyor (süper kullanıcı/BYPASSRLS); "
                                       "kiracı izolasyonu için ayrı uygulama rolü kullanın")
            if conn.execute("SELECT 1 FROM tenant WHERE id = %s", (self._tenant,)).fetchone() is None:
                raise StoreConfigError(f"kiracı yok: {self._tenant}")

    def _load_catalog(self) -> None:
        with self._tx() as conn:
            ver = conn.execute("SELECT id FROM curriculum_version ORDER BY effective_date DESC, created_at DESC "
                               "LIMIT 1").fetchone()
            if ver is None:
                raise StoreConfigError("program grafı yüklenmemiş: python -m tymm.db seed")
            g = CurriculumGraph()
            self._node_uuid: dict[str, uuid.UUID] = {}
            code_of: dict[uuid.UUID, str] = {}
            for nid, code, kind, name, grade, ref in conn.execute(
                    "SELECT id, code, kind, name, grade, source_ref FROM curriculum_node WHERE version_id = %s "
                    "ORDER BY code", (ver[0],)):
                g.add_node(Node(code, NodeKind(kind), name, ref, grade))
                self._node_uuid[code] = nid
                code_of[nid] = code
            for src, dst, kind, w in conn.execute(
                    "SELECT e.from_id, e.to_id, e.kind, e.weight FROM curriculum_edge e "
                    "JOIN curriculum_node n ON n.id = e.from_id WHERE n.version_id = %s "
                    "ORDER BY e.from_id, e.to_id, e.kind", (ver[0],)):
                g.add_edge(Edge(code_of[src], code_of[dst], EdgeKind(kind), float(w)))
            self._mis_uuid: dict[str, uuid.UUID] = {
                code: mid for mid, code in conn.execute("SELECT id, code FROM misconception")}
        self._graph = g

    @property
    def graph(self) -> CurriculumGraph:
        return self._graph

    def ping(self) -> None:
        with self._tx() as conn:
            conn.execute("SELECT 1")

    def close(self) -> None:
        self._pool.close()

    def _audit(self, conn: Conn, action: str, otype: str, oid: object, before: dict[str, Any] | None,
               after: dict[str, Any] | None) -> None:
        conn.execute("INSERT INTO audit_log(tenant_id, action, object_type, object_id, before, after) "
                     "VALUES (%s,%s,%s,%s,%s,%s)",
                     (self._tenant, action, otype, str(oid), Jsonb(before) if before is not None else None,
                      Jsonb(after) if after is not None else None))

    # ---------------- içerik ----------------
    def put_content(self, rec: ContentRecord) -> tuple[ContentRecord, bool]:
        node = self._node_uuid.get(rec.item.node_id)
        if node is None:
            raise ValueError(f"düğüm veritabanında yok: {rec.item.node_id}")
        with self._tx() as conn:
            row = conn.execute(
                "INSERT INTO item(tenant_id, node_id, status, content_key) VALUES (%s,%s,%s,%s) "
                "ON CONFLICT (tenant_id, content_key) WHERE content_key IS NOT NULL DO NOTHING RETURNING id",
                (self._tenant, node, rec.state, rec.item.id)).fetchone()
            if row is None:   # aynı soru zaten var: dokunmadan döndür
                existing = self._load(conn, rec.item.id, lock=False)
                assert existing is not None
                return existing, False
            iid = row[0]
            payload = {"item": item_to_json(rec.item), "report": report_to_json(rec.report)}
            vid = conn.execute(
                "INSERT INTO item_version(tenant_id, item_id, version_no, stem, answer_key, cognitive_level, "
                "generator, payload, content_hash) VALUES (%s,%s,1,%s,%s,%s,%s,%s,%s) RETURNING id",
                (self._tenant, iid, rec.item.stem, rec.item.answer_index, rec.item.cognitive_level,
                 rec.item.generator, Jsonb(payload), content_hash(payload))).fetchone()
            assert vid is not None
            for pos, opt in enumerate(rec.item.options):
                mis = None
                if opt.misconception is not None:
                    mis = self._mis_uuid.get(opt.misconception)
                    if mis is None:
                        raise ValueError(f"yanılgı kataloğu veritabanında yok: {opt.misconception}")
                conn.execute("INSERT INTO item_option(tenant_id, item_version_id, position, text, is_correct, "
                             "misconception_id) VALUES (%s,%s,%s,%s,%s,%s)",
                             (self._tenant, vid[0], pos, opt.text, pos == rec.item.answer_index, mis))
            for a in rec.report.axes:
                conn.execute("INSERT INTO review_report(tenant_id, item_version_id, axis, score, findings, "
                             "decision, confidence) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                             (self._tenant, vid[0], a.axis, a.score, Jsonb(a.findings), rec.report.decision,
                              rec.report.confidence))
            self._persist_changes(conn, iid, vid[0], rec, 0, 0, None)
            out = self._load(conn, rec.item.id, lock=False)
            assert out is not None
            return out, True

    def _load(self, conn: Conn, key: str, *, lock: bool) -> ContentRecord | None:
        row = conn.execute(
            f"SELECT i.id, i.status, v.id, v.payload FROM item i {_LATEST} "
            f"WHERE i.content_key = %s {'FOR UPDATE OF i' if lock else ''}", (key,)).fetchone()
        if row is None:
            return None
        iid, status, vid, payload = row
        rec = ContentRecord(item_from_json(payload["item"]), report_from_json(payload["report"]), state=status)
        rec.signatures = [Signature(r[0], r[1], r[2], r[3]) for r in conn.execute(
            "SELECT a.email, h.stage, h.decision, h.at FROM human_decision h JOIN account a ON a.id = h.reviewer_id "
            "WHERE h.item_version_id = %s ORDER BY h.at, h.id", (vid,))]
        rec.audit = [(r[0], r[1], r[2]) for r in conn.execute(
            "SELECT before->>'state', after->>'state', after->>'actor' FROM audit_log "
            "WHERE object_type = 'item' AND object_id = %s ORDER BY id", (str(iid),))]
        return rec

    def _reviewer(self, conn: Conn, handle: str, stage: str) -> uuid.UUID:
        # Faz 2'de gerçek kimlik doğrulamasıyla değişecek: imzacı, tutamağı (email sütunu) ile hesaplanır.
        row = conn.execute(
            "INSERT INTO account(tenant_id, email, display_name, role) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT (tenant_id, email) DO UPDATE SET email = EXCLUDED.email RETURNING id",
            (self._tenant, handle, handle, "uzman" if stage == "alan_uzmani" else "editor")).fetchone()
        assert row is not None
        rid: uuid.UUID = row[0]
        return rid

    def _persist_changes(self, conn: Conn, iid: uuid.UUID, vid: uuid.UUID, rec: ContentRecord,
                         n_sig: int, n_audit: int, prev_state: str | None) -> None:
        for s in rec.signatures[n_sig:]:
            conn.execute("INSERT INTO human_decision(tenant_id, item_version_id, reviewer_id, stage, decision, at) "
                         "VALUES (%s,%s,%s,%s,%s,%s)",
                         (self._tenant, vid, self._reviewer(conn, s.reviewer_id, s.stage), s.stage, s.decision, s.at))
        if prev_state is not None and rec.state != prev_state:
            try:
                with conn.transaction():   # kayıt noktası: tetikleyici reddederse anlamlı hata
                    conn.execute("UPDATE item SET status = %s WHERE id = %s", (rec.state, iid))
            except psycopg.errors.RaiseException as exc:
                raise TransitionError(exc.diag.message_primary or str(exc)) from exc
        for frm, to, actor in rec.audit[n_audit:]:
            self._audit(conn, "gecis" if frm != to else "imza", "item", iid, {"state": frm},
                        {"state": to, "actor": actor})

    def get_content(self, item_id: str) -> ContentRecord | None:
        with self._tx() as conn:
            return self._load(conn, item_id, lock=False)

    def mutate_content(self, item_id: str, fn: Callable[[ContentRecord], T]) -> T:
        with self._tx() as conn:
            row = conn.execute(f"SELECT i.id, v.id FROM item i {_LATEST} WHERE i.content_key = %s FOR UPDATE OF i",
                               (item_id,)).fetchone()
            if row is None:
                raise NotFound(item_id)
            rec = self._load(conn, item_id, lock=False)
            assert rec is not None
            n_sig, n_audit, prev = len(rec.signatures), len(rec.audit), rec.state
            out = fn(rec)   # hata atarsa işlem geri alınır
            self._persist_changes(conn, row[0], row[1], rec, n_sig, n_audit, prev)
            return out

    def published_items(self) -> list[Item]:
        with self._tx() as conn:
            return [item_from_json(r[0]["item"]) for r in conn.execute(
                f"SELECT v.payload FROM item i {_LATEST} WHERE i.status = 'yayinda' ORDER BY i.created_at, i.id")]

    # ---------------- öğrenci ----------------
    def create_learner(self, name: str, grade: int, birth_year: int, approved: bool, at: datetime) -> Learner:
        with self._tx() as conn:
            row = conn.execute("INSERT INTO account(tenant_id, display_name, birth_year, role, status, created_at) "
                               "VALUES (%s,%s,%s,'ogrenci',%s,%s) RETURNING id",
                               (self._tenant, name, birth_year, "aktif" if approved else "beklemede", at)).fetchone()
            assert row is not None
            conn.execute("INSERT INTO learner_profile(account_id, tenant_id, grade) VALUES (%s,%s,%s)",
                         (row[0], self._tenant, grade))
            self._audit(conn, "ogrenci_kaydi", "account", row[0], None, {"approved": approved})
            return Learner(str(row[0]), name, grade, birth_year, approved)

    def _lock_learner(self, conn: Conn, lid: str) -> tuple[uuid.UUID, str]:
        u = _uuid(lid)
        row = None if u is None else conn.execute(
            "SELECT a.id, a.status FROM account a JOIN learner_profile p ON p.account_id = a.id "
            "WHERE a.id = %s AND a.status <> 'silindi' FOR UPDATE OF a", (u,)).fetchone()
        if row is None:
            raise NotFound(lid)
        return row[0], row[1]

    def get_learner(self, lid: str) -> Learner | None:
        u = _uuid(lid)
        if u is None:
            return None
        with self._tx() as conn:
            row = conn.execute("SELECT a.display_name, p.grade, a.birth_year, a.status FROM account a "
                               "JOIN learner_profile p ON p.account_id = a.id "
                               "WHERE a.id = %s AND a.status <> 'silindi'", (u,)).fetchone()
            if row is None:
                return None
            l = Learner(str(u), row[0], row[1], row[2], row[3] == "aktif")
            for code, p, s, last in conn.execute(
                    "SELECT n.code, m.p_known, m.stability_days, m.last_review FROM mastery_state m "
                    "JOIN curriculum_node n ON n.id = m.node_id WHERE m.learner_id = %s ORDER BY n.code", (u,)):
                l.mastery[code] = Mastery(float(p), float(s), last)
            l.errors = [ErrorEntry(r[0], r[1] or "", r[2], r[3] == "kapandi") for r in conn.execute(
                "SELECT COALESCE(i.content_key, 'sos:' || so.id::text), COALESCE(n.code, sn.code), mc.code, e.status "
                "FROM error_notebook_entry e "
                "LEFT JOIN attempt a ON a.id = e.attempt_id LEFT JOIN item_version iv ON iv.id = a.item_version_id "
                "LEFT JOIN item i ON i.id = iv.item_id LEFT JOIN curriculum_node n ON n.id = i.node_id "
                "LEFT JOIN sos_session so ON so.id = e.sos_session_id "
                "LEFT JOIN curriculum_node sn ON sn.id = so.node_id "
                "LEFT JOIN misconception mc ON mc.id = e.misconception_id "
                "WHERE e.learner_id = %s ORDER BY COALESCE(a.at, so.closed_at), e.id", (u,))]
            last_row = conn.execute("SELECT max(at) FROM attempt WHERE learner_id = %s", (u,)).fetchone()
            l.last_activity = last_row[0] if last_row else None
            return l

    def approve_guardian(self, lid: str, at: datetime) -> None:
        with self._tx() as conn:
            sid, status = self._lock_learner(conn, lid)
            if status == "aktif":
                return
            # Faz 2: veli kimliği doğrulanarak bağlanacak. Şimdilik beyan; yöntem kayda geçer.
            gid = conn.execute("INSERT INTO account(tenant_id, display_name, role) "
                               "VALUES (%s,'veli (beyan, doğrulanmamış)','veli') RETURNING id",
                               (self._tenant,)).fetchone()
            assert gid is not None
            conn.execute("INSERT INTO guardian_link(tenant_id, student_id, guardian_id, approval_status, approved_at, "
                         "approval_method, policy_version) VALUES (%s,%s,%s,'onayli',%s,'api_beyan','v0')",
                         (self._tenant, sid, gid[0], at))
            conn.execute("INSERT INTO consent(tenant_id, account_id, kind, policy_version, granted, at) "
                         "VALUES (%s,%s,'veri_isleme','v0',true,%s)", (self._tenant, sid, at))
            conn.execute("UPDATE account SET status = 'aktif' WHERE id = %s", (sid,))
            self._audit(conn, "veli_onayi", "account", sid, {"status": status}, {"status": "aktif"})

    def record_attempt(self, lid: str, item_id: str, chosen_index: int, duration_ms: int, at: datetime,
                       update: Callable[[Mastery, bool], None]) -> AttemptOutcome:
        with self._tx() as conn:
            sid, status = self._lock_learner(conn, lid)
            if status != "aktif":
                raise ConsentRequired(lid)
            row = conn.execute(f"SELECT i.node_id, v.id, v.payload FROM item i {_LATEST} "
                               "WHERE i.content_key = %s AND i.status = 'yayinda' FOR SHARE OF i",
                               (item_id,)).fetchone()
            if row is None:
                raise NotFound(item_id)
            node, vid, payload = row
            item = item_from_json(payload["item"])
            if chosen_index >= len(item.options):
                raise InvalidChoice(chosen_index)
            correct = chosen_index == item.answer_index
            opt = conn.execute("SELECT id, misconception_id FROM item_option WHERE item_version_id = %s "
                               "AND position = %s", (vid, chosen_index)).fetchone()
            assert opt is not None
            m = self._lock_mastery(conn, sid, node)
            update(m, correct)
            try:
                with conn.transaction():
                    aid = conn.execute(
                        "INSERT INTO attempt(tenant_id, learner_id, item_version_id, context, chosen_option_id, "
                        "correct, duration_ms, at) VALUES (%s,%s,%s,'calisma',%s,%s,%s,%s) RETURNING id",
                        (self._tenant, sid, vid, opt[0], correct, duration_ms, at)).fetchone()
            except psycopg.errors.RaiseException as exc:
                raise ConsentRequired(exc.diag.message_primary or str(exc)) from exc
            assert aid is not None
            self._upsert_mastery(conn, sid, node, m)
            mis = None if correct else item.options[chosen_index].misconception
            if not correct:
                conn.execute("INSERT INTO error_notebook_entry(tenant_id, learner_id, attempt_id, reason, "
                             "misconception_id) VALUES (%s,%s,%s,%s,%s)",
                             (self._tenant, sid, aid[0], "yanilgi" if opt[1] else "bilinmiyor", opt[1]))
            return AttemptOutcome(item.node_id, correct, m, mis)

    def _lock_mastery(self, conn: Conn, sid: uuid.UUID, node: uuid.UUID) -> Mastery:
        ms = conn.execute("SELECT p_known, stability_days, last_review FROM mastery_state "
                          "WHERE learner_id = %s AND node_id = %s FOR UPDATE", (sid, node)).fetchone()
        return Mastery(float(ms[0]), float(ms[1]), ms[2]) if ms else Mastery()

    def _upsert_mastery(self, conn: Conn, sid: uuid.UUID, node: uuid.UUID, m: Mastery) -> None:
        nxt = srs.next_review(m.last, m.stability) if m.last else None
        conn.execute(
            "INSERT INTO mastery_state(tenant_id, learner_id, node_id, p_known, stability_days, last_review, "
            "next_review) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (learner_id, node_id) DO UPDATE SET "
            "p_known = EXCLUDED.p_known, stability_days = EXCLUDED.stability_days, "
            "last_review = EXCLUDED.last_review, next_review = EXCLUDED.next_review",
            (self._tenant, sid, node, m.p, m.stability, m.last, nxt))

    def deliver_notifications(self, lid: str, day: date, at: datetime,
                              compute: Callable[[int], list[Notification]]) -> list[Notification]:
        start = datetime.combine(day, time(0), tzinfo=at.tzinfo)
        with self._tx() as conn:
            sid, _ = self._lock_learner(conn, lid)   # aynı öğrenciye eşzamanlı istekler limiti aşamaz
            row = conn.execute("SELECT count(*) FROM notification WHERE account_id = %s AND sent_at >= %s "
                               "AND sent_at < %s", (sid, start, start + timedelta(days=1))).fetchone()
            out = compute(int(row[0]) if row else 0)
            for n in out:
                conn.execute("INSERT INTO notification(tenant_id, account_id, trigger, reason, sent_at) "
                             "VALUES (%s,%s,%s,%s,%s)", (self._tenant, sid, n.trigger, n.reason, at))
            return out

    # ---------------- Feynman ----------------
    _FEYN_COLS = ("SELECT f.id, f.learner_id, n.code, f.status, f.turns, f.started_at, f.assessment, f.mastery_bonus, "
                  "f.active_ms, f.completed_at, f.reasons FROM feynman_session f "
                  "JOIN curriculum_node n ON n.id = f.node_id ")

    @staticmethod
    def _feyn(row: tuple[Any, ...]) -> FeynmanSession:
        return FeynmanSession(str(row[0]), str(row[1]), row[2], row[3], turns_from_json(row[4]), row[5],
                              assessment_from_json(row[6]), float(row[7]), int(row[8]), row[9], list(row[10]))

    def create_feynman(self, lid: str, node_id: str, opening: str, at: datetime) -> FeynmanSession:
        node = self._node_uuid.get(node_id)
        if node is None:
            raise NotFound(node_id)
        with self._tx() as conn:
            sid, status = self._lock_learner(conn, lid)
            if status != "aktif":
                raise ConsentRequired(lid)
            s = FeynmanSession("", str(sid), node_id, "acik", [Turn("yz", opening, at)], at)
            row = conn.execute("INSERT INTO feynman_session(tenant_id, learner_id, node_id, turns, started_at) "
                               "VALUES (%s,%s,%s,%s,%s) RETURNING id",
                               (self._tenant, sid, node, Jsonb(turns_to_json(s.turns)), at)).fetchone()
            assert row is not None
            s.id = str(row[0])
            return s

    def get_feynman(self, lid: str, sid: str) -> FeynmanSession | None:
        lu, su = _uuid(lid), _uuid(sid)
        if lu is None or su is None:
            return None
        with self._tx() as conn:
            row = conn.execute(self._FEYN_COLS + "WHERE f.id = %s AND f.learner_id = %s", (su, lu)).fetchone()
            return self._feyn(row) if row else None

    def list_feynman(self, lid: str) -> list[FeynmanSession]:
        lu = _uuid(lid)
        if lu is None:
            return []
        with self._tx() as conn:
            return [self._feyn(r) for r in conn.execute(
                self._FEYN_COLS + "WHERE f.learner_id = %s ORDER BY f.started_at DESC, f.id", (lu,))]

    def mutate_feynman(self, lid: str, sid: str, fn: Callable[[FeynmanSession, Mastery], T]) -> T:
        su = _uuid(sid)
        with self._tx() as conn:
            learner, status = self._lock_learner(conn, lid)
            row = None if su is None else conn.execute(
                self._FEYN_COLS + "WHERE f.id = %s AND f.learner_id = %s FOR UPDATE OF f", (su, learner)).fetchone()
            if row is None:
                raise NotFound(sid)
            if status != "aktif":
                raise ConsentRequired(lid)
            s = self._feyn(row)
            node = self._node_uuid[s.node_id]
            m = self._lock_mastery(conn, learner, node)
            before = m.p
            out = fn(s, m)
            a = s.assessment
            conn.execute(
                "UPDATE feynman_session SET status = %s, turns = %s, assessment = %s, score = %s, passed = %s, "
                "mastery_bonus = %s, active_ms = %s, completed_at = %s, reasons = %s WHERE id = %s",
                (s.status, Jsonb(turns_to_json(s.turns)), Jsonb(assessment_to_json(a)) if a else None,
                 a.total if a else None, a.passed if a and s.status == "tamamlandi" else None, s.mastery_bonus,
                 s.active_ms, s.completed_at, Jsonb(s.reasons), su))
            if m.p != before:
                self._upsert_mastery(conn, learner, node, m)
                self._audit(conn, "feynman_bonus", "feynman_session", su, {"p": before}, {"p": m.p})
            return out

    # ---------------- tanılama ----------------
    _DIAG_COLS = ("SELECT id, learner_id, status, started_at, active_ms, completed_at, state "
                  "FROM diagnostic_session ")

    @staticmethod
    def _diag(r: tuple[Any, ...]) -> DiagnosticSession:
        return from_json(str(r[0]), str(r[1]), r[2], r[3], int(r[4]), r[5], r[6])

    def create_diagnostic(self, lid: str, make: Callable[[str, int], DiagnosticSession]) -> DiagnosticSession:
        with self._tx() as conn:
            sid, status = self._lock_learner(conn, lid)
            if status != "aktif":
                raise ConsentRequired(lid)
            grade = conn.execute("SELECT grade FROM learner_profile WHERE account_id = %s", (sid,)).fetchone()
            assert grade is not None
            did = uuid.uuid4()
            d = make(str(did), int(grade[0]))
            try:
                with conn.transaction():
                    conn.execute("INSERT INTO diagnostic_session(id, tenant_id, learner_id, status, state, active_ms, "
                                 "started_at, completed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                                 (did, self._tenant, sid, d.status, Jsonb(to_json(d)), d.active_ms, d.started_at,
                                  d.completed_at))
            except psycopg.errors.UniqueViolation as exc:
                raise Conflict("açık tanılama var") from exc
            return d

    def get_diagnostic(self, lid: str, did: str) -> DiagnosticSession | None:
        lu, du = _uuid(lid), _uuid(did)
        if lu is None or du is None:
            return None
        with self._tx() as conn:
            r = conn.execute(self._DIAG_COLS + "WHERE id = %s AND learner_id = %s", (du, lu)).fetchone()
            return self._diag(r) if r else None

    def open_diagnostic(self, lid: str) -> DiagnosticSession | None:
        lu = _uuid(lid)
        if lu is None:
            return None
        with self._tx() as conn:
            r = conn.execute(self._DIAG_COLS + "WHERE learner_id = %s AND status <> 'tamamlandi'", (lu,)).fetchone()
            return self._diag(r) if r else None

    def mutate_diagnostic(self, lid: str, did: str, fn: Callable[[DiagnosticSession], T]) -> T:
        du = _uuid(did)
        with self._tx() as conn:
            learner, status = self._lock_learner(conn, lid)
            r = None if du is None else conn.execute(
                self._DIAG_COLS + "WHERE id = %s AND learner_id = %s FOR UPDATE", (du, learner)).fetchone()
            if r is None:
                raise NotFound(did)
            if status != "aktif":
                raise ConsentRequired(lid)
            d = self._diag(r)
            n_answers, was_done = len(d.answers), d.status == "tamamlandi"
            out = fn(d)
            for a in d.answers[n_answers:]:
                row = conn.execute(
                    f"SELECT v.id, o.id, o.misconception_id FROM item i {_LATEST} "
                    "JOIN item_option o ON o.item_version_id = v.id AND o.position = %s WHERE i.content_key = %s",
                    (a.chosen_index, a.item_id)).fetchone()
                if row is None:
                    raise NotFound(a.item_id)
                try:
                    with conn.transaction():
                        aid = conn.execute(
                            "INSERT INTO attempt(tenant_id, learner_id, item_version_id, context, chosen_option_id, "
                            "correct, duration_ms, at) VALUES (%s,%s,%s,'tani',%s,%s,%s,%s) RETURNING id",
                            (self._tenant, learner, row[0], row[1], a.correct, a.duration_ms, a.at)).fetchone()
                except psycopg.errors.RaiseException as exc:
                    raise ConsentRequired(exc.diag.message_primary or str(exc)) from exc
                assert aid is not None
                if row[2] is not None:
                    conn.execute("INSERT INTO error_notebook_entry(tenant_id, learner_id, attempt_id, reason, "
                                 "misconception_id) VALUES (%s,%s,%s,'yanilgi',%s)",
                                 (self._tenant, learner, aid[0], row[2]))
            if not was_done and d.status == "tamamlandi":
                for code, p in mastery_writes(d).items():
                    node = self._node_uuid[code]
                    m = self._lock_mastery(conn, learner, node)
                    m.p, m.last = p, d.completed_at
                    self._upsert_mastery(conn, learner, node, m)
                self._audit(conn, "tanilama_tamamlandi", "diagnostic_session", du, None,
                            {"olculen": len(mastery_writes(d)), "madde": len(d.answers)})
            conn.execute("UPDATE diagnostic_session SET status = %s, state = %s, active_ms = %s, completed_at = %s "
                         "WHERE id = %s", (d.status, Jsonb(to_json(d)), d.active_ms, d.completed_at, du))
            return out

    # ---------------- SOS ----------------
    _SOS_COLS = ("SELECT s.id, s.learner_id, n.code, s.status, s.created_at, s.tutor_id, s.escalated_at, "
                 "s.assigned_at, s.closed_at, s.state FROM sos_session s "
                 "LEFT JOIN curriculum_node n ON n.id = s.node_id ")

    @staticmethod
    def _sos(r: tuple[Any, ...]) -> SosSession:
        return sos_from_json(str(r[0]), str(r[1]), r[2], r[3], r[4], str(r[5]) if r[5] else None, r[6], r[7], r[8],
                             r[9])

    def create_sos(self, lid: str, make: Callable[[str], SosSession]) -> SosSession:
        with self._tx() as conn:
            learner, status = self._lock_learner(conn, lid)
            if status != "aktif":
                raise ConsentRequired(lid)
            sid = uuid.uuid4()
            s = make(str(sid))
            s.learner_id = str(learner)
            conn.execute("INSERT INTO sos_session(id, tenant_id, learner_id, node_id, status, state, created_at) "
                         "VALUES (%s,%s,%s,%s,%s,%s,%s)",
                         (sid, self._tenant, learner, self._node_uuid.get(s.node_id or ""), s.status,
                          Jsonb(sos_to_json(s)), s.created_at))
            return s

    def get_sos(self, sid: str) -> SosSession | None:
        su = _uuid(sid)
        if su is None:
            return None
        with self._tx() as conn:
            r = conn.execute(self._SOS_COLS + "WHERE s.id = %s", (su,)).fetchone()
            return self._sos(r) if r else None

    def create_tutor(self, name: str, subjects: list[str], capacity: int) -> Tutor:
        with self._tx() as conn:
            r = conn.execute("INSERT INTO account(tenant_id, display_name, role) VALUES (%s,%s,'ogretmen') "
                             "RETURNING id", (self._tenant, name)).fetchone()
            assert r is not None
            conn.execute("INSERT INTO tutor_profile(account_id, tenant_id, subjects, capacity) VALUES (%s,%s,%s,%s)",
                         (r[0], self._tenant, subjects, capacity))
            return Tutor(str(r[0]), name, list(subjects), False, capacity)

    def sos_tx(self, fn: Callable[[SosWorld], T], include: str | None = None) -> T:
        inc = _uuid(include) if include else None
        with self._tx() as conn:
            # kiracı başına seri: eşleştirme ve kuyruk sırası yarışsız
            conn.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 7))", (self._tenant,))
            tutors = {str(r[0]): Tutor(str(r[0]), r[1], list(r[2]), r[3], r[4], float(r[5]), r[6]) for r in conn.execute(
                "SELECT t.account_id, a.display_name, t.subjects, t.online, t.capacity, t.rating_sum, t.rating_count "
                "FROM tutor_profile t JOIN account a ON a.id = t.account_id ORDER BY t.account_id")}
            rows = conn.execute(self._SOS_COLS + "WHERE s.status <> 'kapandi' OR s.id = %s ORDER BY s.created_at, s.id",
                                (inc,)).fetchall()
            sessions = {str(r[0]): self._sos(r) for r in rows}
            before_s = {k: (v.status, v.tutor_id, sos_to_json(v)) for k, v in sessions.items()}
            before_t = {k: (v.online, v.capacity, v.rating_sum, v.rating_count, tuple(v.subjects))
                        for k, v in tutors.items()}
            world = SosWorld(tutors, sessions)
            out = fn(world)
            for k, t in world.tutors.items():
                if before_t.get(k) != (t.online, t.capacity, t.rating_sum, t.rating_count, tuple(t.subjects)):
                    conn.execute("UPDATE tutor_profile SET online = %s, capacity = %s, rating_sum = %s, "
                                 "rating_count = %s, subjects = %s WHERE account_id = %s",
                                 (t.online, t.capacity, t.rating_sum, t.rating_count, t.subjects, uuid.UUID(k)))
            for k, s in world.sessions.items():
                if before_s.get(k) == (s.status, s.tutor_id, sos_to_json(s)):
                    continue
                conn.execute("UPDATE sos_session SET status = %s, tutor_id = %s, escalated_at = %s, assigned_at = %s, "
                             "closed_at = %s, state = %s WHERE id = %s",
                             (s.status, uuid.UUID(s.tutor_id) if s.tutor_id else None, s.escalated_at, s.assigned_at,
                              s.closed_at, Jsonb(sos_to_json(s)), uuid.UUID(k)))
                if before_s[k][0] != "kapandi" and s.status == "kapandi":
                    for code in s.misconceptions:
                        conn.execute("INSERT INTO error_notebook_entry(tenant_id, learner_id, sos_session_id, reason, "
                                     "misconception_id) VALUES (%s,%s,%s,'yanilgi',%s)",
                                     (self._tenant, uuid.UUID(s.learner_id), uuid.UUID(k), self._mis_uuid.get(code)))
                    self._audit(conn, "sos_kapandi", "sos_session", k, None,
                                {"tutor": s.tutor_id, "bekleme_sn": s.wait_seconds, "ipucu": s.hints_used})
            return out
