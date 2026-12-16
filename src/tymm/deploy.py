"""Tek komutla canlıya alma: `python -m tymm.deploy` (Docker girişi).

Yaptıkları (hepsi tekrar çalıştırılabilir):
1. Veritabanını bekler, göçleri uygular, program grafını yükler.
2. `tymm_app` uygulama rolünü (süper kullanıcı/BYPASSRLS değil) oluşturur ve yetkilerini verir.
3. Kiracıyı oluşturur (bir kez).
4. Gizli değerleri (oturum imza anahtarı, öğretmen davet kodu, editör anahtarı, uygulama rolü parolası) ilk
   çalıştırmada rastgele üretir ve STATE_DIR/state.json içine (0600) yazar; sonraki başlatmalarda aynıları kullanır.
   Ortam değişkeni verilmişse o kazanır.
5. Uygulamayı uvicorn ile başlatır.
"""
from __future__ import annotations

import json
import os
import secrets
import sys
import time
from datetime import date
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from . import curriculum_io
from .content.program import EFFECTIVE_DATE, SOURCE_DOCUMENT, program_graph
from .db.bootstrap import create_tenant, load_curriculum
from .db.migrate import grant_app_role, migrate
from .seed import seed_graph

APP_ROLE = "tymm_app"          # TYMM_APP_ROLE ile değiştirilebilir (aynı kümede birden çok kurulum için)


def _state(path: Path) -> dict[str, str]:
    if path.exists():
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return {str(k): str(v) for k, v in data.items()}
    return {}


def _write_state(path: Path, state: dict[str, str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)
    tmp.replace(path)


def wait_for_db(dsn: str, seconds: int = 60) -> None:
    end = time.monotonic() + seconds
    while True:
        try:
            with psycopg.connect(dsn, connect_timeout=3) as conn:
                conn.execute("SELECT 1")
            return
        except psycopg.OperationalError:
            if time.monotonic() > end:
                raise
            time.sleep(1)


def ensure_app_role(admin_dsn: str, password: str, role: str = APP_ROLE) -> None:
    with psycopg.connect(admin_dsn, autocommit=True) as conn:
        exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
        if exists:
            # Yalnız parola: yönetilen veritabanlarında (Render vb.) CREATEROLE'lu ama süper kullanıcı olmayan yönetici
            # NOBYPASSRLS gibi öznitelikleri değiştiremez. Öznitelikler grant_app_role'da doğrulanır (RLS atlayabilen rol reddedilir).
            conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
        else:
            conn.execute(sql.SQL("CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD {}").format(
                sql.Identifier(role), sql.Literal(password)))


def bootstrap(admin_dsn: str, state_dir: Path, env: dict[str, str] | None = None) -> dict[str, str]:
    """Veritabanını hazırlar; uygulamanın ortam değişkenlerini döndürür (gizli değerler ilk seferde üretilir)."""
    src = dict(os.environ if env is None else env)
    role = src.get("TYMM_APP_ROLE", APP_ROLE)
    path = state_dir / "state.json"
    st = _state(path)
    first = not st
    for key, env_name in (("auth_secret", "TYMM_AUTH_SECRET"), ("teacher_invite", "TYMM_TEACHER_INVITE"),
                          ("editor_key", "TYMM_EDITOR_KEY")):
        st.setdefault(key, src.get(env_name) or secrets.token_urlsafe(24))
    st.setdefault("app_password", secrets.token_urlsafe(24))

    wait_for_db(admin_dsn)
    migrate(admin_dsn)
    ensure_app_role(admin_dsn, st["app_password"], role)
    grant_app_role(admin_dsn, role)
    load_curriculum(admin_dsn, seed_graph(), source_document="ÖRNEK-SEED", effective_date=date(2026, 1, 1))
    load_curriculum(admin_dsn, program_graph(), source_document=SOURCE_DOCUMENT, effective_date=EFFECTIVE_DATE)
    cur_file = src.get("TYMM_CURRICULUM_FILE")
    if cur_file:  # resmî program: yürürlük tarihi örnek tohumdan (2026-01-01) sonra olan sürüm kazanır
        doc = curriculum_io.load(cur_file)
        load_curriculum(admin_dsn, doc.graph, source_document=doc.source_document, effective_date=doc.effective_date)
    with psycopg.connect(admin_dsn) as conn:
        known = st.get("tenant_id") and conn.execute("SELECT 1 FROM tenant WHERE id = %s", (st["tenant_id"],)).fetchone()
    if not known:
        # Kalıcı disk yoksa (ör. Render) state.json yeniden oluşur: aynı adlı kiracıyı yeniden kullan, yetim bırakma.
        name = src.get("TYMM_TENANT_NAME", "TYMM")
        with psycopg.connect(admin_dsn) as conn:
            row = conn.execute("SELECT id FROM tenant WHERE name = %s ORDER BY created_at LIMIT 1", (name,)).fetchone()
        st["tenant_id"] = str(row[0]) if row else create_tenant(admin_dsn, name)
    _write_state(path, st)

    d = {k: v for k, v in conninfo_to_dict(admin_dsn).items() if v is not None}
    d.update(user=role, password=st["app_password"])
    out = {
        "TYMM_DATABASE_URL": make_conninfo(**d),  # type: ignore[arg-type]
        "TYMM_TENANT_ID": st["tenant_id"],
        "TYMM_AUTH_SECRET": src.get("TYMM_AUTH_SECRET") or st["auth_secret"],
        "TYMM_TEACHER_INVITE": src.get("TYMM_TEACHER_INVITE") or st["teacher_invite"],
        "TYMM_EDITOR_KEY": src.get("TYMM_EDITOR_KEY") or st["editor_key"],
    }
    if first:
        print(f"[tymm] İLK KURULUM. Öğretmen davet kodu: {out['TYMM_TEACHER_INVITE']}", flush=True)
        print(f"[tymm] Editör anahtarı: {out['TYMM_EDITOR_KEY']} (kayıt: {path})", flush=True)
    return out


def main() -> int:
    admin = os.environ.get("TYMM_PG_ADMIN_DSN")
    if not admin:
        print("TYMM_PG_ADMIN_DSN gerekli", file=sys.stderr)
        return 2
    os.environ.update(bootstrap(admin, Path(os.environ.get("TYMM_STATE_DIR", "/data"))))
    os.environ.setdefault("TYMM_WEB_DIR", "/app/web")
    os.environ.setdefault("TYMM_SEED_CONTENT", "1")      # taslak içerik başlangıçta idempotent yüklenir
    if os.environ.get("RENDER_EXTERNAL_URL"):
        os.environ.setdefault("TYMM_PUBLIC_URL", os.environ["RENDER_EXTERNAL_URL"])
    port = os.environ.get("PORT", "8000")
    os.execvp(sys.executable, [sys.executable, "-m", "uvicorn", "tymm.api:create_app", "--factory", "--host",
                               "0.0.0.0", "--port", port, "--proxy-headers", "--forwarded-allow-ips", "*"])


if __name__ == "__main__":
    raise SystemExit(main())
