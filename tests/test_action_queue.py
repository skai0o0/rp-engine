import asyncio

import pytest

from rp_engine.action_queue import ActionQueueConfig
from rp_engine.contracts import RetryRequest, TurnRequest
from rp_engine.decision_provider import ChoiceAnswer, DecisionResponse, NoulAnswer, ScoreAnswer
from rp_engine.service import MockBackend, Result, TurnService
from rp_engine.store import Store
from rp_engine.world import initial_state


def _goal(goal_id, text, kind, target_id, *, trigger=None, **action_fields):
    goal = {
        "id": goal_id,
        "text": text,
        "priority": 0.8,
        "status": "active",
        "action": {"kind": kind, "target_id": target_id, **action_fields},
    }
    if trigger is not None:
        goal["trigger"] = trigger
    return goal


def _kitchen_queue_state():
    state = initial_state("golden")
    state["positions"]["bella"] = "living_room"
    state["item_locations"]["kitchen_key"] = "living_room"
    state["goals"]["alice"] = [
        _goal("open_kitchen", "Mở cửa bếp", "open", "kitchen_door"),
        _goal(
            "acknowledge_key",
            "Báo lại với Bella",
            "say",
            "bella",
            trigger={"kind": "take", "target_id": "kitchen_key"},
            fact_id="birthday_missed",
        ),
    ]
    state["goals"]["bella"] = [
        _goal(
            "collect_key",
            "Cất chìa khóa",
            "take",
            "kitchen_key",
            trigger={"kind": "open", "target_id": "kitchen_door"},
        ),
    ]
    return state


async def _submit_wait(service, session):
    claim = service.submit(
        session["id"],
        TurnRequest(
            client_request_id="wait-for-npcs",
            expected_state_version=0,
            branch_id=session["branch_id"],
            segments=[{"kind": "wait"}],
        ),
    )
    await asyncio.gather(*service.tasks)
    return service.store.generation(session["id"], claim["id"])


def _npc_events(events):
    return [event for event in events if event["actor_id"] in {"alice", "bella", "celine"}]


@pytest.mark.parametrize("change", ["none", "cannot_perceive", "inactive_goal", "locked_door"])
def test_queue_wait_links_actions_to_actual_witnessed_predecessors(tmp_path, change):
    async def run():
        state = _kitchen_queue_state()
        if change == "cannot_perceive":
            state["actor_status"]["bella"] = "sleeping"
        elif change == "inactive_goal":
            state["goals"]["bella"][0]["status"] = "completed"
        elif change == "locked_door":
            state["doors"]["kitchen_door"] = "locked"
        store = Store(tmp_path / "action-queue.sqlite3")
        session = store.create_session("golden", state)
        service = TurnService(store, MockBackend(), action_queue=ActionQueueConfig())
        done = await _submit_wait(service, session)
        assert done["status"] == "committed" and done["api_calls"] <= 2
        events = store.list_events(session["id"], session["branch_id"])
        assert (events[0]["kind"], events[0]["actor_id"]) == ("wait", "user")
        committed = store.session(session["id"])["state"]
        npc_events = _npc_events(events)

        if change == "locked_door":
            assert not npc_events
            assert committed["doors"]["kitchen_door"] == "locked"
        else:
            opened = npc_events[0]
            assert (opened["kind"], opened["actor_id"]) == ("open", "alice")
            assert opened["payload"]["caused_by"] == events[0]["id"]
            assert committed["doors"]["kitchen_door"] == "open"
            assert ("bella" in opened["witnesses"]) == (change != "cannot_perceive")

        if change != "none":
            assert len(npc_events) <= 1
            assert committed["item_locations"]["kitchen_key"] == "living_room"
            return

        opened, taken, spoken = npc_events
        assert [(taken["kind"], taken["actor_id"]), (spoken["kind"], spoken["actor_id"])] == [
            ("take", "bella"),
            ("npc_say", "alice"),
        ]
        assert taken["payload"]["caused_by"] == opened["id"]
        assert spoken["payload"]["caused_by"] == taken["id"]
        assert "alice" in taken["witnesses"]
        assert {event["turn"] for event in events} == {1}
        assert len({event["id"] for event in events}) == len(events)
        assert [event["world_clock"] for event in events] == sorted(
            event["world_clock"] for event in events
        )
        assert "kitchen_key" in committed["inventory"]["bella"]
        micro_turns = done["plan"]["expression"]["micro_turns"]
        assert [row["id"] for row in micro_turns] == [event["id"] for event in npc_events]

    asyncio.run(run())


@pytest.mark.parametrize("case", ["cap", "conflict", "unknown_fact"])
def test_queue_stops_or_revalidates_before_uncommitted_actions(tmp_path, case):
    async def run():
        state = _kitchen_queue_state()
        config = ActionQueueConfig()
        if case == "cap":
            config = ActionQueueConfig(max_micro_turns=1)
        elif case == "conflict":
            state["positions"]["celine"] = "living_room"
            state["goals"]["celine"] = [
                _goal(
                    "competing_take",
                    "Cất cùng chìa khóa",
                    "take",
                    "kitchen_key",
                    trigger={"kind": "open", "target_id": "kitchen_door"},
                )
            ]
            state["goals"]["celine"][0]["priority"] = 0.1
        elif case == "unknown_fact":
            assert "mother_hospitalized" not in state["knowledge"]["alice"]
            state["goals"]["alice"][1]["action"]["fact_id"] = "mother_hospitalized"

        store = Store(tmp_path / "queue-validation.sqlite3")
        session = store.create_session("golden", state)
        service = TurnService(store, MockBackend(), action_queue=config)
        done = await _submit_wait(service, session)
        assert done["status"] == "committed" and done["api_calls"] <= 2
        events = _npc_events(store.list_events(session["id"], session["branch_id"]))
        trace = done["plan"]["expression"]["action_queue"]
        committed = store.session(session["id"])["state"]
        assert committed["doors"]["kitchen_door"] == "open"
        if case == "cap":
            assert trace["stop_reason"] == "micro_turn_limit"
            assert [event["kind"] for event in events] == ["open"]
            assert committed["item_locations"]["kitchen_key"] == "living_room"
        elif case == "conflict":
            assert [e["actor_id"] for e in events if e["kind"] == "take"] == ["bella"]
            assert any(
                row["actor_id"] == "celine"
                and row["goal_id"] == "competing_take"
                and row["reason"] == "ineligible"
                for row in trace["skipped"]
            )
            assert "kitchen_key" in committed["inventory"]["bella"]
            assert "kitchen_key" not in committed["inventory"].get("celine", [])
        else:
            assert [event["kind"] for event in events] == ["open", "take"]
            assert "mother_hospitalized" not in committed["knowledge"]["bella"]
            assert not done["plan"]["expression"]["steps"]

    asyncio.run(run())


def test_queue_provider_sees_only_actor_scope_in_successive_batches(tmp_path):
    class RecordedDecisionProvider:
        def __init__(self):
            self.requests = []

        async def evaluate(self, request):
            self.requests.append(request)
            chance, urgency = request.questions
            assert [question.kind for question in request.questions] == ["noul", "score"]
            assert len(request.state["eligible_actions"]) == 1
            return DecisionResponse(
                provider="contract_fixture",
                answers={
                    chance.question_id: NoulAnswer(probability_yes=0.9),
                    urgency.question_id: ScoreAnswer(
                        probabilities={"low": 0.1, "medium": 0.2, "high": 0.7}
                    ),
                },
            )

    async def run():
        state = _kitchen_queue_state()
        state["knowledge"]["bella"]["mother_hospitalized"] = {
            "source_id": "initial",
            "acquisition": "initial",
        }
        store = Store(tmp_path / "queue-provider.sqlite3")
        session = store.create_session("golden", state)
        provider = RecordedDecisionProvider()
        service = TurnService(
            store, MockBackend(), action_queue=ActionQueueConfig(), decision_provider=provider
        )
        done = await _submit_wait(service, session)
        assert done["status"] == "committed" and done["api_calls"] <= 2
        wait, opened, taken, spoken = store.list_events(session["id"], session["branch_id"])
        requests = provider.requests
        assert [(request.actor_id, request.revision) for request in requests] == [
            ("alice", 0),
            ("bella", 1),
            ("alice", 2),
        ]
        assert [request.state["eligible_actions"][0]["id"] for request in requests] == [
            "open_kitchen",
            "collect_key",
            "acknowledge_key",
        ]
        for request, event, source in zip(requests, (opened, taken, spoken), (wait, opened, taken)):
            assert request.state["source"] == {
                "id": source["id"],
                "kind": source["kind"],
                "target_id": source["payload"].get("target_id"),
                "outcome": "ok",
            }
            assert event["payload"]["caused_by"] == source["id"]
        assert "mother_hospitalized" in requests[1].state["known_fact_ids"]
        assert all("mother_hospitalized" not in requests[i].model_dump_json() for i in (0, 2))
        metrics = done["metrics"]["decision_provider"]
        assert metrics["requests"] == metrics["sequential_rounds"] == len(requests) == 3
        assert [row["status"] for row in metrics["batches"]] == ["ok"] * len(requests)

    asyncio.run(run())


def test_queue_uses_categorical_choice_when_multiple_actions_are_eligible(tmp_path):
    class Provider:
        async def evaluate(self, request):
            chance, action, urgency = request.questions
            assert {option.id for option in action.options} == {"open_kitchen", "greet"}
            return DecisionResponse(answers={
                chance.question_id: NoulAnswer(probability_yes=0.95),
                action.question_id: ChoiceAnswer(
                    selected_id="greet", probabilities={"open_kitchen": 0.1, "greet": 0.9}
                ),
                urgency.question_id: ScoreAnswer(value=0.0),
            })

    async def run():
        state = _kitchen_queue_state()
        state["goals"]["alice"].append(_goal("greet", "Chào Bella", "say", "bella"))
        store = Store(tmp_path / "queue-choice.sqlite3")
        session = store.create_session("golden", state)
        service = TurnService(
            store, MockBackend(), action_queue=ActionQueueConfig(), decision_provider=Provider()
        )
        generation = await _submit_wait(service, session)
        assert generation["status"] == "committed", generation.get("error")
        events = store.list_events(session["id"], session["branch_id"])
        assert [event["kind"] for event in events] == ["wait", "npc_say"]
        assert generation["metrics"]["decision_provider"]["requests"] == 1

    asyncio.run(run())


def test_queue_raised_cap_can_commit_nine_causally_ordered_speeches(tmp_path):
    async def run():
        state = _kitchen_queue_state()
        state["goals"]["alice"] = [_goal("hello", "Chào Bella", "say", "bella")]
        state["goals"]["bella"] = []
        for index in range(4):
            for actor, target in (("alice", "bella"), ("bella", "alice")):
                state["goals"][actor].append(
                    _goal(
                        f"reply_{index}",
                        "Đáp lời",
                        "say",
                        target,
                        trigger={"kind": "npc_say", "target_id": actor},
                    )
                )
        store = Store(tmp_path / "queue-nine-speeches.sqlite3")
        session = store.create_session("golden", state)
        service = TurnService(
            store, MockBackend(), action_queue=ActionQueueConfig(max_micro_turns=9)
        )
        done = await _submit_wait(service, session)
        assert done["status"] == "committed" and done["api_calls"] <= 2
        wait, *speeches = store.list_events(session["id"], session["branch_id"])
        assert wait["kind"] == "wait"
        assert [event["kind"] for event in speeches] == ["npc_say"] * 9
        assert [event["actor_id"] for event in speeches] == ["alice", "bella"] * 4 + ["alice"]
        assert [event["payload"]["caused_by"] for event in speeches] == [
            wait["id"],
            *(event["id"] for event in speeches[:-1]),
        ]
        rows = store.session(session["id"])["messages"]
        assert [row["event_id"] for row in rows if row["kind"] == "npc"] == [
            event["id"] for event in speeches
        ]

    asyncio.run(run())


@pytest.mark.parametrize("leak_early", [False, True])
def test_queue_writer_validates_fact_knowledge_at_each_speech_step(tmp_path, leak_early):
    class OrderedWriter(MockBackend):
        async def express(self, context):
            assert [step["speaker_id"] for step in context["steps"]] == ["alice", "bella"]
            result = await super().express(context)
            if leak_early:
                result.payload["messages"][0]["text"] = "Mẹ cậu phải nhập viện đột xuất."
            return result

    async def run():
        state = _kitchen_queue_state()
        fact_id = "mother_hospitalized"
        state["knowledge"]["bella"][fact_id] = {"source_id": "initial", "acquisition": "initial"}
        state["goals"]["alice"] = [_goal("hello", "Chào Bella", "say", "bella")]
        state["goals"]["bella"] = [
            _goal(
                "explain",
                "Báo lại điều đã nghe",
                "say",
                "alice",
                fact_id=fact_id,
                trigger={"kind": "npc_say", "target_id": "bella"},
            ),
        ]
        store = Store(tmp_path / "queue-forward-acl.sqlite3")
        session = store.create_session("golden", state)
        sid, branch_id = session["id"], session["branch_id"]
        service = TurnService(store, OrderedWriter(), action_queue=ActionQueueConfig())
        done = await _submit_wait(service, session)
        assert done["api_calls"] <= 2
        current = store.session(sid)

        if leak_early:
            assert done["status"] == "failed" and done["error"] == "unpermitted_fact_leak"
            assert store.list_events(sid, branch_id) == []
            assert current["version"] == 0
            assert fact_id not in current["state"]["knowledge"]["alice"]
        else:
            assert done["status"] == "committed"
            earlier, later = _npc_events(store.list_events(sid, branch_id))
            assert earlier["actor_id"] == "alice" and later["actor_id"] == "bella"
            assert later["payload"]["caused_by"] == earlier["id"]
            assert current["state"]["knowledge"]["alice"][fact_id]["source_id"] == later["id"]

    asyncio.run(run())


def test_queue_expression_failure_rolls_back_before_full_retry(tmp_path):
    class RejectWriter(MockBackend):
        async def express(self, context):
            assert context["steps"]
            return Result({"messages": []}, {})

    async def run():
        path = tmp_path / "queue-rollback.sqlite3"
        store = Store(path)
        session = store.create_session("golden", _kitchen_queue_state())
        sid, root = session["id"], session["branch_id"]
        base = store.session(sid)["state"]
        service = TurnService(store, RejectWriter(), action_queue=ActionQueueConfig())
        failed = await _submit_wait(service, session)
        assert failed["status"] == "failed" and failed["api_calls"] <= 2
        assert failed["error"] == "writer_plan_mismatch"
        assert store.list_events(sid, root) == []
        assert store.session(sid)["branch_id"] == root and store.session(sid)["version"] == 0
        assert store.session(sid)["state"] == base

        store = Store(path)
        store.recover()
        service = TurnService(store, MockBackend(), action_queue=ActionQueueConfig())
        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id="replay-npc-chain",
                expected_state_version=0,
                branch_id=root,
                mode="full",
            ),
            retry_of=failed["id"],
        )
        await asyncio.gather(*service.tasks)
        done = store.generation(sid, retry["id"])
        assert done["status"] == "committed" and done["api_calls"] <= 2
        fork = done["branch_id"]
        assert fork != root and done["base_branch_id"] == root and done["base_version"] == 0
        assert done["committed_version"] == 1
        reopened = Store(path)
        assert reopened.session(sid)["branch_id"] == fork
        assert reopened.snapshot_state(sid, root, 0) == base
        assert reopened.list_events(sid, root) == []
        assert [event["kind"] for event in _npc_events(reopened.list_events(sid, fork))] == [
            "open",
            "take",
            "npc_say",
        ]
        assert "kitchen_key" in reopened.session(sid)["state"]["inventory"]["bella"]

    asyncio.run(run())


def test_queue_decision_retry_reloads_config_after_expression_retry(tmp_path):
    async def run():
        path = tmp_path / "queue-retry-checkpoint.sqlite3"
        store = Store(path)
        state = initial_state("golden")
        state["goals"]["alice"] = [_goal("open_kitchen", "Mở cửa bếp", "open", "kitchen_door")]
        sid = store.create_session("golden", state)["id"]
        root = store.session(sid)["branch_id"]
        service = TurnService(
            store, MockBackend(), action_queue=ActionQueueConfig(seed_kinds=("wait",))
        )
        first = await _submit_wait(service, {"id": sid, "branch_id": root})
        assert first["status"] == "committed"
        original_events = store.list_events(sid, root)
        rewrite = service.submit(
            sid,
            RetryRequest(
                client_request_id="expression-retry",
                branch_id=root,
                expected_state_version=1,
                mode="expression",
            ),
            retry_of=first["id"],
        )
        await asyncio.gather(*service.tasks)
        second = store.generation(sid, rewrite["id"])
        assert second["status"] == "committed"
        await service.close()

        reopened = Store(path)
        service = TurnService(reopened, MockBackend())
        replan = service.submit(
            sid,
            RetryRequest(
                client_request_id="decision-retry",
                branch_id=second["branch_id"],
                expected_state_version=1,
                mode="decision",
            ),
            retry_of=second["id"],
        )
        await asyncio.gather(*service.tasks)
        done = reopened.generation(sid, replan["id"])
        assert done["status"] == "committed"
        assert done["branch_id"] not in {root, second["branch_id"]}
        events = reopened.list_events(sid, done["branch_id"])
        assert [event["kind"] for event in events] == ["wait", "open"]
        assert events[1]["payload"]["caused_by"] == events[0]["id"]
        assert reopened.list_events(sid, root) == original_events
        await service.close()

    asyncio.run(run())
