"""Model yazar katmanı: sağlayıcıdan bağımsız kapılar. Gerçek model çağrısı yapılmaz."""
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from tymm.api import create_app
from tymm.author import AuthorError, MockAuthor, build_request, generate_with_author
from tymm.author.anthropic_author import AnthropicAuthor
from tymm.author.pipeline import author_from_env
from tymm.pipeline import GenerationFailed
from tymm.seed import seed_graph
from tymm.store import InMemoryStore

KEY = {"X-Editor-Key": "k"}


def req(graph, rules, node="frac_add_diff", **kw):
    return build_request(graph, rules.get(node), node, context=kw.get("context", "none"), seed=kw.get("seed", 1))


def good_draft(graph, rules, node="frac_add_diff"):
    return MockAuthor().draft(req(graph, rules, node))


def test_mock_author_passes_gates(graph, rules):
    for node in ("frac_add_diff", "eq_two_step"):
        rec = generate_with_author(MockAuthor(), req(graph, rules, node), graph, rules.get(node))
        assert rec.state == "yz_denetci_gecti" and rec.item.generator == "model:mock"


def test_request_carries_boundaries_and_misconceptions(graph, rules):
    r = req(graph, rules)
    assert r.grade == 6 and "ondalık gösterim" in r.forbidden_concepts
    assert {m.code for m in r.misconceptions} >= {"M_FRAC_ADD_PARTS", "M_FRAC_ADD_MULTIPLY"}


def test_wrong_answer_from_model_is_rejected_then_feedback_sent(graph, rules):
    bad = good_draft(graph, rules)
    wrong = (bad.answer_index + 1) % len(bad.options)
    bad = bad.model_copy(update={"answer_index": wrong})
    author = MockAuthor(scripted=[bad, bad, bad])
    with pytest.raises(GenerationFailed):
        generate_with_author(author, req(graph, rules), graph, rules.get("frac_add_diff"))
    assert author.requests[1].feedback, "ikinci tur bulguları almalı"


def test_invented_misconception_rejected(graph, rules):
    d = good_draft(graph, rules)
    opts = [o.model_copy(update={"misconception": "M_UYDURMA"}) if o.misconception else o for o in d.options]
    with pytest.raises(GenerationFailed):
        generate_with_author(MockAuthor(scripted=[d.model_copy(update={"options": opts})] * 3),
                             req(graph, rules), graph, rules.get("frac_add_diff"))


def test_malformed_then_good_draft_recovers(graph, rules):
    d = good_draft(graph, rules)
    broken = d.model_copy(update={"params": [p.model_copy(update={"value": "1/0"}) for p in d.params]})
    rec = generate_with_author(MockAuthor(scripted=[broken, d]), req(graph, rules), graph, rules.get("frac_add_diff"))
    assert rec.state == "yz_denetci_gecti"


def test_unsafe_expression_in_steps_does_not_crash(graph, rules):
    d = good_draft(graph, rules)
    sols = [s.model_copy(update={"steps": [st.model_copy(update={"before": "__import__('os')"}) for st in s.steps]})
            for s in d.solutions]
    with pytest.raises(GenerationFailed):
        generate_with_author(MockAuthor(scripted=[d.model_copy(update={"solutions": sols})] * 3),
                             req(graph, rules), graph, rules.get("frac_add_diff"))


class FakeClient:
    def __init__(self, resp):
        self.calls = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(parse=self._parse))
        self._resp = resp

    def _parse(self, **kw):
        self.calls.append(kw)
        return self._resp


def test_anthropic_author_request_shape_and_result(graph, rules):
    d = good_draft(graph, rules)
    fake = FakeClient(SimpleNamespace(stop_reason="end_turn", parsed_output=d))
    out = AnthropicAuthor(client=fake).draft(req(graph, rules))
    assert out == d
    call = fake.calls[0]
    assert call["model"] == "claude-opus-5-5" and call["fallbacks"] == "default"
    assert "M_FRAC_ADD_PARTS" in call["messages"][0]["content"]


@pytest.mark.parametrize("stop", ["refusal", "max_tokens"])
def test_anthropic_author_stop_reasons(graph, rules, stop):
    fake = FakeClient(SimpleNamespace(stop_reason=stop, parsed_output=None))
    with pytest.raises(AuthorError):
        AnthropicAuthor(client=fake).draft(req(graph, rules))


def test_author_from_env(monkeypatch):
    monkeypatch.delenv("TYMM_AUTHOR", raising=False)
    assert author_from_env().name == "mock"
    monkeypatch.setenv("TYMM_AUTHOR", "anthropic")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("ANTHROPIC_AUTH_TOKEN", raising=False)
    with pytest.raises(AuthorError, match="ANTHROPIC_API_KEY"):
        author_from_env()


def test_api_ai_endpoint_needs_signatures_to_publish():
    c = TestClient(create_app(auth=False, editor_key="k", store=InMemoryStore(seed_graph()), author=MockAuthor()))
    assert c.post("/editor/items/ai", json={"node_id": "eq_two_step"}).status_code == 401
    r = c.post("/editor/items/ai", json={"node_id": "eq_two_step", "seed": 4}, headers=KEY)
    assert r.status_code == 201 and r.json()["generator"] == "model:mock"
    iid = r.json()["item_id"]
    assert c.post(f"/editor/items/{iid}/advance", json={"to": "editor_onayli"}, headers=KEY).status_code == 409
    assert c.post("/editor/items/ai", json={"node_id": "yok"}, headers=KEY).status_code == 422


def test_api_ai_endpoint_maps_provider_failure_to_502():
    class Down:
        name = "down"

        def draft(self, req):
            raise AuthorError("ağ")
    c = TestClient(create_app(auth=False, editor_key="k", store=InMemoryStore(seed_graph()), author=Down()))
    assert c.post("/editor/items/ai", json={"node_id": "eq_two_step"}, headers=KEY).status_code == 502
