from copy import deepcopy

import pytest

from rp_engine.service import public_inspector
from rp_engine.world import initial_state


def test_failed_attempt_projects_only_debug_queue_fields():
    row = {
        "id": "q1.1",
        "actor_id": "alice",
        "kind": "npc_say",
        "target_id": "bella",
        "location": "living_room",
        "world_clock": 12,
        "witnesses": ["alice", "bella", "user"],
        "caused_by": "e1.1",
        "outcome": "ok",
        "text": "private draft dialogue",
        "utility": 0.53,
    }
    data = {
        "state": initial_state(),
        "branch_id": "source",
        "version": 0,
        "last_generation": {
            "id": "failed-attempt",
            "status": "failed",
            "stage": "failed",
            "api_calls": 2,
            "error": "writer_plan_mismatch",
            "retry_of": "prior-attempt",
            "retry_mode": "expression",
            "private_input": "private user input",
            "plan": {
                "state": {"private": "uncommitted working state"},
                "expression": {
                    "micro_turns": [row],
                    "action_queue": {
                        "stop_reason": "queue_empty",
                        "expansions": 2,
                        "pending": 0,
                        "skipped": [{
                            "actor_id": "bella",
                            "goal_id": "goal",
                            "source_id": "e1.1",
                            "reason": "ineligible",
                            "detail": "private reason",
                        }],
                    },
                },
            },
        },
    }
    before = deepcopy(data)
    debug = public_inspector(data, scope="debug")
    assert debug["version"] == 0 and debug["branch_id"] == "source"
    assert debug["last_attempt"] == {
        "id": "failed-attempt",
        "status": "failed",
        "stage": "failed",
        "api_calls": 2,
        "error": "writer_plan_mismatch",
        "retry_of": "prior-attempt",
        "retry_mode": "expression",
    }
    assert debug["last_queue"] == {
        "stop_reason": "queue_empty",
        "expansions": 2,
        "pending": 0,
        "micro_turns": [{
            "id": "q1.1",
            "actor_id": "alice",
            "kind": "npc_say",
            "target_id": "bella",
            "location": "living_room",
            "world_clock": 12,
            "witnesses": ["alice", "bella", "user"],
            "payload": {"caused_by": "e1.1", "outcome": "ok"},
        }],
        "skipped": [{
            "actor_id": "bella",
            "goal_id": "goal",
            "source_id": "e1.1",
            "reason": "ineligible",
        }],
    }
    for scope in ("player", "author"):
        view = public_inspector(data, scope=scope)
        assert "last_queue" not in view and "last_attempt" not in view
    assert data == before


@pytest.mark.parametrize("legacy_plan", [None, [], {"expression": ["old shape"]}])
def test_legacy_attempt_without_queue_remains_inspectable(legacy_plan):
    data = {
        "state": initial_state(),
        "branch_id": "main",
        "version": 1,
        "last_generation": {"id": "legacy", "status": "committed", "plan": legacy_plan},
    }
    view = public_inspector(data, scope="debug")
    assert view["last_attempt"] == {"id": "legacy", "status": "committed"}
    assert "last_queue" not in view
