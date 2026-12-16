"""Çevrimdışı, deterministik sağlayıcı: şablon üreticisini taslağa çevirir. API anahtarı gerektirmez.

İsteğe bağlı `scripted` listesi testlerde belirli (örn. hatalı) taslakları sırayla döndürmek içindir.
"""
from __future__ import annotations

import random
from fractions import Fraction

from ..items import TEMPLATES, TemplateError
from .base import AuthorError, AuthorRequest, DraftOption, DraftSolution, DraftStep, ItemDraft, Param


def _f(x: Fraction) -> str:
    return str(x.numerator) if x.denominator == 1 else f"{x.numerator}/{x.denominator}"


class MockAuthor:
    def __init__(self, scripted: list[ItemDraft] | None = None) -> None:
        self._scripted = list(scripted or [])
        self.requests: list[AuthorRequest] = []

    @property
    def name(self) -> str:
        return "mock"

    def draft(self, req: AuthorRequest) -> ItemDraft:
        self.requests.append(req)
        if self._scripted:
            return self._scripted.pop(0)
        tpl = TEMPLATES.get(req.node_id)
        if tpl is None:
            raise AuthorError(f"mock sağlayıcıda bu düğüm için şablon yok: {req.node_id}")
        rng = random.Random(req.seed * 1_000 + len(req.feedback))
        try:
            item = tpl(rng, req.context)
        except TemplateError as exc:
            raise AuthorError(str(exc)) from exc
        return ItemDraft(
            stem=item.stem, core_stem=item.core_stem,
            params=[Param(name=k, value=_f(v)) for k, v in item.params.items()],
            answer_expr=item.answer_expr,
            options=[DraftOption(text=o.text, value=_f(o.value), misconception=o.misconception) for o in item.options],
            answer_index=item.answer_index,
            solutions=[DraftSolution(strategy=s.strategy, steps=[
                DraftStep(text=st.text, before=st.before, after=st.after, component=st.component,
                          uses_context=st.uses_context) for st in s.steps]) for s in item.solutions],
            cognitive_level=item.cognitive_level, ops_used=sorted(item.ops_used),
        )
