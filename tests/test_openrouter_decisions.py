import asyncio
import json
import sqlite3

import httpx
import pytest
from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.decision_provider import (
    ChoiceQuestion,
    DecisionOption,
    DecisionRequest,
    NoulQuestion,
    ScoreQuestion,
)
from rp_engine.openrouter_decisions import DECISIONS_URL
from rp_engine.providers import ProviderError, build_provider
from scripts.live_acceptance import AcceptanceTransport, CHAT_URL


def _request():
    options = [DecisionOption(id=key, label=label) for key, label in (
        ("ask", "Hỏi lại"), ("wait", "Chờ"), ("leave", "Rời bàn")
    )]
    return DecisionRequest(
        actor_id="mai", revision=7, state={"heard_vi": "Ừ, nhanh ghê ha."},
        questions=[
            NoulQuestion(question_id="act", prompt="Mai có muốn hỏi lại không?"),
            ChoiceQuestion(question_id="next", prompt="Mai muốn làm gì?", options=options),
            ScoreQuestion(question_id="urgency", prompt="Việc này gấp đến đâu?", levels=options),
        ],
    )


def test_openrouter_decision_batch_keeps_native_and_rounded_values_separate(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-key")
    monkeypatch.setenv("RP_DECISION_MODEL", "cloudflare/clef-flash")
    monkeypatch.setenv("RP_EXPRESSION_PROVIDER", "openrouter")
    model = "cloudflare/clef-flash"
    native = {"ask": 0.3333, "wait": 0.3333, "leave": 0.3333}
    requests = []

    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={
            "id": "gen-dec-fixture", "model": model, "provider": "DeepInfra",
            "usage": {"input_tokens": 21, "output_tokens": 0, "cost": 0.000000399},
            "answers": {
                "act": {"type": "noul", "noul": 0.81},
                "next": {"type": "choice", "choice": "ask", "probabilities": native,
                         "confidence": 0.1},
                "urgency": {"type": "score", "score": 1, "probabilities": {"0": 0, "1": 1, "2": 0}},
            },
        })

    provider = build_provider(decision_transport=httpx.MockTransport(handler))
    decision = asyncio.run(provider.decision_provider.evaluate(_request()))
    [request] = requests
    body = json.loads(request.content)
    assert str(request.url) == DECISIONS_URL
    assert request.headers["authorization"] == "Bearer fixture-key"
    assert body["model"] == model and body["state"] == _request().state
    assert body["provider"] == {"allow_fallbacks": False}
    assert body["questions"]["next"]["criteria"]["ask"] == "Hỏi lại"
    assert set(body["questions"]) == {"act", "next", "urgency"}
    assert decision.native_probabilities["next"] == native
    assert sum(decision.answers["next"].probabilities.values()) == pytest.approx(1)
    assert decision.answers["urgency"].probabilities == {"ask": 0, "wait": 1, "leave": 0}
    assert decision.answers["next"].confidence == 0.1
    assert decision.upstream == "DeepInfra" and decision.request_id == "gen-dec-fixture"
    assert decision.usage["input_tokens"] == 21 and decision.cost_usd == 0.000000399


@pytest.mark.parametrize(("status", "expected"), [(429, "provider_rate_limited"), (200, "provider_invalid_output")])
def test_openrouter_decision_never_falls_back_on_provider_failure(monkeypatch, status, expected):
    monkeypatch.setenv("OPENROUTER_API_KEY", "fixture-key")
    monkeypatch.setenv("RP_EXPRESSION_PROVIDER", "openrouter")
    request = _request()
    request.questions = request.questions[:1]
    calls = []

    def handler(http_request):
        calls.append(http_request)
        return httpx.Response(status, json={"answers": {"act": {"type": "refusal"}}})

    provider = build_provider(decision_transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError, match=expected):
        asyncio.run(provider.decision_provider.evaluate(request))
    assert len(calls) == 1


def test_model_settings_migrate_legacy_db_and_preserve_decision_on_legacy_post(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_DECISION_MODEL", "typesafe/jev-1.14")
    path = tmp_path / "model-settings.sqlite3"
    with sqlite3.connect(path) as connection:
        connection.execute(
            "CREATE TABLE model_selection (singleton INTEGER PRIMARY KEY, "
            "cognition_model TEXT NOT NULL, expression_model TEXT NOT NULL)"
        )
        connection.execute("INSERT INTO model_selection VALUES (1, ?, ?)", (
            "openai/gpt-oss-20b", "gemma-4-31b-it",
        ))
    route = "/api/v1/models/profiles"
    with TestClient(create_app(path, mode="mock"), base_url="http://localhost") as client:
        initial = client.get(route).json()
        assert initial["cognition"]["active_model"] == "openai/gpt-oss-20b"
        assert initial["decision"]["active_model"] == "typesafe/jev-1.14"
        selection = {"cognition_model": "openai/gpt-oss-20b", "expression_model": "gemma-4-31b-it"}
        assert client.post(route, json={**selection, "decision_model": "unknown"}).status_code == 422
        changed = client.post(route, json={**selection, "decision_model": "cloudflare/clef-flash"})
        assert changed.json()["decision"]["active_model"] == "cloudflare/clef-flash"
        assert client.post(route, json=selection).json()["decision"]["active_model"] == "cloudflare/clef-flash"
    with TestClient(create_app(path, mode="mock"), base_url="http://localhost") as reopened:
        assert reopened.get(route).json()["decision"]["active_model"] == "cloudflare/clef-flash"


def test_live_acceptance_budget_survives_restart_before_network(tmp_path):
    ledger = tmp_path / "attempts.jsonl"
    transport = AcceptanceTransport(ledger)
    model = "z-ai/glm-5.3-flash"
    for _ in range(8):
        transport.record({"status": "dispatch", "model": model, "reserved_usd": "0.0060432"})
    restarted = AcceptanceTransport(ledger)
    request = httpx.Request("POST", CHAT_URL, json={"model": model, "max_completion_tokens": 4096})
    with pytest.raises(httpx.RequestError, match="budget_exhausted"):
        asyncio.run(restarted.handle_async_request(request))
    assert restarted.calls[model] == 8
    assert AcceptanceTransport(ledger).stop_reason == "budget_exhausted"
