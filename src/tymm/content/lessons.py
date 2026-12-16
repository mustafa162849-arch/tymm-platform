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
    data = {"node_id": node, "title": f"{name}: adım adım", "beats": beats}
    parse_script(data, graph)            # matematik kapısı: geçersizse üretim durur
    return data


__all__ = ["fmt", "lesson_for"]
