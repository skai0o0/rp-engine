import asyncio
from unicodedata import normalize

import pytest

from rp_engine.contracts import ExpressionOutput, TurnRequest
from rp_engine.service import (
    MockBackend,
    Result,
    TurnError,
    TurnService,
    public_generation,
    render_batch,
)
from rp_engine.store import Store
from rp_engine.world import initial_state


def setup(tmp_path, backend):
    store = Store(tmp_path / "state.db")
    s = store.create_session("golden", initial_state())
    req = TurnRequest.model_validate(
        {
            "client_request_id": "turn-1",
            "branch_id": s["branch_id"],
            "expected_state_version": 0,
            "segments": [{"kind": "say", "text": "Chào cậu", "target": "alice"}],
        }
    )
    return store, s, req, TurnService(store, backend)


def test_cancel_before_task_started_releases_claim(tmp_path):
    async def go():
        store, s, req, service = setup(tmp_path, MockBackend())
        generation = service.submit(s["id"], req)
        await service.close()
        row = store.generation(s["id"], generation["id"])
        assert row["status"] == "failed" and row["error"] == "interrupted" and row["api_calls"] == 0
        assert store.session(s["id"])["active_generation"] is None

    asyncio.run(go())


def test_progress_failure_releases_claim_even_without_final_progress(tmp_path, monkeypatch):
    async def go():
        store, s, req, service = setup(tmp_path, MockBackend())

        def unavailable(*_args, **_kwargs):
            raise OSError("local failure")

        monkeypatch.setattr(store, "progress", unavailable)
        generation = service.submit(s["id"], req)
        await asyncio.gather(*service.tasks)
        row = store.generation(s["id"], generation["id"])
        assert row["status"] == "failed" and store.session(s["id"])["version"] == 0

    asyncio.run(go())


def test_provider_metrics_survive_without_private_fields(tmp_path):
    class WithMetrics(MockBackend):
        async def cognize(self, context):
            result = await super().cognize(context)
            return Result(
                result.payload,
                {
                    "model": "fixture",
                    "input_tokens": 42,
                    "reasoning_tokens": 11,
                    "reasoning": "private",
                    "cost": None,
                },
            )

    async def go():
        store, s, req, service = setup(tmp_path, WithMetrics())
        generation = service.submit(s["id"], req)
        await asyncio.gather(*service.tasks)
        data = public_generation(store.generation(s["id"], generation["id"]))
        assert data["status"] == "committed"
        assert data["metrics"]["cognition"] == {
            "model": "fixture",
            "input_tokens": 42,
            "reasoning_tokens": 11,
            "cost": None,
        }

    asyncio.run(go())


def test_render_batch_deduplicates_disclosure_when_terms_covered():
    step = {
        "step_id": "s1.1",
        "speaker_id": "alice",
        "speaker": "Alice",
        "audience_ids": ["user"],
        "disclosure": "Hôm qua cậu hứa đến dự sinh nhật Bella, nhưng cậu không đến.",
        "disclosure_terms": ["sinh nhật"],
    }
    ctx = {"steps": [step], "transcript": []}

    missing = render_batch(
        ctx,
        ExpressionOutput.model_validate(
            {
                "messages": [
                    {"step_id": "s1.1", "speaker_id": "alice", "text": "Bella đang giận đấy."}
                ]
            }
        ),
    )
    assert missing == [
        {
            "speaker_id": "alice",
            "speaker": "Alice",
            "text": "Bella đang giận đấy.\nHôm qua cậu hứa đến dự sinh nhật Bella, nhưng cậu không đến.",
            "kind": "npc",
        }
    ]

    nfd_covered = normalize("NFD", "Hôm qua là SINH NHẬT của Bella mà cậu quên.")
    covered = render_batch(
        ctx,
        ExpressionOutput.model_validate(
            {"messages": [{"step_id": "s1.1", "speaker_id": "alice", "text": nfd_covered}]}
        ),
    )
    assert covered == [
        {"speaker_id": "alice", "speaker": "Alice", "text": nfd_covered, "kind": "npc"}
    ]


@pytest.mark.parametrize(
    "step,text,should_fail",
    [
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "reassure",
                "forbidden_outcomes": ["forgive_fully"],
            },
            "Thôi được, tôi đã tha thứ hết cho cậu rồi.",
            True,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "reassure",
                "forbidden_outcomes": ["forgive_fully"],
            },
            "Tôi không còn giận cậu nữa.",
            True,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "reassure",
                "forbidden_outcomes": ["forgive_fully"],
            },
            "Tôi chưa thể tha thứ ngay đâu, cần thêm thời gian.",
            False,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "decline",
                "forbidden_outcomes": ["accept_invitation"],
            },
            "Được rồi, tôi sẽ sang ngay.",
            True,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "decline",
                "forbidden_outcomes": ["accept_invitation"],
            },
            "Chưa đâu, tôi không đi đâu.",
            False,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "alice",
                "intent": "acknowledge",
                "forbidden_outcomes": ["decline_invitation"],
            },
            "Tớ không vào đâu.",
            True,
        ),
        (
            {
                "step_id": "s1",
                "speaker_id": "bella",
                "intent": "explain",
                "facts": [{"id": "birthday_missed"}],
                "forbidden_outcomes": ["reveal_other_facts"],
            },
            "Nghe nói mẹ cậu vừa nhập viện hôm qua.",
            True,
        ),
    ],
)
def test_render_batch_enforces_forbidden_outcomes(step, text, should_fail):
    ctx = {"steps": [{**step, "speaker": "Bella", "audience_ids": ["user"]}], "transcript": []}
    written = ExpressionOutput.model_validate(
        {"messages": [{"step_id": step["step_id"], "speaker_id": step["speaker_id"], "text": text}]}
    )
    if should_fail:
        with pytest.raises(TurnError, match="^intent_reversal$"):
            render_batch(ctx, written)
    else:
        assert render_batch(ctx, written)[0]["text"] == text


def test_intent_reversal_fails_service_and_keeps_retry_plan(tmp_path):
    class ReversalBackend(MockBackend):
        async def express(self, context):
            return Result(
                {
                    "messages": [
                        {
                            "step_id": context["steps"][0]["step_id"],
                            "speaker_id": context["steps"][0]["speaker_id"],
                            "text": "Thôi, tôi đã tha thứ hoàn toàn cho cậu rồi.",
                        }
                    ]
                },
                {"provider": "mock"},
            )

    async def go():
        store = Store(tmp_path / "state.db")
        state = initial_state()
        state["doors"]["kitchen_door"] = "open"
        state["positions"]["user"] = "kitchen"
        s = store.create_session("golden", state)
        req = TurnRequest.model_validate(
            {
                "client_request_id": "reversal-1",
                "branch_id": s["branch_id"],
                "expected_state_version": 0,
                "segments": [
                    {
                        "kind": "say",
                        "target": "bella",
                        "topic": "no_pressure",
                        "text": "Cậu không cần phải tha thứ ngay đâu.",
                    }
                ],
            }
        )
        service = TurnService(store, ReversalBackend())
        generation = service.submit(s["id"], req)
        await asyncio.gather(*service.tasks)
        row = public_generation(store.generation(s["id"], generation["id"]))
        assert row["status"] == "failed"
        assert row["error"] == "intent_reversal"
        assert row["can_retry"] is True
        assert store.session(s["id"])["version"] == 0

    asyncio.run(go())


def test_empty_actors_and_empty_candidates_short_circuit_api_calls(tmp_path):
    class CountingBackend(MockBackend):
        def __init__(self, *, empty_candidates=False):
            self.cog_calls = 0
            self.exp_calls = 0
            self.empty_candidates = empty_candidates

        async def cognize(self, context):
            self.cog_calls += 1
            if self.empty_candidates:
                return Result({"candidates": []}, {"provider": "mock"})
            return await super().cognize(context)

        async def express(self, context):
            self.exp_calls += 1
            return await super().express(context)

    async def go():
        store = Store(tmp_path / "state.db")
        s0 = store.create_session("golden", initial_state())
        b0 = CountingBackend()
        svc0 = TurnService(store, b0)
        g0 = svc0.submit(
            s0["id"],
            TurnRequest.model_validate(
                {
                    "client_request_id": "wait-1",
                    "branch_id": s0["branch_id"],
                    "expected_state_version": 0,
                    "segments": [{"kind": "wait"}],
                }
            ),
        )
        await asyncio.gather(*svc0.tasks)
        v0 = public_generation(store.generation(s0["id"], g0["id"]))
        assert v0["status"] == "committed"
        assert v0["api_calls"] == 0
        assert v0["can_retry"] is False
        assert (b0.cog_calls, b0.exp_calls) == (0, 0)

        s1 = store.session(s0["id"])
        b1 = CountingBackend(empty_candidates=True)
        svc1 = TurnService(store, b1)
        g1 = svc1.submit(
            s1["id"],
            TurnRequest.model_validate(
                {
                    "client_request_id": "quiet-1",
                    "branch_id": s1["branch_id"],
                    "expected_state_version": 1,
                    "segments": [{"kind": "say", "target": "alice", "text": "Chào cậu"}],
                }
            ),
        )
        await asyncio.gather(*svc1.tasks)
        v1 = public_generation(store.generation(s1["id"], g1["id"]))
        assert v1["status"] == "committed"
        assert v1["api_calls"] == 1
        assert v1["can_retry"] is False
        assert (b1.cog_calls, b1.exp_calls) == (1, 0)

    asyncio.run(go())


def test_mock_backend_express_uses_step_pronouns():
    async def go():
        res = await MockBackend().express(
            {
                "steps": [
                    {
                        "step_id": "s1.1",
                        "speaker_id": "celine",
                        "intent": "ask",
                        "pronouns": {"target_id": "bella", "self_term": "em", "other_term": "chị"},
                    }
                ]
            }
        )
        text = res.payload["messages"][0]["text"]
        assert "chị" in text and "em" in text

    asyncio.run(go())
