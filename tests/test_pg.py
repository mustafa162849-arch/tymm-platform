"""Gerçek PostgreSQL üzerinde şema doğrulaması. TYMM_PG_ADMIN_DSN ayarlıysa çalışır, yoksa atlanır.

Örnek: TYMM_PG_ADMIN_DSN="host=/tmp port=5433 user=postgres dbname=postgres"
"""
import os
import pathlib
import uuid

import pytest

psycopg2 = pytest.importorskip("psycopg2")
ADMIN = os.environ.get("TYMM_PG_ADMIN_DSN")
pytestmark = [pytest.mark.pg, pytest.mark.skipif(not ADMIN, reason="TYMM_PG_ADMIN_DSN yok")]
MIGRATION = pathlib.Path(__file__).parents[1] / "db" / "migrations" / "001_core.sql"


@pytest.fixture(scope="module")
def dsn():
    name = f"tymm_ci_{uuid.uuid4().hex[:8]}"
    admin = psycopg2.connect(ADMIN)
    admin.autocommit = True
    admin.cursor().execute(f"CREATE DATABASE {name}")
    base = ADMIN.replace("dbname=postgres", f"dbname={name}")
    conn = psycopg2.connect(base)
    conn.autocommit = True
    conn.cursor().execute(MIGRATION.read_text())
    cur = conn.cursor()
    cur.execute("DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='tymm_app') THEN "
                "CREATE ROLE tymm_app LOGIN NOSUPERUSER; END IF; END $$")
    cur.execute("GRANT ALL ON ALL TABLES IN SCHEMA public TO tymm_app")
    conn.close()
    yield base
    admin.cursor().execute(f"DROP DATABASE {name} WITH (FORCE)")
    admin.close()


def q(dsn, sql, args=None, *, role=None, tenant=None, fetch=False):
    conn = psycopg2.connect(dsn)
    try:
        cur = conn.cursor()
        if role:
            cur.execute(f"SET ROLE {role}")
        if tenant:
            cur.execute("SELECT set_config('app.tenant_id', %s, false)", (tenant,))
        cur.execute(sql, args)
        rows = cur.fetchall() if fetch else None
        conn.commit()
        return rows
    finally:
        conn.close()


def mk_tenant(dsn):
    return q(dsn, "INSERT INTO tenant(name) VALUES ('t') RETURNING id", fetch=True)[0][0]


def mk_version(dsn):
    return q(dsn, "INSERT INTO curriculum_version(source_document,effective_date,content_hash) "
                  "VALUES ('d','2026-01-01',%s) RETURNING id", (uuid.uuid4().hex,), fetch=True)[0][0]


def mk_node(dsn, ver, code, ref="s. 1"):
    return q(dsn, "INSERT INTO curriculum_node(version_id,code,kind,name,grade,source_ref) "
                  "VALUES (%s,%s,'kavram',%s,6,%s) RETURNING id", (ver, code, code, ref), fetch=True)[0][0]


def test_all_tables_have_rls_where_tenant_scoped(dsn):
    rows = q(dsn, "SELECT c.relname, c.relrowsecurity, c.relforcerowsecurity FROM pg_class c "
                  "JOIN pg_attribute a ON a.attrelid=c.oid AND a.attname='tenant_id' "
                  "WHERE c.relkind='r' AND c.relnamespace='public'::regnamespace", fetch=True)
    exempt = {"tenant", "context_item"}   # context_item.tenant_id boş (küresel) olabilir
    missing = [r[0] for r in rows if r[0] not in exempt and not (r[1] and r[2])]
    assert missing == [] and len(rows) >= 14


def test_source_ref_required_and_prereq_cycle_blocked(dsn):
    ver = mk_version(dsn)
    with pytest.raises(psycopg2.errors.CheckViolation):
        mk_node(dsn, ver, "bos", ref="   ")
    a, b, c = (mk_node(dsn, ver, k) for k in "abc")
    q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'onkosul',1)", (a, b))
    q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'onkosul',1)", (b, c))
    with pytest.raises(psycopg2.Error, match="önkoşul döngüsü"):
        q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'onkosul',1)", (c, a))
    q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'iliskili',1)", (c, a))   # onkosul olmayan serbest
    with pytest.raises(psycopg2.Error):   # kendine kenar (tetikleyici veya CHECK engeller)
        q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'onkosul',1)", (a, a))
    with pytest.raises(psycopg2.errors.CheckViolation):   # önkoşul olmayan kendine kenar CHECK'e takılır
        q(dsn, "INSERT INTO curriculum_edge VALUES (%s,%s,'iliskili',1)", (a, a))


def _item(dsn, tenant, node):
    iid = q(dsn, "INSERT INTO item(tenant_id,node_id) VALUES (%s,%s) RETURNING id", (tenant, node), fetch=True)[0][0]
    vid = q(dsn, "INSERT INTO item_version(tenant_id,item_id,version_no,stem,answer_key,cognitive_level,generator,payload,content_hash)"
                 " VALUES (%s,%s,1,'s',0,'uygulama','model:v1','{}','h') RETURNING id", (tenant, iid), fetch=True)[0][0]
    return iid, vid


def test_publish_requires_domain_expert_signature(dsn):
    t, ver = mk_tenant(dsn), mk_version(dsn)
    node = mk_node(dsn, ver, "n1")
    iid, vid = _item(dsn, t, node)
    with pytest.raises(psycopg2.Error, match="imzası olmadan"):
        q(dsn, "UPDATE item SET status='yayinda' WHERE id=%s", (iid,))
    acc = q(dsn, "INSERT INTO account(tenant_id,display_name,role) VALUES (%s,'uzman','uzman') RETURNING id", (t,), fetch=True)[0][0]
    q(dsn, "INSERT INTO human_decision(tenant_id,item_version_id,reviewer_id,stage,decision) VALUES (%s,%s,%s,'editor','onay')", (t, vid, acc))
    with pytest.raises(psycopg2.Error, match="imzası olmadan"):      # editör onayı yetmez
        q(dsn, "UPDATE item SET status='yayinda' WHERE id=%s", (iid,))
    q(dsn, "INSERT INTO human_decision(tenant_id,item_version_id,reviewer_id,stage,decision) VALUES (%s,%s,%s,'alan_uzmani','onay')", (t, vid, acc))
    q(dsn, "UPDATE item SET status='yayinda' WHERE id=%s", (iid,))
    # yeni sürüm gelince eski imza geçerli sayılmaz
    q(dsn, "INSERT INTO item_version(tenant_id,item_id,version_no,stem,answer_key,cognitive_level,generator,payload,content_hash)"
           " VALUES (%s,%s,2,'s2',0,'uygulama','insan','{}','h2')", (t, iid))
    q(dsn, "UPDATE item SET status='gozden_gecirme' WHERE id=%s", (iid,))
    with pytest.raises(psycopg2.Error, match="imzası olmadan"):
        q(dsn, "UPDATE item SET status='yayinda' WHERE id=%s", (iid,))


def test_exactly_one_correct_option_and_correct_has_no_misconception(dsn):
    t, ver = mk_tenant(dsn), mk_version(dsn)
    node = mk_node(dsn, ver, "n2")
    _, vid = _item(dsn, t, node)
    q(dsn, "INSERT INTO item_option(tenant_id,item_version_id,position,text,is_correct) VALUES (%s,%s,0,'a',true)", (t, vid))
    with pytest.raises(psycopg2.errors.UniqueViolation):
        q(dsn, "INSERT INTO item_option(tenant_id,item_version_id,position,text,is_correct) VALUES (%s,%s,1,'b',true)", (t, vid))
    mid = q(dsn, "INSERT INTO misconception(code,concept_node_id,description,rule_name) VALUES (%s,%s,'d','r') RETURNING id",
            (uuid.uuid4().hex, node), fetch=True)[0][0]
    with pytest.raises(psycopg2.errors.CheckViolation):
        q(dsn, "INSERT INTO item_option(tenant_id,item_version_id,position,text,is_correct,misconception_id) VALUES (%s,%s,2,'c',true,%s)", (t, vid, mid))


def test_minor_needs_approved_guardian_for_attempts(dsn):
    t, ver = mk_tenant(dsn), mk_version(dsn)
    node = mk_node(dsn, ver, "n3")
    _, vid = _item(dsn, t, node)
    year = q(dsn, "SELECT extract(year FROM now())::int", fetch=True)[0][0]
    kid = q(dsn, "INSERT INTO account(tenant_id,display_name,role,birth_year) VALUES (%s,'k','ogrenci',%s) RETURNING id", (t, year - 12), fetch=True)[0][0]
    par = q(dsn, "INSERT INTO account(tenant_id,display_name,role,birth_year) VALUES (%s,'v','veli',%s) RETURNING id", (t, year - 40), fetch=True)[0][0]
    ins = "INSERT INTO attempt(tenant_id,learner_id,item_version_id,context,correct,duration_ms) VALUES (%s,%s,%s,'tani',true,1000)"
    with pytest.raises(psycopg2.Error, match="veli onayı yok"):
        q(dsn, ins, (t, kid, vid))
    gl = q(dsn, "INSERT INTO guardian_link(tenant_id,student_id,guardian_id,policy_version) VALUES (%s,%s,%s,'v1') RETURNING id", (t, kid, par), fetch=True)[0][0]
    with pytest.raises(psycopg2.Error, match="veli onayı yok"):      # bekleyen onay yetmez
        q(dsn, ins, (t, kid, vid))
    with pytest.raises(psycopg2.errors.CheckViolation):              # onay zamanı olmadan 'onayli' olamaz
        q(dsn, "UPDATE guardian_link SET approval_status='onayli' WHERE id=%s", (gl,))
    q(dsn, "UPDATE guardian_link SET approval_status='onayli', approved_at=now() WHERE id=%s", (gl,))
    q(dsn, ins, (t, kid, vid))
    q(dsn, "UPDATE guardian_link SET approval_status='geri_cekildi' WHERE id=%s", (gl,))
    with pytest.raises(psycopg2.Error, match="veli onayı yok"):      # geri çekilince tekrar engel
        q(dsn, ins, (t, kid, vid))
    adult = q(dsn, "INSERT INTO account(tenant_id,display_name,role,birth_year) VALUES (%s,'y','ogrenci',%s) RETURNING id", (t, year - 25), fetch=True)[0][0]
    q(dsn, ins, (t, adult, vid))


def test_audit_log_tenant_isolated(dsn):
    t1, t2 = mk_tenant(dsn), mk_tenant(dsn)
    q(dsn, "INSERT INTO audit_log(tenant_id,action,object_type,object_id) VALUES (%s,'a','x','1')", (t1,))
    q(dsn, "INSERT INTO audit_log(tenant_id,action,object_type,object_id) VALUES (%s,'b','x','2')", (t2,))
    rows = q(dsn, "SELECT tenant_id FROM audit_log", role="tymm_app", tenant=str(t1), fetch=True)
    assert {r[0] for r in rows} == {t1}


def test_audit_log_is_append_only(dsn):
    q(dsn, "INSERT INTO audit_log(action,object_type,object_id) VALUES ('x','item','1')")
    for sql in ("UPDATE audit_log SET action='y'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
        with pytest.raises(psycopg2.Error, match="salt eklemelidir"):
            q(dsn, sql)


def test_tenant_isolation_with_rls(dsn):
    t1, t2 = mk_tenant(dsn), mk_tenant(dsn)
    for t in (t1, t2):
        q(dsn, "INSERT INTO account(tenant_id,display_name,role) VALUES (%s,%s,'ogrenci')", (t, f"u-{t}"))
    rows = q(dsn, "SELECT tenant_id FROM account", role="tymm_app", tenant=str(t1), fetch=True)
    assert rows and {r[0] for r in rows} == {t1}
    assert q(dsn, "SELECT count(*) FROM account", role="tymm_app", fetch=True)[0][0] == 0   # tenant yoksa hiçbir satır yok
    with pytest.raises(psycopg2.Error):                                                     # başka kiracı adına yazma
        q(dsn, "INSERT INTO account(tenant_id,display_name,role) VALUES (%s,'x','ogrenci')", (t2,), role="tymm_app", tenant=str(t1))
    n = q(dsn, "UPDATE account SET display_name='hack' WHERE tenant_id=%s", (t2,), role="tymm_app", tenant=str(t1))
    assert q(dsn, "SELECT count(*) FROM account WHERE display_name='hack'", fetch=True)[0][0] == 0
    assert n is None
