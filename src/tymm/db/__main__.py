"""Kullanım:
  python -m tymm.db migrate  --dsn ADMIN_DSN [--app-role tymm_app]
  python -m tymm.db seed     --dsn ADMIN_DSN [--tenant-name ad]   # kiracı kimliğini yazdırır
  python -m tymm.db import-curriculum DOSYA.json [--dsn ADMIN_DSN] [--dry-run]   # resmî program grafı
"""
from __future__ import annotations

import argparse
import os
from datetime import date

from .. import curriculum_io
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
    ic = sub.add_parser("import-curriculum")
    ic.add_argument("file")
    ic.add_argument("--dsn", default=os.environ.get("TYMM_PG_ADMIN_DSN"))
    ic.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    if a.cmd == "import-curriculum":
        try:
            doc = curriculum_io.load(a.file)
        except curriculum_io.CurriculumFormatError as e:
            for line in e.errors:
                print("HATA:", line)
            return 1
        print(f"geçerli: {len(doc.graph.nodes)} düğüm, {len(doc.graph.edges)} kenar ({doc.source_document})")
        if a.dry_run:
            return 0
        if not a.dsn:
            p.error("--dsn veya TYMM_PG_ADMIN_DSN gerekli")
        print("program sürümü:", load_curriculum(a.dsn, doc.graph, source_document=doc.source_document,
                                                  effective_date=doc.effective_date))
        return 0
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
