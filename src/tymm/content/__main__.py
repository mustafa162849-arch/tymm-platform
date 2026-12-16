from __future__ import annotations

import sys

from .build import DATA, write

if __name__ == "__main__":
    if sys.argv[1:] != ["build"]:
        print("kullanım: python -m tymm.content build", file=sys.stderr)
        raise SystemExit(2)
    print(f"{write()} soru ve ders senaryosu yazıldı: {DATA}")
