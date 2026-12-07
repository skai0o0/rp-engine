import asyncio

import pytest

from rp_engine.action_queue import ActionQueueConfig
from rp_engine.contracts import TurnRequest
from rp_engine.service import MockBackend, Result, TurnService
from rp_engine.store import Store
from rp_engine.world import initial_state


@pytest.mark.parametrize("volume", ["normal", "whisper"], ids=["shared-source", "limited-source"])
def test_generalized_expression_uses_directed_presentation_without_raw_memory(tmp_path, volume):
    class WriterProbe(MockBackend):
        writer = None

        async def cognize(self, context):
            alice = next(actor for actor in context["actors"] if actor["npc_id"] == "alice")
            option = next(opt for opt in alice["options"] if opt["intent"] == "respond")
            return Result({"candidates": [{"npc_id": "alice", "target_id": "bella", **option}]}, {})

        async def express(self, context):
            self.writer = context
            return await super().express(context)

    async def run(tension):
        state = initial_state("golden")
        state["positions"]["bella"] = "living_room"
        state["actor_status"]["alice"] = "awake"
        state["actor_status"]["bella"] = "awake"
        graph = state["relationship_graph"]
        for key in ("alice->bella", "bella->alice"):
            graph[key].update(trust=0.8, familiarity=0.9, affinity=0.8)
        graph["alice->bella"]["tension"] = tension
        state["memories"]["mem_private_presentation"] = {
            "content": "CANARY PRIVATE READING MEMORY",
            "witnesses": ["alice"],
            "turn": 0,
        }
        store = Store(tmp_path / f"presentation-{tension}.sqlite3")
        data = store.create_session("golden", state)
        backend = WriterProbe()
        svc = TurnService(store, backend, action_queue=ActionQueueConfig(generalized=True))
        generation = svc.submit(
            data["id"],
            TurnRequest(
                client_request_id=f"presentation-{tension}",
                expected_state_version=0,
                branch_id=data["branch_id"],
                segments=[
                    {
                        "kind": "say",
                        "target": "alice",
                        "volume": volume,
                        "text": "Chuẩn bị xong chưa Alice?",
                    }
                ],
            ),
        )
        await asyncio.gather(*svc.tasks)
        result = store.generation(data["id"], generation["id"])
        assert result["status"] == "committed", result.get("error")
        steps = backend.writer["steps"]
        assert [step["speaker_id"] for step in steps] == ["alice", "bella"]
        assert steps[0]["pronouns"] == {
            "target_id": "bella",
            "target_name": "Bella",
            "self_term": "em",
            "other_term": "chị",
        }
        events = store.list_events(data["id"])
        [source] = [event for event in events if event["kind"] == "say"]
        assert "bella" in steps[0]["audience_ids"]
        if volume == "whisper":
            assert set(source["witnesses"]) == {"user", "alice"}
            assert "witnessed_source" not in steps[0]
            assert "heard_speech" not in steps[0]
        else:
            assert "bella" in source["witnesses"]
            assert steps[0]["witnessed_source"] == {
                "id": source["id"],
                "kind": "say",
                "actor_id": "user",
            }
        assert steps[1]["witnessed_source"] == {
            "id": steps[0]["step_id"],
            "kind": "npc_say",
            "actor_id": "alice",
            "intent": "respond",
        }
        for step in steps:
            assert not {"memories", "recent_dialogue", "_known_fact_ids"}.intersection(step)
        assert "CANARY PRIVATE" not in repr(backend.writer)
        events = [
            (ev["id"], ev["actor_id"], ev["kind"], ev["payload"], ev["witnesses"]) for ev in events
        ]
        return [step["relationship_mood"] for step in steps], events

    friendly, friendly_events = asyncio.run(run(0.0))
    guarded, guarded_events = asyncio.run(run(0.85))
    assert friendly == ["Thân tình, tự nhiên.", "Thân tình, tự nhiên."]
    assert guarded == ["Giữ ý và khoảng cách.", friendly[1]]
    assert friendly_events == guarded_events


def test_expression_batch_omits_context_other_planned_speaker_cannot_witness(tmp_path):
    class WriterProbe(MockBackend):
        writer = None

        async def express(self, context):
            self.writer = context
            return await super().express(context)

    async def run():
        state = initial_state("golden")
        state["positions"]["bella"] = "living_room"
        state["actor_status"].update(alice="busy", bella="busy")
        store = Store(tmp_path / "expression-cross-step.sqlite3")
        data = store.create_session("golden", state)
        backend = WriterProbe()
        service = TurnService(store, backend, action_queue=ActionQueueConfig(generalized=True))
        claim = service.submit(
            data["id"],
            TurnRequest(
                client_request_id="cross-step-expression",
                expected_state_version=0,
                branch_id=data["branch_id"],
                segments=[
                    {
                        "kind": "say",
                        "target": "alice",
                        "volume": "whisper",
                        "text": "Alice, khoan mở cửa.",
                    },
                    {
                        "kind": "say",
                        "target": "bella",
                        "volume": "whisper",
                        "text": "Bella, cậu đợi mình nhé.",
                    },
                ],
            ),
        )
        await asyncio.gather(*service.tasks)
        result = store.generation(data["id"], claim["id"])
        assert result["status"] == "committed", result.get("error")
        assert result["api_calls"] == 2
        events = store.list_events(data["id"])
        speech = [event for event in events if event["kind"] == "say"]
        replies = [event for event in events if event["kind"] == "npc_say"]
        assert [set(event["witnesses"]) for event in speech] == [
            {"user", "alice"},
            {"user", "bella"},
        ]
        assert {(event["actor_id"], event["payload"]["caused_by"]) for event in replies} == {
            ("alice", speech[0]["id"]),
            ("bella", speech[1]["id"]),
        }
        steps = backend.writer["steps"]
        assert {step["speaker_id"] for step in steps} == {"alice", "bella"}
        assert all(step["audience_ids"] == ["user"] for step in steps)
        for step in steps:
            assert "heard_speech" not in step and "witnessed_source" not in step

    asyncio.run(run())
