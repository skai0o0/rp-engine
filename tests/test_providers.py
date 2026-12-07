import asyncio
import json
import time
import traceback
from dataclasses import replace
from threading import Event

import httpx
import pytest
from fastapi.testclient import TestClient

from rp_engine import providers
from rp_engine.api import create_app
from rp_engine.providers import ProviderError, build_provider
from rp_engine.service import MockBackend
from rp_engine.world import mock_proposal

_OPENROUTER_KEY = "fake-openrouter-key-for-transport-only"
_GOOGLE_KEY = "fake-ai-studio-key-for-transport-only"
_HARNESS_KEY = "fake-harness-key-not-for-this-project"
_CANDIDATE = {
    "candidates": [
        {"npc_id": "mai", "intent": "respond", "evidence_ids": ["evt.1"], "fact_ids": []}
    ]
}
_MESSAGE = {"messages": [{"step_id": "step.1", "speaker_id": "mai", "text": "Xin chào!"}]}


@pytest.fixture(autouse=True)
def config(monkeypatch):
    for key in (
        "RP_COGNITION_MODEL",
        "RP_COGNITION_ROUTE",
        "RP_COGNITION_OUTPUT",
        "RP_COGNITION_REASONING",
        "RP_COGNITION_PROMPT_VERSION",
        "RP_EXPRESSION_MODEL",
        "RP_EXPRESSION_PROVIDER",
        "RP_EXPRESSION_OUTPUT",
        "RP_EXPRESSION_PROMPT_VERSION",
        "RP_PROVIDER_TIMEOUT_SECONDS",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("OPENROUTER_API_KEY", _OPENROUTER_KEY)
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", _GOOGLE_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", _HARNESS_KEY)
    monkeypatch.setenv("GOOGLE_API_KEY", _HARNESS_KEY)


def _call_openrouter_response(message, finish="stop", usage=None):
    data = {
        "id": "raw-request-id",
        "created": 100,
        "model": "ignored-provider-model",
        "object": "chat.completion",
        "choices": [
            {"index": 0, "finish_reason": finish, "message": {"role": "assistant", **message}}
        ],
    }
    if usage is not None:
        data["usage"] = usage
    return data


def _call_google_response(steps, status="completed", **kwargs):
    return {"id": "raw-request-id", "status": status, "steps": steps, **kwargs}


def _mock_provider(*, router=None, google=None):
    # Even a bug that calls the wrong stage cannot escape the in-memory transports.
    def fail(request):
        pytest.fail(f"Unexpected provider request: {request.method} {request.url.host}")

    captures = []

    def recording_transport(handler):
        async def dispatch(request):
            captures.append(request)
            response = (handler or fail)(request)
            return await response if asyncio.iscoroutine(response) else response

        return httpx.MockTransport(dispatch)

    with pytest.MonkeyPatch.context() as patch:
        if google is not None:
            patch.setenv("RP_EXPRESSION_PROVIDER", "google_ai_studio")
        provider = build_provider(
            "live",
            openrouter_transport=recording_transport(router),
            google_transport=recording_transport(google),
        )
    return provider, captures


def _json(request):
    return json.loads(request.content)


def test_openrouter_structured_json_and_actual_usage():
    pytest.importorskip("openai")
    response = _call_openrouter_response(
        {"content": json.dumps(_CANDIDATE), "reasoning": "DO NOT STORE REASONING"},
        usage={
            "prompt_tokens": 10,
            "completion_tokens": 20,
            "total_tokens": 30,
            "cost": 0.012,
            "completion_tokens_details": {"reasoning_tokens": 7},
        },
    )
    provider, requests = _mock_provider(router=lambda request: httpx.Response(200, json=response))
    context = {"turn": "Xin chào, Mai!"}
    result = asyncio.run(provider.cognize(context))
    assert result.payload == _CANDIDATE
    assert result.metrics == {
        "provider": "openrouter",
        "model": "z-ai/glm-5.3-flash",
        "resolved_model": "ignored-provider-model",
        "finish_reason": "stop",
        "mode": "live",
        "output_mode": "json",
        "prompt_version": providers.resolve_prompt_versions(
            provider.cognition, provider.expression
        )["cognition"],
        "cost": 0.012,
        "input_tokens": 10,
        "output_tokens": 20,
        "total_tokens": 30,
        "reasoning_tokens": 7,
        "latency_ms": result.metrics["latency_ms"],
    }
    assert "DO NOT STORE" not in repr(result)
    assert "raw-request-id" not in repr(result)
    [request] = requests
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["Authorization"] == f"Bearer {_OPENROUTER_KEY}"
    body = _json(request)
    assert body["model"] == "z-ai/glm-5.3-flash"
    assert body["provider"] == {"allow_fallbacks": False, "require_parameters": True}
    assert json.loads(body["messages"][1]["content"]) == context
    assert body["response_format"]["type"] == "json_schema"
    assert body["response_format"]["json_schema"]["schema"]["additionalProperties"] is False
    assert "$ref" not in repr(body["response_format"])
    assert not {"tools", "tool_choice", "models"}.intersection(body)


def test_openrouter_terminal_tool_and_pinned_route(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.setenv("RP_COGNITION_MODEL", "deepseek/deepseek-v4.1-flash-1017")
    monkeypatch.setenv("RP_COGNITION_ROUTE", "deepseek/turbo")
    monkeypatch.setenv("RP_COGNITION_OUTPUT", "tool")
    response = _call_openrouter_response(
        {
            "content": "Discard nearby prose.",
            "tool_calls": [
                {
                    "id": "tool-id",
                    "type": "function",
                    "function": {
                        "name": "submit_cognitive_proposal",
                        "arguments": json.dumps(_CANDIDATE),
                    },
                }
            ],
        },
        finish="tool_calls",
    )
    provider, requests = _mock_provider(router=lambda request: httpx.Response(200, json=response))
    result = asyncio.run(provider.cognize({}))
    assert result.payload == _CANDIDATE
    assert result.metrics["route"] == "deepseek/turbo"
    assert result.metrics["cost"] is None
    [request] = requests
    body = _json(request)
    assert body["model"] == "deepseek/deepseek-v4.1-flash-1017"
    assert body["provider"] == {
        "allow_fallbacks": False,
        "require_parameters": True,
        "only": ["deepseek/turbo"],
    }
    assert body["tool_choice"]["function"]["name"] == "submit_cognitive_proposal"
    assert not {"response_format", "temperature", "models", "reasoning"}.intersection(body)
    assert "Discard" not in repr(result)


def test_prompt_versions_pin_both_requests_and_expression_retry_after_restart(
    tmp_path, monkeypatch
):
    pytest.importorskip("openai")
    pytest.importorskip("google.genai")
    temp_prompts = tmp_path / "prompts"
    for role in ("cognition", "expression"):
        target = temp_prompts / role
        target.mkdir(parents=True)
        original = providers._CORE_PROMPTS_DIR / role / "v1.md"
        (target / "v1.md").write_bytes(original.read_bytes())
        (target / "v2.md").write_text(f"{role} version two")
    monkeypatch.setattr(providers, "_CORE_PROMPTS_DIR", temp_prompts)
    providers._prompt.cache_clear()

    def cognition(request):
        body = _json(request)
        payload = mock_proposal(json.loads(body["messages"][1]["content"]))
        response = _call_openrouter_response({"content": json.dumps(payload)})
        return httpx.Response(200, json=response)

    def expression(request):
        steps = json.loads(_json(request)["input"])["steps"]
        payload = {
            "messages": [
                {
                    "step_id": step["step_id"],
                    "speaker_id": step["speaker_id"],
                    "text": f"{step['pronouns']['self_term'].capitalize()} đang nghe đây.",
                }
                for step in steps
            ]
        }
        response = _call_google_response(
            [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(payload)}]}]
        )
        return httpx.Response(200, json=response)

    def settle(client, url, row):
        for _ in range(300):
            done = client.get(f"{url}/generations/{row['id']}").json()
            if done["status"] != "running":
                assert done["status"] == "committed", done
                return done
            time.sleep(0.01)
        pytest.fail("Generation did not settle")

    provider, requests = _mock_provider(router=cognition, google=expression)
    db_path = tmp_path / "pins.sqlite3"
    try:
        with TestClient(
            create_app(db_path, backend=provider), base_url="http://localhost"
        ) as client:
            session = client.post("/api/v1/sessions", json={}).json()
            url = f"/api/v1/sessions/{session['id']}"
            row = client.post(
                f"{url}/turns",
                json={
                    "client_request_id": "turn-1",
                    "expected_state_version": 0,
                    "branch_id": session["branch_id"],
                    "segments": [{"kind": "say", "text": "Chào cậu", "target": "alice"}],
                },
            ).json()
            generation = settle(client, url, row)
            pins = generation["metrics"]["prompt_versions"]
            assert generation["metrics"]["cognition"]["prompt_version"] == pins["cognition"]
            assert generation["metrics"]["expression"]["prompt_version"] == pins["expression"]
            assert generation["api_calls"] == 2
            checkpoint = client.app.state.service.store.cognition_checkpoint(
                session["id"], row["id"]
            )
            assert checkpoint["prompt_versions"] == pins
            stored = client.app.state.service.store.generation(session["id"], row["id"])
            assert stored["plan"]["prompt_versions"] == pins

        sent_cognition, sent_expression = [_json(request) for request in requests]
        assert sent_cognition["messages"][0]["content"].startswith(
            (temp_prompts / "cognition/v1.md").read_text(encoding="utf-8").strip()
        )
        assert sent_expression["system_instruction"].startswith(
            (temp_prompts / "expression/v1.md").read_text(encoding="utf-8").strip()
        )
        requests.clear()
        changed = replace(
            provider,
            cognition=replace(provider.cognition, prompt_version="v2"),
            expression=replace(provider.expression, prompt_version="v2"),
        )
        with TestClient(
            create_app(db_path, backend=changed), base_url="http://localhost"
        ) as client:
            retry = client.post(
                f"{url}/generations/{row['id']}/retry",
                json={
                    "client_request_id": "retry-1",
                    "expected_state_version": 1,
                    "branch_id": session["branch_id"],
                    "mode": "expression",
                },
            )
            assert retry.status_code == 202, retry.json()
            done = settle(client, url, retry.json())
            assert done["metrics"]["prompt_versions"] == pins
            assert done["metrics"]["prompt_version_source"] == "checkpoint"
            assert done["api_calls"] == 1
            [writer_request] = requests
            assert (
                _json(writer_request)["system_instruction"] == sent_expression["system_instruction"]
            )
    finally:
        providers._prompt.cache_clear()


@pytest.mark.parametrize(
    "model,setting,expected",
    [
        ("z-ai/glm-5.3-flash", "medium", {"effort": "medium", "exclude": True}),
        ("openai/gpt-oss-20b", "low", {"effort": "low", "exclude": True}),
        ("openai/gpt-oss-120b", "high", {"effort": "high", "exclude": True}),
        ("deepseek/deepseek-v4.1-flash-1017", "off", {"enabled": False}),
    ],
)
def test_cognition_reasoning_is_opt_in_and_model_specific(monkeypatch, model, setting, expected):
    pytest.importorskip("openai")
    monkeypatch.setenv("RP_COGNITION_MODEL", model)
    monkeypatch.setenv("RP_COGNITION_REASONING", setting)
    response = _call_openrouter_response({"content": json.dumps(_CANDIDATE)})
    provider, requests = _mock_provider(router=lambda request: httpx.Response(200, json=response))
    assert asyncio.run(provider.cognize({})).payload == _CANDIDATE
    [request] = requests
    body = _json(request)
    assert body["reasoning"] == expected
    assert "temperature" not in body


def test_google_structured_json_explicit_key_and_no_thoughts():
    pytest.importorskip("google.genai")
    response = _call_google_response(
        [
            {"type": "thought", "signature": "aGlkZGVuLXNpZ25hdHVyZQ=="},
            {"type": "model_output", "content": [{"type": "text", "text": json.dumps(_MESSAGE)}]},
        ],
        usage={
            "total_input_tokens": 5,
            "total_output_tokens": 6,
            "total_thought_tokens": 3,
            "total_tokens": 14,
        },
    )
    provider, requests = _mock_provider(google=lambda request: httpx.Response(200, json=response))
    result = asyncio.run(provider.express({"steps": ["step.1"]}))
    assert result.payload == _MESSAGE
    assert result.metrics["provider"] == "google_ai_studio"
    assert result.metrics["model"] == "gemma-4-31b-it"
    assert result.metrics["input_tokens"] == 5
    assert result.metrics["output_tokens"] == 6
    assert result.metrics["reasoning_tokens"] == 3
    assert result.metrics["total_tokens"] == 14
    assert result.metrics["cost"] is None
    assert "aGlkZGVu" not in repr(result)
    [request] = requests
    assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert request.headers["x-goog-api-key"] == _GOOGLE_KEY
    assert _HARNESS_KEY not in str(request.headers)
    body = _json(request)
    assert body["model"] == "gemma-4-31b-it"
    assert body["store"] is False
    assert body["response_format"]["mime_type"] == "application/json"
    assert not {"tools", "previous_interaction_id"}.intersection(body)


@pytest.mark.parametrize("mode", ["json", "tool"])
@pytest.mark.parametrize("fault", [None, "missing", "extra"])
def test_house_turn_three_requires_one_line_per_planned_speaker(monkeypatch, mode, fault):
    pytest.importorskip("google.genai")
    monkeypatch.setenv("RP_EXPRESSION_OUTPUT", mode)
    speakers = ["celine", "bella", "alice"]
    steps = [{"step_id": f"s3.{i}", "speaker_id": name} for i, name in enumerate(speakers, 1)]
    expected = ["Hôm qua có chuyện gì vậy?", "Cậu ấy lỡ sinh nhật chị.", "Mình hiểu rồi."]
    keys = [f"line_{i}_{name}" for i, name in enumerate(speakers, 1)]

    def google(request):
        body = _json(request)
        schema = (
            body["response_format"]["schema"] if mode == "json" else body["tools"][0]["parameters"]
        )
        assert schema["required"] == keys
        assert set(schema["properties"]) == set(keys)
        lines = dict(reversed(list(zip(keys, expected, strict=True))))
        if fault == "missing":
            del lines[keys[1]]
        elif fault == "extra":
            lines["line_4_bella"] = "..."
        response_step = (
            {"type": "model_output", "content": [{"type": "text", "text": json.dumps(lines)}]}
            if mode == "json"
            else {
                "type": "function_call",
                "id": "call-1",
                "name": "emit_roleplay_turn",
                "arguments": lines,
            }
        )
        return httpx.Response(200, json=_call_google_response([response_step]))

    provider, requests = _mock_provider(google=google)
    if fault:
        with pytest.raises(ProviderError, match="provider_invalid_output"):
            asyncio.run(provider.express({"steps": steps}))
    else:
        assert asyncio.run(provider.express({"steps": steps})).payload == {
            "messages": [dict(step, text=line) for step, line in zip(steps, expected, strict=True)]
        }
    assert len(requests) == 1


def test_google_terminal_tool_does_not_submit_tool_results(monkeypatch):
    pytest.importorskip("google.genai")
    monkeypatch.setenv("RP_EXPRESSION_MODEL", "gemma-4-26b-a4b-it")
    monkeypatch.setenv("RP_EXPRESSION_OUTPUT", "tool")
    response = _call_google_response(
        [
            {
                "type": "function_call",
                "id": "call-1",
                "name": "emit_roleplay_turn",
                "arguments": _MESSAGE,
            }
        ],
        status="requires_action",
    )
    provider, requests = _mock_provider(google=lambda request: httpx.Response(200, json=response))
    result = asyncio.run(provider.express({}))
    assert result.payload == _MESSAGE
    assert result.metrics["output_mode"] == "tool"
    [request] = requests
    body = _json(request)
    assert body["model"] == "gemma-4-26b-a4b-it"
    assert body["tools"][0]["name"] == "emit_roleplay_turn"
    assert "response_format" not in body
    assert body["generation_config"]["tool_choice"]["allowed_tools"]["mode"] == "any"


@pytest.mark.parametrize(
    "sdk,stage,handler_arg",
    [("openai", "cognize", "router"), ("google.genai", "express", "google")],
)
@pytest.mark.parametrize(
    "status,code",
    [(429, "provider_rate_limited"), (503, "provider_unavailable"), (401, "provider_auth")],
)
def test_http_errors_are_safe_and_attempted_once(sdk, stage, handler_arg, status, code, caplog):
    pytest.importorskip(sdk)
    raw = f"upstream debug detail {_OPENROUTER_KEY} {_GOOGLE_KEY}"
    provider, requests = _mock_provider(
        **{
            handler_arg: lambda request: httpx.Response(
                status,
                json={"error": {"message": raw, "code": status}},
            )
        }
    )
    context = {"payload": "PRIVATE INPUT"}
    with pytest.raises(ProviderError) as caught:
        asyncio.run(getattr(provider, stage)(context))
    error = caught.value
    assert error.code == code
    assert error.__context__ is None
    assert len(requests) == 1
    public = "".join(traceback.format_exception(error)) + repr(error.metrics) + caplog.text
    for forbidden in (_OPENROUTER_KEY, _GOOGLE_KEY, "PRIVATE INPUT", "upstream debug detail"):
        assert forbidden not in public
    assert _OPENROUTER_KEY not in repr(provider)
    assert _GOOGLE_KEY not in repr(provider)


def test_openrouter_length_telemetry_survives_failure_without_content():
    from rp_engine.service import _metrics

    pytest.importorskip("openai")
    response = _call_openrouter_response(
        {"content": "private malformed draft"},
        finish="length",
        usage={"prompt_tokens": 745, "completion_tokens": 4096, "total_tokens": 4841},
    )
    provider, requests = _mock_provider(router=lambda request: httpx.Response(200, json=response))
    with pytest.raises(ProviderError, match="^provider_invalid_output$") as caught:
        asyncio.run(provider.express({"steps": []}))
    assert len(requests) == 1
    metrics = _metrics(caught.value.metrics)
    assert metrics["model"] != metrics["resolved_model"] == "ignored-provider-model"
    assert metrics["finish_reason"] == "length"
    assert metrics["output_tokens"] == 4096
    assert "private malformed draft" not in repr(metrics)


def test_invalid_contract_does_not_fallback_and_keeps_usage():
    pytest.importorskip("openai")
    response = _call_openrouter_response(
        {"content": json.dumps({"candidates": [], "reasoning": "PRIVATE REASONING"})},
        usage={"prompt_tokens": 8, "completion_tokens": 3, "total_tokens": 11},
    )
    provider, requests = _mock_provider(router=lambda request: httpx.Response(200, json=response))
    with pytest.raises(ProviderError, match="^provider_invalid_output$") as caught:
        asyncio.run(provider.cognize({}))
    assert len(requests) == 1
    assert caught.value.__context__ is None
    assert caught.value.metrics["input_tokens"] == 8
    assert "PRIVATE REASONING" not in repr(caught.value.metrics)


@pytest.mark.filterwarnings("ignore:Interaction stopped before completion:UserWarning")
def test_google_continuation_response_does_not_send_another_request():
    pytest.importorskip("google.genai")
    body = _call_google_response([], status="requires_continuation", continuation_token="token")
    provider, requests = _mock_provider(google=lambda request: httpx.Response(200, json=body))
    with pytest.raises(ProviderError):
        asyncio.run(provider.express({}))
    assert len(requests) == 1


def test_deadline_does_not_retry(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.setenv("RP_PROVIDER_TIMEOUT_SECONDS", "0.25")

    async def stalled(request):
        await asyncio.Event().wait()

    provider, requests = _mock_provider(router=stalled)
    with pytest.raises(ProviderError, match="^provider_timeout$"):
        asyncio.run(provider.cognize({}))
    assert len(requests) == 1


def test_missing_explicit_ai_studio_key_does_not_use_ambient_key(monkeypatch):
    monkeypatch.setenv("RP_EXPRESSION_PROVIDER", "google_ai_studio")
    monkeypatch.delenv("GOOGLE_AI_STUDIO_API_KEY")
    with pytest.raises(ProviderError, match="^provider_missing_credentials$"):
        build_provider("live")


def test_default_live_expression_shares_openrouter_gateway_and_key(monkeypatch):
    pytest.importorskip("openai")
    monkeypatch.delenv("GOOGLE_AI_STUDIO_API_KEY")
    monkeypatch.setenv("RP_EXPRESSION_MODEL", "google/gemma-4-31b-it")
    response = _call_openrouter_response(
        {"content": json.dumps(_MESSAGE)},
        usage={"prompt_tokens": 7, "completion_tokens": 4, "total_tokens": 11, "cost": 0.000002},
    )
    provider, requests = _mock_provider(router=lambda _: httpx.Response(200, json=response))
    reply = asyncio.run(provider.express({"steps": _MESSAGE["messages"]}))
    assert reply.payload == _MESSAGE
    assert reply.metrics["provider"] == "openrouter"
    assert reply.metrics["model"] == "google/gemma-4-31b-it"
    assert reply.metrics["cost"] == 0.000002
    assert reply.metrics["total_tokens"] == 11
    [request] = requests
    assert str(request.url) == "https://openrouter.ai/api/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {_OPENROUTER_KEY}"
    assert _json(request)["model"] == "google/gemma-4-31b-it"


@pytest.mark.parametrize(
    "name,value",
    [
        ("RP_PROVIDER_TIMEOUT_SECONDS", "nan"),
        ("RP_PROVIDER_TIMEOUT_SECONDS", "0"),
        ("RP_COGNITION_OUTPUT", "try-everything"),
        ("RP_COGNITION_REASONING", "off"),
        ("RP_EXPRESSION_OUTPUT", "text"),
        ("RP_COGNITION_MODEL", "qwen/qwen4-35b-a3b"),
        ("RP_EXPRESSION_MODEL", "unknown"),
        ("RP_COGNITION_ROUTE", "https://untrusted.invalid/"),
    ],
)
def test_invalid_configuration_has_no_value_in_error(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ProviderError, match="^provider_config$"):
        build_provider("live")


def test_stage_system_instructions_enforce_exact_contracts():
    pytest.importorskip("openai")
    pytest.importorskip("google.genai")
    router_resp = _call_openrouter_response({"content": json.dumps(_CANDIDATE)})
    google_resp = _call_google_response(
        [{"type": "model_output", "content": [{"type": "text", "text": json.dumps(_MESSAGE)}]}]
    )
    provider, requests = _mock_provider(
        router=lambda _request: httpx.Response(200, json=router_resp),
        google=lambda _request: httpx.Response(200, json=google_resp),
    )
    assert asyncio.run(provider.cognize({"actors": []})).payload == _CANDIDATE
    assert asyncio.run(provider.express({"steps": []})).payload == _MESSAGE
    cog_sys = _json(requests[0])["messages"][0]["content"]
    assert "options" in cog_sys and "after" in cog_sys and "empty candidates" in cog_sys
    assert "uncertain" in cog_sys
    exp_sys = _json(requests[1])["system_instruction"]
    assert (
        "tiếng Việt" in exp_sys
        and "pronouns" in exp_sys
        and "forbidden_outcomes" in exp_sys
        and "mảng messages rỗng" in exp_sys
    )


def test_fenced_json_local_repair_is_strict():
    pytest.importorskip("openai")
    pytest.importorskip("google.genai")
    fenced_cand = f"  ```json\n{json.dumps(_CANDIDATE)}\n```  "
    fenced_msg = f"```\n{json.dumps(_MESSAGE)}\n```"
    trailing_fence_msg = f"{json.dumps(_MESSAGE)}\n```"
    provider, _ = _mock_provider(
        router=lambda _request: httpx.Response(
            200, json=_call_openrouter_response({"content": fenced_cand})
        ),
        google=lambda _request: httpx.Response(
            200,
            json=_call_google_response(
                [{"type": "model_output", "content": [{"type": "text", "text": fenced_msg}]}]
            ),
        ),
    )
    trailing_provider, _ = _mock_provider(
        google=lambda _request: httpx.Response(
            200,
            json=_call_google_response(
                [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": trailing_fence_msg}],
                    }
                ]
            ),
        ),
    )
    assert asyncio.run(provider.cognize({})).payload == _CANDIDATE
    assert asyncio.run(provider.express({})).payload == _MESSAGE
    assert asyncio.run(trailing_provider.express({})).payload == _MESSAGE

    extra_field = f"```json\n{json.dumps({**_CANDIDATE, 'extra': 1})}\n```"
    prose_wrapped = f"Đây là kết quả:\n```json\n{json.dumps(_CANDIDATE)}\n```"
    trailing_prose = f"{json.dumps(_CANDIDATE)}\nGiải thích thêm\n```"
    for bad in (extra_field, prose_wrapped, trailing_prose):
        bad_provider, _ = _mock_provider(
            router=lambda _request, text=bad: httpx.Response(
                200, json=_call_openrouter_response({"content": text})
            )
        )
        with pytest.raises(ProviderError, match="^provider_invalid_output$"):
            asyncio.run(bad_provider.cognize({}))


def test_studio_profile_remaps_hosted_calls_and_preserves_inflight_and_retry(tmp_path, monkeypatch):
    pytest.importorskip("openai")
    pytest.importorskip("google.genai")
    monkeypatch.setenv("RP_EMBEDDING_MODE", "local")
    monkeypatch.setenv("RP_MAX_CLIENT_SCOPE", "author")
    monkeypatch.setenv("RP_COGNITION_REASONING", "medium")
    db_path = tmp_path / "models.sqlite3"
    profiles_url = "/api/v1/models/profiles"
    selection = {
        "cognition_model": "deepseek/deepseek-v4.1-flash-1017",
        "expression_model": "gemma-4-26b-a4b-it",
    }
    first_cognition = Event()
    release_cognition = Event()

    async def router(request):
        if not first_cognition.is_set():
            first_cognition.set()
            assert await asyncio.to_thread(release_cognition.wait, 10)
        context = json.loads(_json(request)["messages"][-1]["content"])
        output = mock_proposal(context)
        assert output["candidates"]
        return httpx.Response(200, json=_call_openrouter_response({"content": json.dumps(output)}))

    async def google(request):
        output = await MockBackend().express(json.loads(_json(request)["input"]))
        return httpx.Response(
            200,
            json=_call_google_response(
                [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": json.dumps(output.payload)}],
                    }
                ]
            ),
        )

    def settle(client, url):
        stream = client.get(f"{url}/stream")
        assert "event: terminal" in stream.text
        response = client.get(url)
        _assert_no_provider_keys(response.text)
        generation = response.json()
        assert generation["status"] == "committed", generation
        return generation

    provider, calls = _mock_provider(router=router, google=google)
    app = create_app(db_path, mode="live", backend=provider)
    with TestClient(app, base_url="http://localhost") as client:
        session = client.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        session_url = f"/api/v1/sessions/{session['id']}"
        turn_request = {
            "client_request_id": "before-switch",
            "expected_state_version": session["version"],
            "branch_id": session["branch_id"],
            "segments": [
                {
                    "kind": "say",
                    "target": "alice",
                    "topic": "ask_about_bella",
                    "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
                }
            ],
        }
        first = client.post(f"{session_url}/turns", json=turn_request)
        assert first.status_code == 202
        first_id = first.json()["id"]
        first_url = f"{session_url}/generations/{first_id}"
        try:
            assert first_cognition.wait(10)
            update = client.post(profiles_url, json=selection)
            assert update.status_code == 200
            _assert_no_provider_keys(update.text)
            assert update.json()["cognition"]["active_model"] == selection["cognition_model"]
            assert update.json()["cognition"]["reasoning"] == "auto"
            assert update.json()["expression"]["active_model"] == selection["expression_model"]
            assert client.get(session_url).json()["version"] == session["version"]
        finally:
            release_cognition.set()

        generation = settle(client, first_url)
        assert generation["api_calls"] == 2
        assert generation["metrics"]["cognition"]["model"] == "z-ai/glm-5.3-flash"
        assert generation["metrics"]["expression"]["model"] == "gemma-4-31b-it"
        assert [_json(request)["model"] for request in calls] == [
            "z-ai/glm-5.3-flash",
            "gemma-4-31b-it",
        ]
        assert _json(calls[0])["reasoning"] == {"effort": "medium", "exclude": True}
        assert client.post(f"{session_url}/turns", json=turn_request).json()["id"] == first_id
        assert len(calls) == 2

    provider, calls = _mock_provider(router=router, google=google)
    app = create_app(db_path, mode="live", backend=provider)
    with TestClient(app, base_url="http://localhost") as client:
        profiles = client.get(profiles_url).json()
        assert profiles["cognition"]["active_model"] == selection["cognition_model"]
        assert profiles["expression"]["active_model"] == selection["expression_model"]
        for retry_mode, called_models in (
            ("expression", [selection["expression_model"]]),
            ("full", [selection["cognition_model"], selection["expression_model"]]),
        ):
            calls.clear()
            current = client.get(session_url).json()
            retry = client.post(
                f"{first_url}/retry",
                json={
                    "mode": retry_mode,
                    "client_request_id": f"retry-{retry_mode}",
                    "branch_id": current["branch_id"],
                    "expected_state_version": current["version"],
                },
            )
            assert retry.status_code == 202, retry.text
            generation = settle(client, f"{session_url}/generations/{retry.json()['id']}")
            assert generation["api_calls"] == len(called_models)
            assert [_json(request)["model"] for request in calls] == called_models
            stage_metrics = {
                stage: generation["metrics"][stage]["model"]
                for stage in ("cognition", "expression")
                if stage in generation["metrics"]
            }
            assert list(stage_metrics.values()) == called_models
            if retry_mode == "full":
                assert "reasoning" not in _json(calls[0])
        assert client.get(first_url).json()["metrics"]["expression"]["model"] == "gemma-4-31b-it"


def _assert_no_provider_keys(text):
    assert not any(key in text for key in (_OPENROUTER_KEY, _GOOGLE_KEY, _HARNESS_KEY))


def test_studio_profile_scope_and_strict_allowlists(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_MAX_CLIENT_SCOPE", "author")
    url = "/api/v1/models/profiles"
    selection = {"cognition_model": "openai/gpt-oss-120b", "expression_model": "gemma-4-26b-a4b-it"}
    with TestClient(
        create_app(tmp_path / "models.sqlite3", mode="mock"), base_url="http://localhost"
    ) as client:
        saved = client.post(url, json=selection)
        assert saved.status_code == 200
        _assert_no_provider_keys(saved.text)
        for invalid, expected in (
            (
                {**selection, "cognition_model": selection["expression_model"]},
                "invalid_model_profile",
            ),
            ({**selection, "expression_model": _GOOGLE_KEY}, "invalid_model_profile"),
            ({**selection, "api_key": _OPENROUTER_KEY}, "invalid_request"),
        ):
            rejected = client.post(url, json=invalid)
            assert rejected.status_code == 422
            assert rejected.json()["detail"]["code"] == expected
            _assert_no_provider_keys(rejected.text)
        assert client.get(url).json() == saved.json()
        assert client.get(f"{url}?scope=player").status_code == 403
        assert client.get(f"{url}?scope=debug").status_code == 403
        assert (
            client.post(
                url, json=selection, headers={"origin": "https://other.example"}
            ).status_code
            == 403
        )
        monkeypatch.setenv("RP_MAX_CLIENT_SCOPE", "player")
        assert client.get(url).status_code == 403
        assert client.post(f"{url}?scope=author", json=selection).status_code == 403
