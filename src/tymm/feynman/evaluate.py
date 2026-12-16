"""Feynman anlatımını değerlendirme: boşluk tespiti, örnek doğrulama (kesin aritmetik), dört eksenli puan.

Örnekler metinden çıkarılır ve kesirli aritmetikle kontrol edilir. Yanlış örnek, yanılgı kataloğundaki kurallarla
karşılaştırılır: sonuç bir kuralın ürettiği değere eşitse 'yaygın yanılgı' olarak adlandırılır.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Literal, Protocol

from ..misconception import REGISTRY
from .rubric import RUBRICS, Rubric

MAX_CHARS = 4000
WEIGHTS = {"kavram_dogrulugu": 0.4, "ornek_kullanimi": 0.25, "onkosul_baglantisi": 0.15, "sade_dil": 0.2}
PASS_TOTAL, PASS_CONCEPT = 0.75, 0.7
JARGON = ("payda eşitleme algoritması", "rasyonel ifade", "homojen", "katsayı matrisi", "lineer kombinasyon")

GapKind = Literal["eksik", "yanlis", "yanilgi"]
_FRAC = r"(\d{1,4})\s*/\s*(\d{1,4})"
_FRAC_ADD = re.compile(_FRAC + r"\s*\+\s*" + _FRAC + r"\s*=\s*" + _FRAC)
_LIN = re.compile(r"(\d{1,4})\s*x\s*([+-])\s*(\d{1,4})\s*=\s*(-?\d{1,5})")
_SOL = re.compile(r"x\s*=\s*(-?\d{1,5}(?:\s*/\s*\d{1,4})?)")


@dataclass(frozen=True)
class Gap:
    kind: GapKind
    code: str
    detail: str


@dataclass(frozen=True)
class Example:
    text: str
    correct: bool
    misconception: str | None = None


@dataclass
class Assessment:
    node_id: str
    scores: dict[str, float]
    total: float
    passed: bool
    gaps: list[Gap] = field(default_factory=list)
    examples: list[Example] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)


class FeynmanEvaluator(Protocol):
    """Kural tabanlı varsayılan; ileride model tabanlı değerlendirici aynı arayüzü uygular (eval setiyle)."""

    def evaluate(self, node_id: str, explanation: str) -> Assessment: ...


def normalize(text: str) -> str:
    t = text[:MAX_CHARS].replace("İ", "i").replace("I", "ı").lower()
    t = t.replace("−", "-").replace("÷", "/").replace("·", "*")
    return re.sub(r"\s+", " ", t)


def _frac_examples(text: str) -> list[Example]:
    out = []
    for m in _FRAC_ADD.finditer(text):
        a, b, c, d, p, q = (int(g) for g in m.groups())
        if 0 in (b, d, q):
            out.append(Example(m.group(0), False))
            continue
        claimed, truth = Fraction(p, q), Fraction(a, b) + Fraction(c, d)
        if claimed == truth:
            out.append(Example(m.group(0), True))
            continue
        params = {k: Fraction(v) for k, v in zip("abcd", (a, b, c, d), strict=True)}
        mis = next((code for code, rule in REGISTRY.items()
                    if rule.concept_node == "frac_add_diff" and rule.apply(params) == claimed), None)
        out.append(Example(m.group(0), False, mis))
    return out


def _eq_examples(text: str) -> list[Example]:
    out = []
    for m in _LIN.finditer(text):
        a, sign, b, c = int(m.group(1)), m.group(2), int(m.group(3)), int(m.group(4))
        sol = _SOL.search(text, m.end(), m.end() + 200)
        if sol is None or a == 0:
            continue
        try:
            claimed = Fraction(sol.group(1).replace(" ", ""))
        except (ValueError, ZeroDivisionError):
            continue
        bb = b if sign == "+" else -b
        truth = Fraction(c - bb, a)
        shown = f"{m.group(0)} → x = {sol.group(1)}"
        if claimed == truth:
            out.append(Example(shown, True))
            continue
        params = {"a": Fraction(a), "b": Fraction(bb), "c": Fraction(c)}
        mis = next((code for code, rule in REGISTRY.items()
                    if rule.concept_node == "eq_two_step" and rule.apply(params) == claimed), None)
        out.append(Example(shown, False, mis))
    return out


def _plain_language(raw: str) -> tuple[float, list[Gap]]:
    words = raw.split()
    if len(words) < 15:
        return 0.2, [Gap("eksik", "kisa", "anlatım çok kısa: kendi cümlelerinle biraz daha aç")]
    sentences = [s for s in re.split(r"[.!?]+", raw) if s.strip()]
    avg = len(words) / max(len(sentences), 1)
    score, gaps = 1.0, []
    if avg > 28:
        score -= 0.4
        gaps.append(Gap("eksik", "uzun_cumle", "cümleler çok uzun; kısa cümleler küçük birine daha kolay gelir"))
    jargon = [j for j in JARGON if j in raw.lower()]
    if jargon:
        score -= 0.2 * len(jargon)
        gaps.append(Gap("eksik", "terim", f"ağır terimler: {', '.join(jargon)}"))
    return max(score, 0.0), gaps


class RuleEvaluator:
    def evaluate(self, node_id: str, explanation: str) -> Assessment:
        rubric: Rubric | None = RUBRICS.get(node_id)
        if rubric is None:
            raise KeyError(node_id)
        text = normalize(explanation)
        gaps: list[Gap] = []
        questions: list[str] = []

        covered = 0.0
        for idea in rubric.ideas:
            if idea.matches(text):
                covered += idea.weight
            else:
                gaps.append(Gap("eksik", idea.code, idea.label))
                questions.append(idea.question)
        total_w = sum(i.weight for i in rubric.ideas)
        concept = covered / total_w

        traces = [t for t in rubric.traces if t.found(text)]
        examples = _frac_examples(text) if rubric.example_kind == "frac_add" else _eq_examples(text)
        mis_codes = {t.code for t in traces} | {e.misconception for e in examples if e.misconception}
        for code in sorted(mis_codes):
            gaps.append(Gap("yanilgi", code, REGISTRY[code].description if code in REGISTRY else code))
        for t in traces:
            questions.insert(0, t.question)
        for e in examples:
            if not e.correct and e.misconception is None:
                gaps.append(Gap("yanlis", "ornek", f"örnekte hesap hatası: {e.text}"))
        if mis_codes:
            concept = min(concept, 0.4)

        if not examples:
            example_score = 0.3
            gaps.append(Gap("eksik", "ornek_yok", "sayılarla bir örnek ver"))
            questions.append("Bunu bir örnek sayılarla gösterebilir misin?")
        else:
            example_score = sum(e.correct for e in examples) / len(examples)

        pre_hits = [i for i in rubric.prerequisite_links if i.matches(text)]
        prereq = min(1.0, float(sum(i.weight for i in pre_hits)))
        if not pre_hits:
            questions.append(rubric.prerequisite_links[0].question)

        plain, plain_gaps = _plain_language(explanation[:MAX_CHARS])
        gaps.extend(plain_gaps)

        scores = {"kavram_dogrulugu": round(concept, 3), "ornek_kullanimi": round(example_score, 3),
                  "onkosul_baglantisi": round(prereq, 3), "sade_dil": round(plain, 3)}
        total = round(sum(WEIGHTS[k] * v for k, v in scores.items()), 3)
        passed = total >= PASS_TOTAL and concept >= PASS_CONCEPT and not mis_codes and example_score == 1.0
        # meraklı arkadaş en çok iki soru sorar: önce yanılgı, sonra en ağır eksik
        return Assessment(node_id, scores, total, passed, gaps, examples, list(dict.fromkeys(questions))[:2])
