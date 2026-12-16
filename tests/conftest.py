import os
import uuid
from datetime import date

import pytest

from tymm.seed import seed_graph, seed_rules
from tymm.store import InMemoryStore

ADMIN = os.environ.get("TYMM_PG_ADMIN_DSN")
APP_ROLE, APP_PASSWORD = "tymm_app", "tymm_app_test"


@pytest.fixture()
def graph():
    return seed_graph()


@pytest.fixture()
def rules():
    return seed_rules()


def _with_db(dsn: str, name: str, **over: str) -> str:
    from psycopg.conninfo import conninfo_to_dict, make_conninfo

    d = conninfo_to_dict(dsn)
    d.update(dbname=name, **over)
    return make_conninfo(**d)


@pytest.fixture(scope="module")
def pg_db():
    # modül başına ayrı veritabanı: şema testleri kendi program sürümlerini ekler, API testlerini etkilemez
    """Göçleri uygulanmış, program grafı yüklenmiş geçici veritabanı. (admin_dsn, app_dsn) döndürür."""
    if not ADMIN:
        pytest.skip("TYMM_PG_ADMIN_DSN yok")
    psycopg = pytest.importorskip("psycopg")
    from tymm.db.bootstrap import load_curriculum
    from tymm.db.migrate import grant_app_role, migrate

    name = f"tymm_ci_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        admin.execute(f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname='{APP_ROLE}') THEN "
                      f"CREATE ROLE {APP_ROLE} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{APP_PASSWORD}'; END IF; END $$")
    dsn = _with_db(ADMIN, name)
    migrate(dsn)
    grant_app_role(dsn, APP_ROLE)
    load_curriculum(dsn, seed_graph(), source_document="ÖRNEK-SEED", effective_date=date(2026, 1, 1))
    yield dsn, _with_db(ADMIN, name, user=APP_ROLE, password=APP_PASSWORD)
    with psycopg.connect(ADMIN, autocommit=True) as admin:
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


@pytest.fixture(params=["memory", pytest.param("pg", marks=pytest.mark.pg)])
def store(request):
    if request.param == "memory":
        yield InMemoryStore(seed_graph())
        return
    admin_dsn, app_dsn = request.getfixturevalue("pg_db")
    from tymm.db.bootstrap import create_tenant
    from tymm.store.postgres import PostgresStore

    s = PostgresStore(app_dsn, create_tenant(admin_dsn, f"t-{uuid.uuid4().hex[:6]}"), max_size=4)
    yield s
    s.close()
