"""Katalog üretimi: python -m tymm.content build  → data/katalog.json (deterministik)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..pipeline import generate
from ..seed import seed_rules
from ..store.serde import item_to_json, report_to_json
from .catalog import CONCEPTS
from .engine import build_items, review_all
from .lessons import lesson_for
from .program import program_graph

DATA = Path(__file__).parent / "data" / "katalog.json"
PER_CONCEPT = 18                       # 12 yalın (temel/orta) + 6 yeni nesil (ileri)
PER_TEMPLATE = 8
TEMPLATE_NODES = ("frac_add_diff", "eq_two_step")
TEMPLATE_LESSONS = {
    "frac_add_diff": ("Paydaları farklı kesirleri toplama",
                      "Paydaları farklı kesirleri toplamak için önce paydalar eşitlenir, sonra paylar toplanır.",
                      "Payları ve paydaları ayrı ayrı toplama; önce paydaları eşitle."),
    "eq_two_step": ("İki adımlı denklem",
                    "İki adımlı denklemde önce sabit terim iki taraftan çıkarılır, sonra katsayıya bölünür.",
                    "Önce toplama/çıkarmayı, sonra çarpma/bölmeyi ters işlemle geri al."),
}


def build_catalog() -> dict[str, Any]:
    g = program_graph()
    entries: list[dict[str, Any]] = []
    lessons: list[dict[str, Any]] = []
    for c in CONCEPTS:
        items = build_items(c, 12, 6)
        if len(items) < PER_CONCEPT:
            raise RuntimeError(f"{c.node}: yalnız {len(items)} soru üretilebildi")
        for it, rep in review_all(c, items, g):
            entries.append({"item": item_to_json(it), "report": report_to_json(rep)})
        lessons.append(lesson_for(c.node, c.name, c.intro, c.tip, items, g))
    rules = seed_rules()
    for node in TEMPLATE_NODES:
        seen: set[str] = set()
        made = []
        seed = 0
        while len(seen) < PER_TEMPLATE and seed < 200:
            seed += 1
            rec = generate(node, g, rules.get(node), seed=seed)
            if rec.item.id in seen:
                continue
            seen.add(rec.item.id)
            made.append(rec.item)
            entries.append({"item": item_to_json(rec.item), "report": report_to_json(rec.report)})
        name, intro, tip = TEMPLATE_LESSONS[node]
        lessons.append(lesson_for(node, name, intro, tip, made, g))
    return {"surum": 2, "uyari": "TASLAK içerik: resmî TYMM metniyle ve alan uzmanıyla doğrulanmadı",
            "sorular": entries, "dersler": lessons}


def write(path: Path = DATA) -> int:
    doc = build_catalog()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
    return len(doc["sorular"])
