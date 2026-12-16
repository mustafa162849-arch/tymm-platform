"""Şema göçleri: sıralı SQL dosyaları, sağlama toplamı ile kayma tespiti, danışma kilidiyle tek uygulayıcı."""
from __future__ import annotations

import hashlib
import pathlib
from dataclasses import dataclass

import psycopg
from psycopg import sql

DEFAULT_DIR = pathlib.Path(__file__).resolve().parents[3] / "db" / "migrations"
_LOCK_KEY = 0x7E11_0001
GLOBAL_TABLES = ("tenant", "curriculum_version", "curriculum_node", "curriculum_edge", "boundary_rule",
                 "misconception", "context_item")


class MigrationError(RuntimeError):
    pass


@dataclass(frozen=True)
class Migration:
    version: str
    path: pathlib.Path

    @property
    def sql(self) -> str:
        return self.path.read_text(encoding="utf-8")

    @property
    def checksum(self) -> str:
        return hashlib.sha256(self.sql.encode()).hexdigest()


def discover(directory: pathlib.Path = DEFAULT_DIR) -> list[Migration]:
    files = sorted(directory.glob("[0-9][0-9][0-9]_*.sql"))
    if not files:
        raise MigrationError(f"göç dosyası yok: {directory}")
    versions = [f.name.split("_", 1)[0] for f in files]
    if len(set(versions)) != len(versions):
        raise MigrationError(f"yinelenen göç numarası: {versions}")
    return [Migration(v, f) for v, f in zip(versions, files, strict=True)]


def migrate(dsn: str, directory: pathlib.Path = DEFAULT_DIR) -> list[str]:
    """Uygulanmamış göçleri sırayla uygular; uygulananların numaralarını döndürür."""
    migrations = discover(directory)
    applied_now: list[str] = []
    with psycopg.connect(dsn, autocommit=True) as conn:
        conn.execute("SELECT pg_advisory_lock(%s)", (_LOCK_KEY,))
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations ("
                         "version text PRIMARY KEY, checksum text NOT NULL, "
                         "applied_at timestamptz NOT NULL DEFAULT now())")
            done = {r[0]: r[1] for r in conn.execute("SELECT version, checksum FROM schema_migrations")}
            for m in migrations:
                if m.version in done:
                    if done[m.version] != m.checksum:
                        raise MigrationError(f"{m.path.name} uygulandıktan sonra değiştirilmiş (sağlama tutmuyor)")
                    continue
                with conn.transaction():
                    conn.execute(m.sql.encode())   # bytes: çok ifadeli dosya basit sorgu olarak gider
                    conn.execute("INSERT INTO schema_migrations(version, checksum) VALUES (%s, %s)",
                                 (m.version, m.checksum))
                applied_now.append(m.version)
        finally:
            conn.execute("SELECT pg_advisory_unlock(%s)", (_LOCK_KEY,))
    return applied_now


def grant_app_role(dsn: str, role: str) -> None:
    """Uygulama rolüne en az yetki: okuma/yazma, silme yok. Rol süper kullanıcı veya BYPASSRLS olamaz."""
    with psycopg.connect(dsn, autocommit=True) as conn:
        row = conn.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        if row is None:
            raise MigrationError(f"rol yok: {role}")
        if row[0] or row[1]:
            raise MigrationError(f"{role} RLS'yi atlayabiliyor; uygulama rolü olamaz")
        r = sql.Identifier(role)
        conn.execute(sql.SQL("GRANT USAGE ON SCHEMA public TO {}").format(r))
        conn.execute(sql.SQL("GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA public TO {}").format(r))
        conn.execute(sql.SQL("REVOKE UPDATE ON audit_log, schema_migrations, mastery_event FROM {}").format(r))
        conn.execute(sql.SQL("REVOKE INSERT ON schema_migrations FROM {}").format(r))
        conn.execute(sql.SQL("GRANT USAGE ON ALL SEQUENCES IN SCHEMA public TO {}").format(r))
        # Küresel tablolar (program grafı, katalog) uygulamadan salt okunur; yükleme yönetici işidir.
        conn.execute(sql.SQL("REVOKE INSERT, UPDATE ON {} FROM {}").format(
            sql.SQL(", ").join(sql.Identifier(t) for t in GLOBAL_TABLES), r))
