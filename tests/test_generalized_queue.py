import asyncio
from copy import deepcopy

import pytest
from fastapi.testclient import TestClient

from rp_engine.action_queue import ActionQueueConfig
from rp_engine.api import create_app
from rp_engine.contracts import RetryRequest, TurnRequest
from rp_engine.decision_provider import DecisionResponse, NoulAnswer
from rp_engine.service import MockBackend, Result, TurnService
from rp_engine.store import Store
from rp_engine.world import initial_state

_SPEECH = {"kind": "say", "target": "alice", "volume": "normal", "text": "Chào Alice!"}
_HIDDEN_FACT = "mother_hospitalized"
_PRIVATE_MEMORY = "BELLAS_PRIVATE_APPOINTMENT"


def _goal(goal_id, text, kind, target, *, trigger=None):
    goal = {
        "id": goal_id,
        "text": text,
        "priority": 0.8,
        "status": "active",
        "action": {"kind": kind, "target_id": target},
    }
    if trigger is not None:
        goal["trigger"] = trigger
    return goal


def _mixed_state(*, sleeping_bella=False):
    state = initial_state("golden")
    state["clock_seconds"] = 68455
    state["positions"]["bella"] = "living_room"
    state["item_locations"]["kitchen_key"] = "living_room"
    state["goals"]["alice"] = [_goal("open_kitchen", "Mở cửa bếp", "open", "kitchen_door")]
    unknown_fact_goal = _goal(
        "unheard_news",
        "Kể lại tin vừa nghe",
        "say",
        "user",
        trigger={"kind": "open", "target_id": "kitchen_door"},
    )
    unknown_fact_goal["action"]["fact_id"] = _HIDDEN_FACT
    state["goals"]["alice"].append(unknown_fact_goal)
    state["goals"]["bella"] = [
        _goal(
            "take_key",
            "Cất chìa khóa",
            "take",
            "kitchen_key",
            trigger={"kind": "open", "target_id": "kitchen_door"},
        )
    ]
    state["goals"]["celine"] = [
        _goal(
            "announce_arrival",
            "Chào khi đến phòng khách",
            "say",
            "user",
            trigger={"kind": "living_move", "target_id": "living_room"},
        ),
    ]
    state["knowledge"]["bella"][_HIDDEN_FACT] = {
        "source_id": "initial",
        "acquisition": "initial",
    }
    state["memories"]["mem_bella_private"] = {
        "content": f"Chào Alice: {_PRIVATE_MEMORY}",
        "fact_id": _HIDDEN_FACT,
        "witnesses": ["bella"],
        "retrieval_questions": ["Chào Alice có chuyện gì?"],
        "turn": 0,
        "importance": 0.9,
        "recall_strength": 1.0,
    }
    if sleeping_bella:
        state["actor_status"]["bella"] = "sleeping"
    return state


class _ObservedBackend(MockBackend):
    def __init__(self, *, reject_expression=False):
        super().__init__()
        self.cognition_contexts = []
        self.expression_contexts = []
        self.reject_expression = reject_expression

    async def cognize(self, context):
        self.cognition_contexts.append(deepcopy(context))
        actors = [actor for actor in context["actors"] if actor["npc_id"] == "alice"]
        return await super().cognize({**context, "actors": actors})

    async def express(self, context):
        self.expression_contexts.append(deepcopy(context))
        if self.reject_expression:
            return Result({"messages": []}, {})
        return await super().express(context)


async def _submit_turn(service, session, *, segments=None):
    claim = service.submit(
        session["id"],
        TurnRequest(
            client_request_id="mixed-turn",
            expected_state_version=0,
            branch_id=session["branch_id"],
            segments=[_SPEECH] if segments is None else segments,
        ),
    )
    await asyncio.gather(*service.tasks)
    return service.store.generation(session["id"], claim["id"])


@pytest.mark.parametrize("sleeping_bella", [False, True], ids=["witnessed", "asleep"])
def test_generalized_dialogue_commits_ordinary_and_autonomous_events(tmp_path, sleeping_bella):
    async def run():
        state = _mixed_state(sleeping_bella=sleeping_bella)
        path = tmp_path / "mixed-queue.sqlite3"
        store = Store(path)
        session = store.create_session("golden", state)
        sid, branch = session["id"], session["branch_id"]
        backend = _ObservedBackend()
        service = TurnService(store, backend, action_queue=ActionQueueConfig(generalized=True))
        done = await _submit_turn(service, session)
        assert done["status"] == "committed", done.get("error")
        assert done["api_calls"] == 2
        assert len(backend.cognition_contexts) == len(backend.expression_contexts) == 1

        events = store.list_events(sid, branch)
        said = next(event for event in events if event["kind"] == "say")
        speeches = [event for event in events if event["kind"] == "npc_say"]
        [reply] = [event for event in speeches if event["actor_id"] == "alice"]
        [arrival_reply] = [event for event in speeches if event["actor_id"] == "celine"]
        opened = next(event for event in events if event["kind"] == "open")
        living = next(
            event
            for event in events
            if event["kind"] == "living_move" and event["payload"]["target_id"] == "living_room"
        )
        takes = [event for event in events if event["kind"] == "take"]
        assert {event["turn"] for event in events} == {1}
        assert [event["world_clock"] for event in events] == sorted(
            event["world_clock"] for event in events
        )
        assert len({event["id"] for event in events}) == len(events)
        assert (said["actor_id"], reply["actor_id"], opened["actor_id"], living["actor_id"]) == (
            "user",
            "alice",
            "alice",
            "celine",
        )
        assert reply["payload"]["caused_by"] == said["id"]
        assert arrival_reply["payload"]["caused_by"] == living["id"]
        assert "celine" in living["witnesses"]
        assert "celine" not in said["witnesses"]
        assert ("bella" in opened["witnesses"]) is not sleeping_bella
        [offscreen] = [
            event
            for event in events
            if event["kind"] == "living_move" and event["payload"]["target_id"] == "hallway"
        ]
        assert offscreen["witnesses"] == ["celine"]
        with TestClient(create_app(path, mode="mock"), base_url="http://localhost") as client:
            response = client.get(f"/api/v1/sessions/{sid}/events", params={"branch_id": branch})
        assert response.status_code == 200
        player_event_ids = {event["id"] for event in response.json()["events"]}
        assert living["id"] in player_event_ids and offscreen["id"] not in player_event_ids

        current = store.session(sid)["state"]
        assert current["positions"]["celine"] == "living_room"
        assert current["doors"]["kitchen_door"] == "open"
        assert _HIDDEN_FACT not in current["knowledge"]["alice"]
        assert _HIDDEN_FACT not in current["knowledge"]["user"]
        assert _PRIVATE_MEMORY not in repr(backend.expression_contexts[0])
        assert _HIDDEN_FACT not in repr(backend.expression_contexts[0])
        assert _PRIVATE_MEMORY not in repr(store.session(sid)["messages"])
        if sleeping_bella:
            assert "bella" not in said["witnesses"] and "bella" not in reply["witnesses"]
            assert not takes
            assert current["item_locations"]["kitchen_key"] == "living_room"
        else:
            [taken] = takes
            assert taken["actor_id"] == "bella" and taken["payload"]["caused_by"] == opened["id"]
            assert "kitchen_key" in current["inventory"]["bella"]
        assert any(
            step["step_id"] == reply["id"] for step in backend.expression_contexts[0]["steps"]
        )

    asyncio.run(run())


def test_generalized_decision_never_receives_unwitnessed_living_event(tmp_path):
    class DecliningProvider:
        def __init__(self):
            self.requests = []

        async def evaluate(self, request):
            self.requests.append(request)
            [question] = request.questions
            assert question.kind == "noul"
            return DecisionResponse(
                provider="offline_fixture",
                answers={question.question_id: NoulAnswer(probability_yes=0.0)},
            )

    async def run():
        state = _mixed_state()
        state["goals"]["alice"] = state["goals"]["alice"][:1]
        state["goals"]["bella"] = []
        state["goals"]["celine"] = []
        store = Store(tmp_path / "private-living-seed.sqlite3")
        session = store.create_session("golden", state)
        sid, branch = session["id"], session["branch_id"]
        provider = DecliningProvider()
        service = TurnService(
            store,
            MockBackend(),
            action_queue=ActionQueueConfig(generalized=True),
            decision_provider=provider,
        )
        done = await _submit_turn(service, session, segments=[{"kind": "wait"}])
        assert done["status"] == "committed", done.get("error")
        events = {event["id"]: event for event in store.list_events(sid, branch)}
        [offscreen] = [
            event
            for event in events.values()
            if event["kind"] == "living_move" and event["payload"]["target_id"] == "hallway"
        ]
        assert offscreen["witnesses"] == ["celine"]
        assert provider.requests and {request.actor_id for request in provider.requests} == {
            "alice"
        }
        assert all(
            request.actor_id in events[request.state["source"]["id"]]["witnesses"]
            for request in provider.requests
        )
        assert store.session(sid)["state"]["doors"]["kitchen_door"] == "closed"

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["expression", "full"])
def test_generalized_expression_failure_rolls_back_entire_mixed_turn(tmp_path, mode):
    async def run():
        path = tmp_path / "mixed-rollback.sqlite3"
        store = Store(path)
        session = store.create_session("golden", _mixed_state())
        sid, root = session["id"], session["branch_id"]
        source = store.session(sid)
        config = ActionQueueConfig(generalized=True)
        rejected_writer = _ObservedBackend(reject_expression=True)
        service = TurnService(store, rejected_writer, action_queue=config)
        failed = await _submit_turn(service, session)
        assert (failed["status"], failed["error"], failed["api_calls"]) == (
            "failed",
            "writer_plan_mismatch",
            2,
        )
        assert len(rejected_writer.expression_contexts) == 1
        assert any(row["kind"] == "open" for row in failed["plan"]["expression"]["micro_turns"])
        assert store.list_events(sid, root) == []
        active = store.session(sid)
        assert (active["version"], active["branch_id"]) == (0, root)
        assert active["messages"] == source["messages"] and active["state"] == source["state"]

        store = Store(path)
        store.recover()
        backend = _ObservedBackend()
        service = TurnService(store, backend, action_queue=config)
        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id=f"retry-mixed-{mode}",
                expected_state_version=0,
                branch_id=root,
                mode=mode,
            ),
            retry_of=failed["id"],
        )
        await asyncio.gather(*service.tasks)
        completed = store.generation(sid, retry["id"])
        expected_cognition = int(mode == "full")
        assert completed["status"] == "committed", completed.get("error")
        assert completed["api_calls"] == 1 + expected_cognition
        assert len(backend.cognition_contexts) == expected_cognition
        assert len(backend.expression_contexts) == 1
        fork = completed["branch_id"]
        assert fork != root and completed["base_branch_id"] == root
        assert (completed["base_version"], completed["committed_version"]) == (0, 1)

        reopened = Store(path)
        assert reopened.snapshot_state(sid, root, 0) == source["state"]
        assert reopened.list_events(sid, root) == []
        result = reopened.session(sid)
        assert result["branch_id"] == fork
        assert result["state"]["doors"]["kitchen_door"] == "open"
        assert result["state"]["positions"]["celine"] == "living_room"
        assert "kitchen_key" in result["state"]["inventory"]["bella"]
        events = reopened.list_events(sid, fork)
        assert [event["kind"] for event in events].count("open") == 1
        assert [event["kind"] for event in events].count("take") == 1
        assert len([event for event in events if event["kind"].startswith("living_")]) >= 1
        if mode == "expression":
            assert (
                completed["plan"]["expression"]["micro_turns"]
                == (failed["plan"]["expression"]["micro_turns"])
            )

    asyncio.run(run())
