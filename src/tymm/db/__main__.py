"""Kullanım:
  python -m tymm.db migrate  --dsn ADMIN_DSN [--app-role tymm_app]
  python -m tymm.db seed     --dsn ADMIN_DSN [--tenant-name ad]   # kiracı kimliğini yazdırır
"""
from __future__ import annotations

import argparse
import os
from datetime import date

from ..seed import seed_graph
from .bootstrap import create_tenant, load_curriculum
from .migrate import grant_app_role, migrate


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="python -m tymm.db")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("migrate", "seed"):
        s = sub.add_parser(name)
        s.add_argument("--dsn", default=os.environ.get("TYMM_PG_ADMIN_DSN"))
    sub.choices["migrate"].add_argument("--app-role")
    sub.choices["seed"].add_argument("--tenant-name")
    a = p.parse_args(argv)
    if not a.dsn:
        p.error("--dsn veya TYMM_PG_ADMIN_DSN gerekli")
    if a.cmd == "migrate":
        done = migrate(a.dsn)
        print("uygulandı:", ", ".join(done) or "yok (güncel)")
        if a.app_role:
            grant_app_role(a.dsn, a.app_role)
            print("yetkiler verildi:", a.app_role)
    else:
        vid = load_curriculum(a.dsn, seed_graph(), source_document="ÖRNEK-SEED", effective_date=date(2026, 1, 1))
        print("program sürümü:", vid)
        if a.tenant_name:
            print("kiracı:", create_tenant(a.dsn, a.tenant_name))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
