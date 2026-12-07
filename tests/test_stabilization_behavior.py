import asyncio
from copy import deepcopy

import pytest

from rp_engine.action_queue import ActionQueueConfig
from rp_engine.contracts import TurnRequest
from rp_engine.decision_provider import ChoiceAnswer, DecisionResponse, NoulAnswer, ScoreAnswer
from rp_engine.service import MockBackend, TurnService
from rp_engine.store import Store
from rp_engine.world import initial_state


def _goal(goal_id, kind, target, *, trigger=None, **data):
    goal = {
        "id": goal_id,
        "text": goal_id,
        "priority": 0.8,
        "status": "active",
        "action": {"kind": kind, "target_id": target, **data},
    }
    if trigger is not None:
        goal["trigger"] = trigger
    return goal


def _choice_state():
    state = initial_state("golden")
    state["item_locations"]["kitchen_key"] = "living_room"
    state["goals"]["alice"] = [
        _goal("open_door", "open", "kitchen_door"),
        _goal("take_key", "take", "kitchen_key"),
    ]
    return state


class _RecordedProvider:
    def __init__(self, *, probabilities=None, chance=0.9, urgency=0.0, threshold=None):
        self.probabilities = probabilities
        self.chance = chance
        self.urgency = urgency
        self.threshold = threshold
        self.requests = []

    async def evaluate(self, request):
        self.requests.append(request.model_dump(mode="json"))
        answers = {}
        for question in request.questions:
            if question.kind == "noul":
                chance = self.chance if self.threshold is None else self.threshold(request.state)
                answers[question.question_id] = NoulAnswer(probability_yes=chance)
            elif question.kind == "choice":
                assert set(self.probabilities) == {option.id for option in question.options}
                answers[question.question_id] = ChoiceAnswer(probabilities=self.probabilities)
            else:
                assert question.kind == "score"
                answers[question.question_id] = ScoreAnswer(value=self.urgency)
        return DecisionResponse(provider="offline_fixture", answers=answers)


class _ObserveWriter(MockBackend):
    def __init__(self):
        super().__init__()
        self.writer_inputs = []
        self.cognition_inputs = []

    async def cognize(self, context):
        self.cognition_inputs.append(deepcopy(context))
        return await super().cognize(context)

    async def express(self, context):
        self.writer_inputs.append(deepcopy(context))
        return await super().express(context)


async def _play(path, state, config, *, provider=None, backend=None, raw_text=None):
    store = Store(path)
    session = store.create_session("golden", state)
    sid, branch = session["id"], session["branch_id"]
    service = TurnService(
        store, backend or MockBackend(), action_queue=config, decision_provider=provider
    )
    turn_input = {"segments": [{"kind": "wait"}]} if raw_text is None else {"raw_text": raw_text}
    pending = service.submit(
        sid,
        TurnRequest(
            client_request_id="stabilization-qa",
            expected_state_version=0,
            branch_id=branch,
            **turn_input,
        ),
    )
    await asyncio.gather(*service.tasks)
    done = store.generation(sid, pending["id"])
    assert done["status"] == "committed", done.get("error")
    assert done["api_calls"] <= 2
    return done, store.session(sid), store.list_events(sid, branch)


def _actions(events, actor="alice"):
    return [event for event in events if event["actor_id"] == actor]


def test_only_categorical_distribution_changes_the_committed_action(tmp_path):
    async def run():
        traces = []
        base = _choice_state()
        for selected, other in (("open_door", "take_key"), ("take_key", "open_door")):
            provider = _RecordedProvider(probabilities={selected: 0.9, other: 0.1})
            done, session, events = await _play(
                tmp_path / f"{selected}.sqlite3",
                deepcopy(base),
                ActionQueueConfig(generalized=True),
                provider=provider,
            )
            decision = next(
                trace
                for trace in done["metrics"]["decision_provider"]["batches"]
                if "action" in trace["response"]["answers"]
            )
            traces.append(
                next(
                    request
                    for request in provider.requests
                    if any(q["question_id"] == "action" for q in request["questions"])
                )
            )
            assert decision["selection_source"] == "decision_probability"
            assert decision["fallback_used"] is False
            assert decision["response"]["answers"]["action"]["probabilities"] == {
                selected: 0.9,
                other: 0.1,
            }
            [action] = [event for event in _actions(events) if event["kind"] in {"open", "take"}]
            assert action["payload"]["caused_by"] == events[0]["id"]
            state = session["state"]
            if selected == "open_door":
                assert action["kind"] == "open" and state["doors"]["kitchen_door"] == "open"
                assert state["item_locations"]["kitchen_key"] == "living_room"
            else:
                assert action["kind"] == "take" and state["doors"]["kitchen_door"] == "closed"
                assert "kitchen_key" in state["inventory"]["alice"]
        assert traces[0] == traces[1]

    asyncio.run(run())


def test_ordinal_value_is_traced_and_noul_remains_the_gate(tmp_path):
    async def run():
        base = _choice_state()
        requests = []
        for case, urgency, chance, acts in (
            ("low", 0.0, 0.9, True),
            ("high", 2.0, 0.9, True),
            ("decline", 2.0, 0.2, False),
        ):
            provider = _RecordedProvider(
                probabilities={"open_door": 0.9, "take_key": 0.1}, urgency=urgency, chance=chance
            )
            done, session, events = await _play(
                tmp_path / f"{case}.sqlite3",
                deepcopy(base),
                ActionQueueConfig(),
                provider=provider,
            )
            [trace] = done["metrics"]["decision_provider"]["batches"]
            requests.extend(provider.requests)
            assert trace["response"]["answers"]["urgency"]["value"] == urgency
            assert trace["response"]["answers"]["act"]["probability_yes"] == chance
            assert [event["kind"] for event in _actions(events)] == (["open"] if acts else [])
            assert session["state"]["doors"]["kitchen_door"] == ("open" if acts else "closed")
        assert requests[0] == requests[1] == requests[2]

    asyncio.run(run())


@pytest.mark.parametrize("performed", [False, True], ids=["imagined", "performed"])
def test_vietnamese_input_keeps_performed_imagined_and_private_parts_distinct(tmp_path, performed):
    async def run():
        marker = "hộp ngọc tím chỉ mình biết"
        action = "*mở cửa bếp*" if performed else "[imagined:tôi mở cửa bếp]"
        greeting = "Alice ơi, chào cậu!"
        backend = _ObserveWriter()
        done, session, events = await _play(
            tmp_path / "vietnamese-input.sqlite3",
            initial_state("golden"),
            ActionQueueConfig(generalized=True),
            backend=backend,
            raw_text=f"({marker}) {action} “{greeting}”",
        )
        [say] = [event for event in events if event["kind"] == "say"]
        assert say["payload"]["target"] == "alice"
        assert say["payload"]["modality"] == "performed"
        assert set(say["witnesses"]) == {"alice", "user"}
        [reply] = [event for event in _actions(events) if event["kind"] == "npc_say"]
        assert reply["payload"]["caused_by"] == say["id"]
        assert session["state"]["doors"]["kitchen_door"] == ("open" if performed else "closed")
        opens = [event for event in events if event["kind"] == "open"]
        assert len(opens) == int(performed)
        if performed:
            assert opens[0]["payload"]["modality"] == "performed"
        else:
            assert any(msg["text"] == "tôi mở cửa bếp" for msg in session["messages"])
        outputs = (done, session, events, backend.cognition_inputs, backend.writer_inputs)
        assert marker not in repr(outputs)
        assert any(
            message["kind"] == "user" and message["text"] == greeting
            for message in session["messages"]
        )

    asyncio.run(run())


def test_directed_queue_speech_uses_pair_specific_vietnamese_pronouns(tmp_path):
    async def run():
        base = initial_state("golden")
        base["positions"]["bella"] = "living_room"
        for target, terms in (("bella", ("em", "chị")), ("user", ("tớ", "cậu"))):
            state = deepcopy(base)
            state["goals"]["alice"] = [_goal("greet", "say", target)]
            backend = _ObserveWriter()
            _, session, events = await _play(
                tmp_path / f"address-{target}.sqlite3",
                state,
                ActionQueueConfig(),
                backend=backend,
            )
            [reply] = _actions(events)
            [context] = backend.writer_inputs
            [step] = context["steps"]
            assert step["pronouns"] == {
                "target_id": target,
                "self_term": terms[0],
                "other_term": terms[1],
            }
            assert reply["payload"]["target_id"] == target and target in reply["witnesses"]
            assert any(
                message["speaker_id"] == "alice"
                and message["kind"] == "npc"
                and message["text"] == f"Ừ, {terms[0]} nghe rồi."
                for message in session["messages"]
            )

    asyncio.run(run())


@pytest.mark.parametrize("field", ["personality", "needs"])
def test_single_actor_state_change_reaches_decision_fixture(tmp_path, field):
    """The fixture exercises routing and policy only; no model sensitivity is inferred."""

    async def run():
        base = _choice_state()
        base["goals"]["alice"] = base["goals"]["alice"][:1]
        if field == "personality":
            key = "autonomy"
            base["character_development"]["alice"]["traits"][key] = 0.1
        else:
            key = "fatigue"
            base["needs"]["alice"][key] = 0.1
        changed = deepcopy(base)
        if field == "personality":
            changed["character_development"]["alice"]["traits"][key] = 0.9
        else:
            changed["needs"]["alice"][key] = 0.9
        requests = []
        for label, state in (("low", base), ("high", changed)):
            provider = _RecordedProvider(
                threshold=lambda context: 0.9 if context[field][key] >= 0.5 else 0.1
            )
            _, session, events = await _play(
                tmp_path / f"{label}.sqlite3",
                state,
                ActionQueueConfig(),
                provider=provider,
            )
            requests.extend(provider.requests)
            assert session["state"]["doors"]["kitchen_door"] == (
                "open" if label == "high" else "closed"
            )
            assert [event["kind"] for event in _actions(events)] == (
                ["open"] if label == "high" else []
            )
        low, high = requests
        assert low["state"][field][key] == 0.1 and high["state"][field][key] == 0.9
        high["state"][field][key] = low["state"][field][key]
        assert low == high

    asyncio.run(run())


def test_belief_relay_preserves_provenance_and_caps_feedback(tmp_path):
    async def run():
        claim = "Có người để quên một bó hoa ở cửa."
        state = initial_state("golden")
        state["positions"]["bella"] = "living_room"
        state["beliefs"]["alice"] = [
            {
                "id": "hearsay",
                "proposition": claim,
                "source": "earlier_testimony",
                "source_chain": ["user"],
                "truth_status": "unverified",
                "confidence": 0.6,
                "evidence_ids": ["older-event"],
            }
        ]
        state["beliefs"]["bella"] = []
        state["goals"]["alice"] = [
            _goal("tell_bella", "say", "bella", belief_id="hearsay"),
            _goal(
                "loop",
                "say",
                "bella",
                belief_id="hearsay",
                trigger={"kind": "npc_say", "target_id": "alice"},
            ),
        ]
        state["goals"]["bella"] = [
            _goal(
                "retell_alice",
                "say",
                "alice",
                belief_id="b_t1_1",
                trigger={"kind": "npc_say", "target_id": "bella"},
            ),
        ]
        done, session, events = await _play(
            tmp_path / "belief-relay.sqlite3",
            deepcopy(state),
            ActionQueueConfig(max_micro_turns=2),
        )
        wait, first, returned = events
        assert [event["kind"] for event in events] == ["wait", "npc_say", "npc_say"]
        assert (first["actor_id"], returned["actor_id"]) == ("alice", "bella")
        assert first["payload"]["caused_by"] == wait["id"]
        assert returned["payload"]["caused_by"] == first["id"]
        assert first["payload"]["claim"] == returned["payload"]["claim"] == claim
        trace = done["plan"]["expression"]["action_queue"]
        assert trace["stop_reason"] == "micro_turn_limit" and trace["pending"] == 1
        committed = session["state"]
        [belief] = committed["beliefs"]["bella"]
        assert belief["proposition"] == claim and belief["truth_status"] == "unverified"
        assert belief["source"] == first["id"] and belief["evidence_ids"] == [first["id"]]
        assert belief["source_chain"] == ["user", "alice"]
        assert committed["beliefs"]["alice"] == state["beliefs"]["alice"]
        assert committed["beliefs"]["celine"] == state["beliefs"]["celine"]
        assert committed["facts"] == state["facts"]
        assert committed["goals"]["alice"][1]["status"] == "active"

    asyncio.run(run())
