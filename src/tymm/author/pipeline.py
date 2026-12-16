"""Taslak -> Item -> inceleme; reddedilirse bulgularla yeniden yazdırma (en çok max_rounds tur)."""
from __future__ import annotations

import hashlib
import os
from fractions import Fraction

from ..boundary import BoundaryRule
from ..graph import CurriculumGraph
from ..misconception import for_concept
from ..model import ContextMode, Item, ItemKind, Option, Solution, Step
from ..pipeline import ContentRecord, GenerationFailed
from ..review import ReviewReport, review_item
from .base import AuthorError, AuthorRequest, DraftInvalid, ItemAuthor, ItemDraft, MisconceptionHint

NODE_KIND: dict[str, ItemKind] = {"frac_add_diff": "compute", "eq_two_step": "equation"}


def build_request(graph: CurriculumGraph, rule: BoundaryRule | None, node_id: str, *, context: ContextMode,
                  seed: int) -> AuthorRequest:
    node = graph.nodes.get(node_id)
    if node is None:
        raise KeyError(node_id)
    return AuthorRequest(
        node_id=node_id, node_name=node.name, grade=node.grade, kind=NODE_KIND.get(node_id, "compute"),
        context=context, number_set=rule.number_set.value if rule else None,
        max_abs_value=float(rule.max_abs_value) if rule and rule.max_abs_value is not None else None,
        allowed_ops=sorted(rule.allowed_ops) if rule else [],
        forbidden_concepts=sorted(rule.forbidden_concepts) if rule else [],
        misconceptions=[MisconceptionHint(code=m.code, description=m.description) for m in for_concept(node_id)],
        seed=seed,
    )


def draft_to_item(draft: ItemDraft, req: AuthorRequest, author: str) -> Item:
    """Şema dışı değerler (geçersiz kesir, sınır dışı indeks) AuthorError olur; anlamsal denetim review'dadır."""
    try:
        params = {p.name: Fraction(p.value) for p in draft.params}
        options = [Option(o.text, Fraction(o.value), o.misconception) for o in draft.options]
    except (ValueError, ZeroDivisionError) as exc:
        raise DraftInvalid(f"taslakta geçersiz sayı: {exc}") from exc
    if not 0 <= draft.answer_index < len(options) or not 2 <= len(options) <= 6:
        raise DraftInvalid("taslakta geçersiz şık/indeks")
    if any(len(p.name) != 1 or not "a" <= p.name <= "z" for p in draft.params):
        raise DraftInvalid("parametre adları tek küçük harf olmalı")
    if len({p.name for p in draft.params}) != len(draft.params):
        raise DraftInvalid("taslakta yinelenen parametre")
    digest = hashlib.sha256(draft.model_dump_json().encode()).hexdigest()[:12]
    return Item(
        id=f"{req.node_id}-yz-{digest}", node_id=req.node_id, kind=req.kind, stem=draft.stem,
        core_stem=draft.core_stem, params=params, answer_expr=draft.answer_expr, options=options,
        answer_index=draft.answer_index,
        solutions=[Solution(s.strategy, tuple(Step(st.text, st.before, st.after, st.component, st.uses_context)
                                              for st in s.steps)) for s in draft.solutions],
        cognitive_level=draft.cognitive_level, context_mode=req.context, ops_used=set(draft.ops_used),
        generator=f"model:{author}",
    )


def generate_with_author(author: ItemAuthor, req: AuthorRequest, graph: CurriculumGraph,
                         rule: BoundaryRule | None, *, max_rounds: int = 3) -> ContentRecord:
    """AuthorError (sağlayıcı arızası) yukarı iletilir; geçersiz taslaklar bulguyla yeniden yazdırılır."""
    attempts: list[ReviewReport] = []
    for _ in range(max_rounds):
        draft = author.draft(req)
        try:
            item = draft_to_item(draft, req, author.name)
            report = review_item(item, graph, rule)
        except (ValueError, ArithmeticError, TypeError) as exc:   # DraftInvalid, ayrıştırılamayan ifade
            req = req.model_copy(update={"feedback": [*req.feedback, f"doğrulanamadı: {exc}"]})
            continue
        attempts.append(report)
        if report.decision != "yeniden_yaz" and report.axis("baglam_islevselligi").score >= 1.0:
            rec = ContentRecord(item, report)
            rec.advance("otomatik_dogrulandi")
            rec.advance("yz_denetci_gecti")
            return rec
        req = req.model_copy(update={"feedback": [f"{a.axis}: {f}" for a in report.axes for f in a.findings]})
    raise GenerationFailed(attempts)


def author_from_env() -> ItemAuthor:
    kind = os.environ.get("TYMM_AUTHOR", "mock")
    if kind == "mock":
        from .mock import MockAuthor

        return MockAuthor()
    if kind == "anthropic":
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN")):
            raise AuthorError("TYMM_AUTHOR=anthropic ama ANTHROPIC_API_KEY tanımlı değil")
        from .anthropic_author import DEFAULT_MODEL, AnthropicAuthor

        return AnthropicAuthor(model=os.environ.get("TYMM_AUTHOR_MODEL", DEFAULT_MODEL))
    raise AuthorError(f"bilinmeyen TYMM_AUTHOR: {kind}")
