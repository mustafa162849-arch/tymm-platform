"""Claude ile soru taslağı. `anthropic` paketi ve ANTHROPIC_API_KEY gerekir (pip install 'tymm[llm]').

Yapılandırılmış çıktı (Pydantic şeması) kullanılır; model çıktısı yine de verify/review kapılarından geçer,
yani model yanlış cevap veya uydurma çeldirici yazarsa soru yayına giremez.
"""
from __future__ import annotations

import json
from typing import Any

from .base import PROMPT_VERSION, AuthorError, AuthorRequest, ItemDraft

DEFAULT_MODEL = "claude-opus-5-5"

SYSTEM = """Sen Türkiye Yüzyılı Maarif Modeli (TYMM) matematik programına göre çoktan seçmeli soru yazan bir \
ölçme-değerlendirme uzmanısın. Kurallar:
- Soru yalnız verilen öğrenme çıktısını ölçer; sayı kümesi, işlem ve yasak kavram sınırlarına uyar.
- Tam bir doğru şık olur. Her çeldirici, listede verilen bir yanılgı kodunun kuralını soru parametrelerine \
uygulayarak elde edilen değerdir ve o kodu taşır. Liste dışında yanılgı kodu uydurma.
- En az iki farklı çözüm yolu yaz. Her adımın before/after alanı SymPy ile ayrıştırılabilir olmalı ve \
adımlar matematiksel olarak eşdeğer olmalı.
- Bağlam 'functional' ise bağlam çözüm için gerekli olmalı (veri seçimi/modelleme adımı, uses_context=true); \
'none' ise bağlam kullanma.
- Dil: sınıf düzeyine uygun, sade Türkçe. Parametre adları tek küçük harf (a, b, c, ...)."""


class AnthropicAuthor:
    def __init__(self, client: Any | None = None, *, model: str = DEFAULT_MODEL, effort: str = "high",
                 max_tokens: int = 16000) -> None:
        if client is None:
            try:
                import anthropic
            except ImportError as exc:   # pragma: no cover - ortam bağımlı
                raise AuthorError("anthropic paketi kurulu değil: pip install 'tymm[llm]'") from exc
            client = anthropic.Anthropic()
        self._client: Any = client
        self._model = model
        self._effort = effort
        self._max_tokens = max_tokens

    @property
    def name(self) -> str:
        return f"{self._model}:{PROMPT_VERSION}"

    def draft(self, req: AuthorRequest) -> ItemDraft:
        user = ("Aşağıdaki program bağlamı için tek soru yaz. JSON alanları şemaya uymalı.\n\n"
                + json.dumps(req.model_dump(), ensure_ascii=False, indent=2))
        if req.feedback:
            user += "\n\nÖnceki taslak incelemede reddedildi. Bulguları gider:\n- " + "\n- ".join(req.feedback)
        try:
            resp = self._client.beta.messages.parse(
                model=self._model,
                max_tokens=self._max_tokens,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={"effort": self._effort},
                system=SYSTEM,
                messages=[{"role": "user", "content": user}],
                output_format=ItemDraft,
            )
        except Exception as exc:   # SDK kendi yeniden denemesini yaptı; burada tek tip hataya çevrilir
            raise AuthorError(f"model çağrısı başarısız: {type(exc).__name__}: {exc}") from exc
        if resp.stop_reason == "refusal":
            raise AuthorError("model isteği reddetti")
        if resp.stop_reason == "max_tokens":
            raise AuthorError("yanıt max_tokens sınırında kesildi")
        parsed = resp.parsed_output
        if not isinstance(parsed, ItemDraft):
            raise AuthorError("model şemaya uygun çıktı vermedi")
        return parsed
