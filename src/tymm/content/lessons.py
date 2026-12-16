"""Her kavram için, doğrulanmış örnek sorudan türetilen adım adım ders senaryosu.

Senaryodaki her denklem adımı `video.script.parse_script` ile (SymPy) denklik denetiminden geçer.
Aynı JSON, `python -m tymm.video build` ile mp4'e de dönüştürülebilir.
"""
from __future__ import annotations

from typing import Any

from ..graph import CurriculumGraph
from ..misconception import REGISTRY
from ..model import Item
from ..video.script import parse_script
from .engine import fmt
from .feedback import STRATEGY_TR


def lesson_for(node: str, name: str, intro: str, tip: str, items: list[Item], graph: CurriculumGraph) -> dict[str, Any]:
    ex = items[0]
    main = ex.solutions[0]
    beats: list[dict[str, Any]] = [
        {"narration": f"{name}. {intro}"},
        {"narration": f"Birlikte bir örnek çözelim: {ex.stem}", "equation": main.steps[0].before},
    ]
    for st in main.steps:
        beats.append({"narration": st.text + ".", "equation": st.after})
    beats.append({"narration": f"Doğru cevap {ex.correct.text}."})
    wrong = next((o for o in items[1].options if o.misconception), None)
    ex2 = items[1]
    if wrong is not None:
        mis = REGISTRY[wrong.misconception or ""]
        beats.append({"narration": f"Dikkat! Sık yapılan bir hata: {mis.description}. "
                                   f"Örneğin şu soruda: {ex2.stem} Bu yanılgı {wrong.text} sonucunu verir; "
                                   f"doğrusu {ex2.correct.text}."})
    beats.append({"narration": tip})
    data: dict[str, Any] = {"node_id": node, "title": f"{name}: adım adım", "beats": beats}
    parse_script(data, graph)            # matematik kapısı: geçersizse üretim durur
    data["ozet"] = summary(intro, tip, items)
    data["kontrol"] = check_items(items)
    return data


def summary(intro: str, tip: str, items: list[Item]) -> dict[str, Any]:
    """Konu özeti kartı: kural, örnek çözüm adımları, en sık 3 yanılgı, ipucu, kullanılan stratejiler."""
    ex = items[0]
    seen: dict[str, str] = {}
    for it in items:
        for o in it.options:
            if o.misconception and o.misconception not in seen and o.misconception in REGISTRY:
                seen[o.misconception] = REGISTRY[o.misconception].description
    counts = {c: sum(1 for it in items for o in it.options if o.misconception == c) for c in seen}
    top = sorted(seen, key=lambda c: (-counts[c], c))[:3]
    strategies = list(dict.fromkeys(s.strategy for it in items for s in it.solutions))
    return {"kural": intro, "ornek": ex.stem, "adimlar": [st.text for st in ex.solutions[0].steps],
            "cevap": ex.correct.text, "sik_hatalar": [seen[c] for c in top], "ipucu": tip,
            "stratejiler": [STRATEGY_TR.get(s, s) for s in strategies]}


def check_items(items: list[Item]) -> list[str]:
    """Video ardı kontrol soruları: her zorluk düzeyinden bir soru (örnekte kullanılanlar hariç)."""
    out: list[str] = []
    for level in ("temel", "orta", "ileri"):
        it = next((i for i in items[2:] if i.difficulty == level), None)
        if it is not None:
            out.append(it.id)
    return out


__all__ = ["fmt", "lesson_for"]
