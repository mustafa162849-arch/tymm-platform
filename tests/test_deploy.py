import json
import os
import stat
import uuid

import pytest

ADMIN = os.environ.get("TYMM_PG_ADMIN_DSN")
pytestmark = pytest.mark.skipif(not ADMIN, reason="TYMM_PG_ADMIN_DSN yok")


@pytest.fixture()
def admin_db():
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    name = f"tymm_dep_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(f"CREATE DATABASE {name}")
    d = {k: v for k, v in conninfo_to_dict(ADMIN).items() if v is not None}
    d["dbname"] = name
    yield make_conninfo(**d)
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        c.execute(f"DROP ROLE IF EXISTS {name}_app")


def _env(dsn: str) -> dict[str, str]:
    """Her test kendi rolünü kullanır: ortak tymm_app parolasını (diğer testlerin kullandığı) bozmaz."""
    from psycopg.conninfo import conninfo_to_dict

    return {"TYMM_APP_ROLE": f"{conninfo_to_dict(dsn)['dbname']}_app"}


def test_bootstrap_generates_secrets_once_and_is_idempotent(admin_db, tmp_path, capsys):
    from tymm.deploy import bootstrap
    from tymm.store.postgres import PostgresStore

    first = bootstrap(admin_db, tmp_path, env=_env(admin_db))
    assert "İLK KURULUM" in capsys.readouterr().out
    assert all(first[k] for k in ("TYMM_AUTH_SECRET", "TYMM_TEACHER_INVITE", "TYMM_EDITOR_KEY", "TYMM_TENANT_ID"))
    assert len(first["TYMM_AUTH_SECRET"]) >= 16
    state = tmp_path / "state.json"
    assert stat.S_IMODE(state.stat().st_mode) == 0o600
    assert json.loads(state.read_text())["tenant_id"] == first["TYMM_TENANT_ID"]

    again = bootstrap(admin_db, tmp_path, env=_env(admin_db))                 # yeniden başlatma: aynı değerler, ikinci kiracı yok
    assert "İLK KURULUM" not in capsys.readouterr().out
    assert again == first

    s = PostgresStore(first["TYMM_DATABASE_URL"], first["TYMM_TENANT_ID"], max_size=2)   # RLS'li uygulama rolüyle açılır
    s.ping()
    s.close()


def test_bootstrap_env_overrides_and_state_loss_recovers(admin_db, tmp_path):
    from tymm.deploy import bootstrap

    out = bootstrap(admin_db, tmp_path, env={**_env(admin_db), "TYMM_TEACHER_INVITE": "benim-kodum", "TYMM_AUTH_SECRET": "x" * 32})
    assert out["TYMM_TEACHER_INVITE"] == "benim-kodum" and out["TYMM_AUTH_SECRET"] == "x" * 32
    (tmp_path / "state.json").write_text("{bozuk")
    with pytest.raises(ValueError):                                  # bozuk durum dosyası sessizce yok sayılmaz
        bootstrap(admin_db, tmp_path, env=_env(admin_db))


def test_bootstrap_reuses_tenant_when_state_is_lost(admin_db, tmp_path):
    from tymm.deploy import bootstrap

    a = bootstrap(admin_db, tmp_path / "a", env=_env(admin_db))
    b = bootstrap(admin_db, tmp_path / "b", env=_env(admin_db))  # kalıcı disk yok: state.json sıfırlandı
    assert a["TYMM_TENANT_ID"] == b["TYMM_TENANT_ID"]


def test_bootstrap_loads_official_curriculum_file(admin_db, tmp_path):
    from tymm.deploy import bootstrap
    from tymm.store.postgres import PostgresStore

    doc = {"source_document": "TEST-RESMI", "effective_date": "2026-09-01",
           "nodes": [{"id": "x1", "kind": "kavram", "name": "X", "grade": 6, "source_ref": "M.6.1"}], "edges": []}
    f = tmp_path / "p.json"
    f.write_text(json.dumps(doc), encoding="utf-8")
    out = bootstrap(admin_db, tmp_path / "st", env={**_env(admin_db), "TYMM_CURRICULUM_FILE": str(f)})
    s = PostgresStore(out["TYMM_DATABASE_URL"], out["TYMM_TENANT_ID"], max_size=2)
    try:
        assert set(s.graph.nodes) == {"x1"}     # yürürlük tarihi daha yeni olan sürüm geçerli
    finally:
        s.close()


def test_bootstrap_loads_draft_program_and_seeds_published_content(admin_db, tmp_path):
    """Boş veritabanından kurulum: taslak program grafı yüklenir, katalog yayına alınır, ikinci çalıştırma eklemez."""
    from tymm.content.seeding import catalog, seed_content
    from tymm.deploy import bootstrap
    from tymm.store.postgres import PostgresStore

    out = bootstrap(admin_db, tmp_path / "st", env=_env(admin_db))
    s = PostgresStore(out["TYMM_DATABASE_URL"], out["TYMM_TENANT_ID"], max_size=2)
    try:
        assert len(s.graph.nodes) >= 40 and all(n.source_ref.startswith("TASLAK") for n in s.graph.nodes.values())
        assert seed_content(s) == len(catalog()["sorular"])
        assert len(s.published_items()) == len(catalog()["sorular"])
        assert seed_content(s) == 0
    finally:
        s.close()


def test_bootstrap_works_with_restricted_admin_and_state_loss(admin_db, tmp_path):
    """Yönetilen veritabanı (Render): yönetici süper kullanıcı değil. Disk kaybında yeniden başlatma parolayı yenileyebilmeli."""
    import psycopg
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    from tymm.deploy import bootstrap

    d = {k: v for k, v in conninfo_to_dict(admin_db).items() if v is not None}
    dbname = d["dbname"]
    adm = f"{dbname}_adm"
    with psycopg.connect(ADMIN, autocommit=True) as c:
        c.execute(f"CREATE ROLE {adm} LOGIN CREATEROLE PASSWORD 'adm-pass-1'")
        c.execute(f"ALTER DATABASE {dbname} OWNER TO {adm}")
    try:
        restricted = make_conninfo(**{**d, "user": adm, "password": "adm-pass-1"})
        env = _env(admin_db)
        a = bootstrap(restricted, tmp_path / "a", env=env)
        b = bootstrap(restricted, tmp_path / "b", env=env)       # state.json yok: yeni parola, ALTER ROLE çalışmalı
        assert a["TYMM_TENANT_ID"] == b["TYMM_TENANT_ID"] and a["TYMM_DATABASE_URL"] != b["TYMM_DATABASE_URL"]
        with psycopg.connect(b["TYMM_DATABASE_URL"]) as c:       # yeni parola gerçekten geçerli
            assert c.execute("SELECT 1").fetchone() == (1,)
    finally:
        with psycopg.connect(ADMIN, autocommit=True) as c:
            c.execute(f"DROP DATABASE {dbname} WITH (FORCE)")           # içindeki nesneler yöneticiye ait: önce veritabanı
            c.execute(f"DROP ROLE {adm}")
