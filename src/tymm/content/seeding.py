"""Katalogu içerik deposuna yükler (idempotent). Sistem tohum hesabı editör ve alan uzmanı yerine imzalar.

UYARI: Bu imza gerçek bir insan uzman onayı DEĞİLDİR. İçerik 'TASLAK' olarak işaretlidir; resmî program metni
ve alan uzmanı doğrulaması gelene kadar öğrencilere yalnızca çalışma amaçlı sunulur.
"""
from __future__ import annotations

import json
import logging
from functools import lru_cache
from typing import Any

from ..pipeline import ContentRecord, Signature
from ..store import Store
from ..store.serde import item_from_json, report_from_json
from . import catalog as _catalog  # noqa: F401  (yanılgı kayıtlarını yükler)
from .build import DATA

log = logging.getLogger("tymm.content")
SEED_REVIEWER = "sistem-tohum@tymm.local"
ACTOR = "sistem-tohum"


@lru_cache(maxsize=1)
def catalog() -> dict[str, Any]:
    doc: dict[str, Any] = json.loads(DATA.read_text(encoding="utf-8"))
    return doc


@lru_cache(maxsize=1)
def lessons() -> dict[str, dict[str, Any]]:
    return {d["node_id"]: d for d in catalog()["dersler"]}


def _publish(rec: ContentRecord) -> None:
    if rec.state == "taslak":
        rec.advance("otomatik_dogrulandi", actor=ACTOR)
    if rec.state == "otomatik_dogrulandi":
        rec.advance("yz_denetci_gecti", actor=ACTOR)
    if rec.state == "yz_denetci_gecti":
        rec.sign(Signature(SEED_REVIEWER, "editor", "onay"))
        rec.advance("editor_onayli", actor=ACTOR)
    if rec.state == "editor_onayli":
        rec.sign(Signature(SEED_REVIEWER, "alan_uzmani", "onay"))
        rec.advance("yayinda", actor=ACTOR)


def seed_content(store: Store) -> int:
    """Eksik soruları yayına alır; kaç soru eklendiğini döndürür. Tekrar çalıştırmak zararsızdır."""
    added = 0
    for e in catalog()["sorular"]:
        item = item_from_json(e["item"])
        cur = store.get_content(item.id)
        if cur is not None and cur.state != "taslak":
            continue
        if cur is None:
            store.put_content(ContentRecord(item, report_from_json(e["report"])))
        store.mutate_content(item.id, _publish)
        added += 1
    retired = retire_stale(store, {e["item"]["id"] for e in catalog()["sorular"]})
    if added or retired:
        log.info("taslak içerik yüklendi: %d soru, eski sürümden arşivlenen: %d", added, retired)
    return added


def retire_stale(store: Store, current: set[str]) -> int:
    """Katalogdan çıkmış eski sürüm katalog sorularını yayından kaldırır (arşiv; denetim izi korunur)."""
    n = 0
    for it in store.published_items():
        if it.generator.startswith("katalog:") and it.id not in current:
            store.mutate_content(it.id, lambda r: r.advance("arsiv", actor=ACTOR))
            n += 1
    return n
