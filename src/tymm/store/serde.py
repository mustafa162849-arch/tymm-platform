"""ContentRecord <-> JSON. Kesirler 'p/q' metni olarak saklanır; kayıpsız gidiş-dönüş testlidir."""
from __future__ import annotations

import hashlib
import json
from fractions import Fraction
from typing import Any, cast

from ..model import ContextMode, Difficulty, Item, ItemKind, Option, Solution, Step
from ..review import AxisResult, Decision, ReviewReport

JSON = dict[str, Any]


def _f(x: Fraction) -> str:
    return f"{x.numerator}/{x.denominator}"


def item_to_json(item: Item) -> JSON:
    return {
        "id": item.id, "node_id": item.node_id, "kind": item.kind, "stem": item.stem,
        "core_stem": item.core_stem, "params": {k: _f(v) for k, v in item.params.items()},
        "answer_expr": item.answer_expr,
        "options": [{"text": o.text, "value": _f(o.value), "misconception": o.misconception} for o in item.options],
        "answer_index": item.answer_index,
        "solutions": [{"strategy": s.strategy, "steps": [
            {"text": st.text, "before": st.before, "after": st.after, "component": st.component,
             "uses_context": st.uses_context} for st in s.steps]} for s in item.solutions],
        "cognitive_level": item.cognitive_level, "context_mode": item.context_mode,
        "ops_used": sorted(item.ops_used), "generator": item.generator, "difficulty": item.difficulty,
    }


def item_from_json(d: JSON) -> Item:
    return Item(
        id=d["id"], node_id=d["node_id"], kind=cast(ItemKind, d["kind"]), stem=d["stem"],
        core_stem=d["core_stem"], params={k: Fraction(v) for k, v in d["params"].items()},
        answer_expr=d["answer_expr"],
        options=[Option(o["text"], Fraction(o["value"]), o["misconception"]) for o in d["options"]],
        answer_index=d["answer_index"],
        solutions=[Solution(s["strategy"], tuple(Step(**st) for st in s["steps"])) for s in d["solutions"]],
        cognitive_level=d["cognitive_level"], context_mode=cast(ContextMode, d["context_mode"]),
        ops_used=set(d["ops_used"]), generator=d["generator"],
        difficulty=cast(Difficulty, d.get("difficulty", "orta")),
    )


def report_to_json(r: ReviewReport) -> JSON:
    return {"item_id": r.item_id, "decision": r.decision, "confidence": r.confidence,
            "axes": [{"axis": a.axis, "score": a.score, "findings": list(a.findings), "hard": a.hard}
                     for a in r.axes]}


def report_from_json(d: JSON) -> ReviewReport:
    return ReviewReport(d["item_id"], [AxisResult(a["axis"], a["score"], list(a["findings"]), a["hard"])
                                       for a in d["axes"]],
                        cast(Decision, d["decision"]), d["confidence"])


def canonical(d: JSON) -> str:
    return json.dumps(d, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def content_hash(d: JSON) -> str:
    return hashlib.sha256(canonical(d).encode()).hexdigest()
