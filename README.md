# TYMM platform: Faz 1 dilimi

Çalışan çekirdek: program grafı, matematik doğrulama kapısı, yanılgı tabanlı soru üretimi, inceleme motoru,
insan imzalı yayın durum makinesi, öğrenci döngüsü (BKT, aralıklı tekrar, günlük plan, bildirim) ve
PostgreSQL şeması (RLS, 18 yaş altı veli onayı, imzasız yayın engeli).

## Çalıştırma
```bash
python3 -m venv .venv && .venv/bin/pip install -e '.[dev]' uvicorn
.venv/bin/ruff check . && .venv/bin/mypy src && .venv/bin/pytest -q
# PostgreSQL testleri için:
TYMM_PG_ADMIN_DSN="host=/tmp port=5433 user=postgres dbname=postgres" .venv/bin/pytest -q tests/test_pg.py
# API:
TYMM_EDITOR_KEY=<gizli> .venv/bin/python -c "import uvicorn; from tymm.api import create_app; uvicorn.run(create_app())"
```

## Bu dilimde OLMAYANLAR (yanıltmamak için)
- Soru yazan LLM ajanı yok: üretim deterministik şablonlardır (`items.py`). Ajan arayüzü ve bağımsız çözücü
  (`context_test.IndependentSolver`) hazırdır, bağlanmadı.
- Program grafı yalnız ÖRNEK tohumdur (`seed.py`). Resmî TYMM metni ve uzman doğrulaması gerekir.
- API depolaması bellek içidir; `db/migrations/001_core.sql` PostgreSQL'de ayrıca doğrulandı, bağlama Faz 2.
- Öğrenci kimlik doğrulaması yok (yalnız editör anahtarı). Feynman modu, SOS, canlı ders, deneme, ödeme, video
  boru hattı, veli/öğretmen panelleri, ön yüz: sonraki fazlar.
- IRT kalibrasyonu ve program diff motoru yok.
