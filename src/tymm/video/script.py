"""Ders senaryosu: anlatım metni + (varsa) ekranda gösterilen denklem adımları."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..graph import CurriculumGraph
from ..verify import UnsafeExpression, safe_parse, steps_equivalent

MAX_BEATS = 40
MAX_NARRATION = 400


class ScriptError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


@dataclass(frozen=True)
class Beat:
    narration: str
    equation: str | None = None     # ekranda gösterilen denklem ("2x + 3 = 11") veya ifade


@dataclass(frozen=True)
class LessonScript:
    node_id: str
    title: str
    beats: tuple[Beat, ...]


def _is_equation(s: str) -> bool:
    return s.count("=") == 1


def parse_script(data: Mapping[str, Any], graph: CurriculumGraph | None = None) -> LessonScript:
    errs: list[str] = []
    node = str(data.get("node_id", "")).strip()
    title = str(data.get("title", "")).strip()
    if not node:
        errs.append("node_id zorunlu")
    elif graph is not None and node not in graph.nodes:
        errs.append(f"node_id programda yok: {node}")
    if not title or len(title) > 120:
        errs.append("title 1-120 karakter olmalı")
    raw = data.get("beats")
    if not isinstance(raw, list) or not raw:
        raise ScriptError([*errs, "beats boş olamaz"])
    if len(raw) > MAX_BEATS:
        errs.append(f"en fazla {MAX_BEATS} sahne")
    beats: list[Beat] = []
    for i, b in enumerate(raw[:MAX_BEATS]):
        where = f"beats[{i}]"
        if not isinstance(b, dict):
            errs.append(f"{where}: nesne olmalı")
            continue
        nar = str(b.get("narration", "")).strip()
        eq = b.get("equation")
        eq = str(eq).strip() if eq not in (None, "") else None
        if not nar or len(nar) > MAX_NARRATION:
            errs.append(f"{where}: narration 1-{MAX_NARRATION} karakter olmalı")
            continue
        if eq is not None:
            try:
                for side in eq.split("="):
                    safe_parse(side)
                if eq.count("=") > 1:
                    raise UnsafeExpression("birden fazla =")
            except Exception as e:  # noqa: BLE001 - ayrıştırıcı çeşitli hata türleri atar
                errs.append(f"{where}: denklem geçersiz ({eq!r}): {e}")
                continue
        beats.append(Beat(nar, eq))
    # Matematik kapısı: ardışık denklemler aynı çözüm kümesine sahip olmalı.
    prev: tuple[int, str] | None = None
    for i, b in enumerate(beats):
        if b.equation is None or not _is_equation(b.equation):
            continue
        if prev is not None:
            try:
                ok = steps_equivalent(prev[1], b.equation)
            except Exception as e:  # noqa: BLE001
                errs.append(f"beats[{i}]: denklik denetlenemedi: {e}")
                ok = True
            if not ok:
                errs.append(f"beats[{i}]: '{prev[1]}' ile '{b.equation}' denk değil (matematik hatası)")
        prev = (i, b.equation)
    if errs:
        raise ScriptError(errs)
    return LessonScript(node, title, tuple(beats))
