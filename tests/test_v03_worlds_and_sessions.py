"""V0.3 tests: multi-world packs, DES living world/goals, session management API, benchmark."""

from __future__ import annotations

import json
import sys
from copy import deepcopy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from rp_engine import service, world
from rp_engine.api import create_app
from rp_engine.living import advance_living_world, update_goals
from rp_engine.parser import parse_free_text
from rp_engine.world import initial_state, project_turn
from rp_engine.worlds import load_world

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.benchmark import BENCHMARK_SUITE, _usage, run_ablation, run_inprocess
from scripts.benchmark_ablation import verify_execution


def _settle(c: TestClient, url: str, gid: str):
    res = c.get(f"{url}/generations/{gid}/stream")
    assert res.status_code == 200
    assert "event: terminal" in res.text
    return c.get(f"{url}/generations/{gid}").json(), c.get(url).json()


def test_cafe_rain_world_des_activities_and_goals():
    world = load_world("cafe_rain")
    state = initial_state("rainy_evening", "cafe_rain")
    assert state["world_id"] == "cafe_rain"
    assert state["actor_status"]["linh"] == "busy"
    assert state["positions"]["khanh"] == "window_table"

    # Wait 8 * 15s = 120s (passes 61260s and 61320s DES events)
    projected, _ = project_turn(state, [{"kind": "wait"}] * 8)
    assert projected["positions"]["khanh"] == "counter"
    assert projected["activities"]["khanh"] == "checking_bar"
    assert projected["actor_status"]["linh"] == "awake"
    assert projected["activities"]["linh"] == "resting"

    # Explicit goal sync when open_question resolves
    projected["open_questions"]["khanh"]["q_shop_rumor"] = {
        "text": "Quán có đóng cửa không?",
        "status": "resolved",
    }
    update_goals(world, projected)
    khanh_goal = projected["goals"]["khanh"][0]
    assert khanh_goal["status"] == "completed"

    # Also test advance_living_world guard on direct call with unchanged clock
    snapshot_before = dict(projected["activities"])
    advance_living_world(world, projected, projected["clock_seconds"])
    assert projected["activities"] == snapshot_before


def test_external_worlds_dir_loading(tmp_path, monkeypatch):
    pack = {
        "id": "custom_train",
        "name": "Chuyến tàu đêm",
        "format": "rp-engine-world-v0.3",
        "clock_seconds": 75600,
        "player": {"id": "user", "name": "Bạn"},
        "locations": {"cabin": {"name": "Toa tàu"}},
        "edges": [],
        "doors": {},
        "scenarios": {"night_express": {"label": "Tàu đêm", "doors": {}}},
        "positions": {"user": "cabin", "nam": "cabin"},
        "actors": {
            "nam": {
                "name": "Nam",
                "accepts_invites": True,
                "voice": "Trầm tĩnh.",
                "pronouns": {"user": ["tôi", "bạn"], "default": ["tôi", "bạn"]},
            }
        },
        "relationships": {"nam": {"anger": 0.0, "trust": 0.7}},
        "fact_catalog": {},
        "initial_facts": {},
        "initial_memories": {},
        "durations": {"say": 15, "wait": 15},
    }
    (tmp_path / "custom_train.json").write_text(json.dumps(pack), encoding="utf-8")
    monkeypatch.setenv("RP_WORLDS_DIR", str(tmp_path))

    with TestClient(create_app(tmp_path / "ext.db", mode="mock"), base_url="http://localhost") as c:
        worlds = c.get("/api/v1/worlds").json()["worlds"]
        assert any(w["id"] == "custom_train" for w in worlds)
        r = c.post(
            "/api/v1/sessions",
            json={"scenario": "night_express", "world_id": "custom_train"},
        )
        assert r.status_code == 201
        assert r.json()["scene"]["location"] == "Toa tàu"


def test_sessions_list_export_import_delete_and_full_retry(tmp_path):
    with TestClient(
        create_app(tmp_path / "v03api.db", mode="mock"), base_url="http://localhost"
    ) as c:
        worlds = c.get("/api/v1/worlds").json()["worlds"]
        assert {w["id"] for w in worlds} >= {"house", "cafe_rain"}

        # Create cafe_rain session
        r = c.post(
            "/api/v1/sessions",
            json={"scenario": "rainy_evening", "world_id": "cafe_rain"},
        )
        assert r.status_code == 201, r.text
        s0 = r.json()
        sid = s0["id"]
        url = f"/api/v1/sessions/{sid}"
        assert s0["world_id"] == "cafe_rain"
        assert s0["room_items"] == [{"id": "storage_key", "name": "Chìa khóa kho"}]

        # Take key, use key, open storage door, greet Minh
        raw = '*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh!"'
        segs = parse_free_text(
            raw, load_world("cafe_rain"), initial_state("rainy_evening", "cafe_rain")
        )
        assert segs[:3] == [
            {"kind": "take", "target": "storage_key"},
            {"kind": "use", "target": "storage_key"},
            {"kind": "open", "target": "storage_door"},
        ]
        gid = c.post(
            f"{url}/turns",
            json={
                "client_request_id": "cafe-1",
                "expected_state_version": 0,
                "branch_id": s0["branch_id"],
                "raw_text": raw,
            },
        ).json()["id"]
        g1, s1 = _settle(c, url, gid)
        assert g1["status"] == "committed" and g1["api_calls"] == 2
        assert s1["inventory"] == [{"id": "storage_key", "name": "Chìa khóa kho"}]
        assert s1["scene"]["exits"][1]["door_state"] == "open"
        assert s1["turn_history"][0]["can_full_retry"] is True

        # Retry with mode="full"
        retry_id = c.post(
            f"{url}/generations/{gid}/retry",
            json={
                "client_request_id": "cafe-full-retry",
                "expected_state_version": s1["version"],
                "branch_id": s1["branch_id"],
                "mode": "full",
            },
        ).json()["id"]
        gr, sr = _settle(c, url, retry_id)
        assert gr["status"] == "committed" and gr["api_calls"] == 2
        assert sr["branch_id"] != s1["branch_id"]

        # List, export, import, delete
        listed = c.get("/api/v1/sessions").json()["sessions"]
        assert any(item["id"] == sid for item in listed)

        exported = c.get(f"{url}/export").json()
        assert exported["format"] == "rp-engine-export-v0.3"
        imp = c.post(
            "/api/v1/sessions/import",
            json={
                "scenario": exported["scenario"],
                "world_id": exported["world_id"],
                "state": exported["state"],
                "messages": exported["messages"],
            },
        )
        assert imp.status_code == 201
        imp_id = imp.json()["id"]
        assert imp_id != sid

        deleted = c.delete(f"/api/v1/sessions/{imp_id}")
        assert deleted.status_code == 200 and deleted.json() == {"deleted": True, "id": imp_id}
        assert c.get(f"/api/v1/sessions/{imp_id}").status_code == 404


def test_benchmark_harness_inprocess_mock():
    report = run_inprocess(runs=1)
    assert report["mode"] == "mock"
    assert report["committed_turns"] == report["planned_turns"] == sum(
        len(case["turns"]) for case in BENCHMARK_SUITE
    )
    metrics = report["metrics"]
    for key in (
        "perception_error_rate", "state_error_rate", "intent_reversal_rate", "pronoun_error_rate",
    ):
        assert metrics[key]["rate"] == 0.0
        assert metrics[key]["evaluated_turns"] > 0
    assert metrics["latency_ms"]["evaluated_turns"] == report["committed_turns"]
    assert metrics["token_cost"]["total_cost_usd"] is None
    assert metrics["token_cost"]["unknown_cost_calls"] > 0
    assert metrics["human_rated_dialogue_quality"]["status"] == "pending"
    assert metrics["human_rated_dialogue_quality"]["score"] is None
    assert report["diagnostics"]["first_attempt_commit_rate"] == 1.0


def test_ablation_measures_distinct_paths_and_rejects_aliases():
    original = (service.project_turn, service.plan_turn, world.route_cognitive_knowledge)
    report = run_ablation()
    assert original == (service.project_turn, service.plan_turn, world.route_cognitive_knowledge)
    core = report["core_ablation"]
    level7 = report["l7_ablation"]
    assert [cell["config"] for cell in core] == [f"core_{i}" for i in range(1, 6)]
    assert [cell["config"] for cell in level7] == [f"l7_{level}" for level in "ABCDE"]
    assert len({cell["planned_turns"] for cell in [*core, *level7]}) == 1
    assert all(cell["committed_turns"] is None for cell in core[:4])
    assert all(cell["committed_turns"] == cell["planned_turns"] for cell in [core[-1], *level7])
    assert core[0]["metrics"]["perception_error_rate"]["errors"] > 0
    assert core[-1]["metrics"]["perception_error_rate"]["errors"] == 0
    assert {
        msg["text"] for sample in core[2]["blind_samples"] for msg in sample["dialogue"]
    } != {msg["text"] for sample in core[3]["blind_samples"] for msg in sample["dialogue"]}
    for cell in [*core, *level7]:
        assert cell["mode"] == "mock"
        assert cell["submitted_turns"] == cell["planned_turns"]
        assert set(cell["metrics"]) == {
            "perception_error_rate",
            "state_error_rate",
            "intent_reversal_rate",
            "pronoun_error_rate",
            "latency_ms",
            "token_cost",
            "human_rated_dialogue_quality",
        }
        assert all(row["api_calls"] <= 2 for row in cell["records"])
        assert cell["successful_turns"] == cell["planned_turns"]
        assert {
            row["dialogue_sample_id"] for row in cell["records"] if row["dialogue_sample_id"]
        } == {sample["sample_id"] for sample in cell["blind_samples"]}

    # Simulate accidentally assigning each earlier config the next config's execution.
    for suite_name, source, target, pattern in (
        ("core_ablation", 2, 3, "core_4"),
        ("l7_ablation", 4, 3, "Level 7 D"),
    ):
        aliased = deepcopy(report)
        suite = aliased[suite_name]
        suite[target]["records"] = suite[source]["records"]
        with pytest.raises(ValueError, match=pattern):
            verify_execution(aliased)
    partial_alias = deepcopy(report)
    b, c = partial_alias["l7_ablation"][1:3]
    c["records"][0] = b["records"][0]
    with pytest.raises(ValueError, match="Level 7 C"):
        verify_execution(partial_alias)
    with pytest.raises(ValueError, match="mock mode only"):
        run_ablation(mode="live")


def test_benchmark_never_invents_missing_provider_usage():
    turn = {
        "api_calls": 2,
        "stage_metrics": [
            {"cost": 0.0, "usage": {"input_tokens": 13}},
            {"usage": {"input_tokens": 7}, "cost": float("nan")},
        ],
    }
    usage = _usage(turn)
    assert usage["known_cost_usd"] == 0.0
    assert usage["total_cost_usd"] is None
    assert usage["unknown_cost_calls"] == 1
    assert usage["input_tokens"] == 20
    assert usage["output_tokens"] is None
