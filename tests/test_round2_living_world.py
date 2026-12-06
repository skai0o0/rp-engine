import asyncio
from copy import deepcopy

import pytest

from rp_engine.contracts import RetryRequest, TurnRequest
from rp_engine.decision import apply_dynamic_updates, arbitrate_speakers
from rp_engine.development import advance_development
from rp_engine.entities import validate_imported_entities
from rp_engine.lifecycle import SemanticEvent
from rp_engine.living import advance_narrative
from rp_engine.parser import parse_free_text
from rp_engine.service import MockBackend, TurnService
from rp_engine.store import Store
from rp_engine.world import (
    ProposalError,
    initial_state,
    mock_proposal,
    plan_turn,
    project_turn,
    validate_cognition,
)
from rp_engine.worlds import load_world, world_for_state


def _cafe():
    return initial_state("rainy_evening", "cafe_rain")


def test_attention_preserves_access_and_filters_distraction():
    state = initial_state()
    state["activity_tasks"]["alice"].update(priority=1.0, interruptible=False)
    projected, context = project_turn(state, [{"kind": "say", "text": "Một lời thì thầm", "volume": "whisper"}])
    assert not context["actors"]
    assert projected["attention"]["alice"]["primary_focus"] == "act_alice_init"
    projected, context = project_turn(state, [{"kind": "say", "text": "Alice ơi", "target": "alice", "volume": "whisper"}])
    assert [actor["npc_id"] for actor in context["actors"]] == ["alice"]
    assert projected["attention"]["alice"]["primary_focus"] == "e1.1"
    assert projected["attention"]["bella"]["engagement"] == 0
    assert projected["activity_tasks"]["alice"]["status"] == "running"


def test_narrative_opportunity_waits_for_player_and_releases_once():
    original = _cafe()
    original["clock_seconds"] = 62039
    projected, _ = project_turn(original, [{"kind": "wait"}])
    assert not projected["narrative"]["opened"]
    state, _ = plan_turn(projected, {}, {"candidates": []})
    projected, context = project_turn(state, [{"kind": "move", "target": "window_table"}])
    assert not context["actors"]
    assert "rain_window" in projected["narrative"]["opened"]
    assert projected["_turn"]["commit_events"][-1]["kind"] == "narrative_opportunity"
    assert "Mưa rào" in projected["_turn"]["transcript"][-1]["text"]
    assert projected["emotions"] == state["emotions"]
    assert projected["relationships"] == state["relationships"]
    assert projected["goals"] == state["goals"]
    assert advance_narrative(world_for_state(projected), projected, 62039, []) is None


def test_development_has_independent_timescales():
    world = load_world("house")
    before = initial_state()
    state = deepcopy(before)
    actor = state["character_development"]["alice"]
    identity = deepcopy(actor["identity"])
    start = state["clock_seconds"]
    apply_dynamic_updates(world, state, "alice", {
        "emotion_deltas": [{"metric": "trust", "delta": 0.2}],
        "belief_proposals": [{"proposition": "Có khách ghé thăm", "confidence": 0.6}],
        "evidence_ids": ["e1.1"],
    }, is_preset=False)
    assert state["relationships"]["alice"]["trust"] != before["relationships"]["alice"]["trust"]
    assert state["beliefs"]["alice"] != before["beliefs"]["alice"]
    relationships, beliefs = deepcopy(state["relationships"]), deepcopy(state["beliefs"])
    for index in range(1, 241):
        state["clock_seconds"] = start + index * 360
        state["turn"] = index
        event = SemanticEvent(
            id=f"s{index}.1", turn=index, world_clock=state["clock_seconds"],
            actor_id="alice", kind="npc_say", location="living_room",
            payload={"intent": "reassure"}, witnesses=["user", "alice"],
        )
        state["emotions"]["alice"]["anger"] = 0.9 if index == 1 else 0.1
        advance_development(world, state, (event,))
        if index == 1:
            assert actor["impulses"]["withdraw"] == 0.9
            assert actor["habits"] == {}
        elif index == 3:
            assert actor["impulses"]["withdraw"] < 0.9
            assert actor["habits"] == {"reassure": 0.05}
            assert actor["traits"] == before["character_development"]["alice"]["traits"]
    assert actor["traits"]["empathy"] > before["character_development"]["alice"]["traits"]["empathy"]
    assert actor["traits"]["empathy"] <= before["character_development"]["alice"]["traits"]["empathy"] + 0.1
    assert actor["identity"] == identity
    assert state["relationships"] == relationships
    assert state["beliefs"] == beliefs


@pytest.mark.parametrize("adjustment", [
    {"habits": {"reassure": 0.8}},
    {"traits": {"empathy": 0.95}},
    {"impulses": {"engage": 1.0, "withdraw": 0.0}},
])
def test_development_changes_free_play_speaker_admission(adjustment):
    world, state = load_world("house"), initial_state()
    selected = [("alice", {"intent": "reassure", "is_preset": False, "directly_addressed": False}, {})]
    _, base_trace = arbitrate_speakers(world, deepcopy(state), selected, actor_memory_ids={})
    developed = deepcopy(state)
    developed["character_development"]["alice"].update(adjustment)
    _, changed_trace = arbitrate_speakers(world, deepcopy(developed), selected, actor_memory_ids={})
    base_score = base_trace[0]["speaker_score"]
    changed_score = changed_trace[0]["speaker_score"]
    assert changed_score > base_score
    threshold = (changed_score + base_score) / 2
    assert not arbitrate_speakers(world, state, selected, actor_memory_ids={}, bystander_threshold=threshold)[0]
    assert arbitrate_speakers(world, developed, selected, actor_memory_ids={}, bystander_threshold=threshold)[0]


def test_entity_proposals_grounded_and_graph_local():
    state = _cafe()
    world = world_for_state(state)
    segments = parse_free_text("*Tôi đi ra sân nhỏ*", world, state)
    projected, context = project_turn(state, segments)
    proposal = mock_proposal(context)
    for patch in (
        {"connected_to": ["counter", "back_storage"]},
        {"name": "Kho sau"},
        {"parent": "back_storage"},
        {"request_id": "e1.2"},
    ):
        altered = deepcopy(proposal)
        altered["entity_proposals"][0].update(patch)
        with pytest.raises(ProposalError):
            validate_cognition(projected, altered)
    committed, expression = plan_turn(projected, context, proposal)
    (entity_id,) = committed["entity_registry"]
    assert expression["commit_events"][-1]["payload"]["caused_by"] == "e1.1"
    assert entity_id not in world_for_state(state)["locations"]
    assert entity_id in world_for_state(committed)["locations"]
    validate_imported_entities(world, committed)
    segments = parse_free_text("*Tôi đi ra sân nhỏ*", world_for_state(committed), committed)
    projected, _ = project_turn(committed, segments)
    assert projected["positions"]["user"] == entity_id


def test_entity_commit_full_retry_restart_and_branch(tmp_path):
    db = tmp_path / "entities.db"
    store = Store(db)
    root = store.create_session("rainy_evening", _cafe())
    service = TurnService(store, MockBackend())
    sid, original_branch = root["id"], root["branch_id"]

    async def play():
        first = service.submit(sid, TurnRequest(
            client_request_id="discover", branch_id=original_branch, expected_state_version=0,
            segments=[{"kind": "discover_entity", "entity_type": "object", "text": "Sổ khách"}],
        ))
        await asyncio.gather(*service.tasks)
        assert store.generation(sid, first["id"])["api_calls"] == 1
        first_snapshot = store.session(sid)
        retry = service.submit(sid, RetryRequest(
            client_request_id="retry", branch_id=original_branch, expected_state_version=1, mode="full",
        ), retry_of=first["id"])
        await asyncio.gather(*service.tasks)
        result = store.generation(sid, retry["id"])
        assert result["status"] == "committed" and result["api_calls"] == 1
        return first_snapshot

    first_snapshot = asyncio.run(play())
    resumed = Store(db).session(sid)
    assert resumed["branch_id"] != original_branch
    assert resumed["state"]["entity_registry"] == first_snapshot["state"]["entity_registry"]
    assert resumed["state"]["item_locations"] == first_snapshot["state"]["item_locations"]
    assert "entity_registry" not in store.snapshot_state(sid, original_branch, 0)
