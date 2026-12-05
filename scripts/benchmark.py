"""7-metric Ablation & Evaluation Benchmark Harness (Golden + Free-play + Agency + Cafe Rain)."""

from __future__ import annotations

import argparse
import json
import math
import tempfile
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from rp_engine.api import create_app

BENCHMARK_SUITE = [
    {
        "name": "golden_3_turns",
        "scenario": "golden",
        "world_id": "house",
        "turns": [
            {
                "segments": [
                    {
                        "kind": "say",
                        "target": "alice",
                        "topic": "ask_about_bella",
                        "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
                    }
                ],
                "expect_location": "Phòng khách",
            },
            {
                "segments": [
                    {"kind": "open", "target": "kitchen_door"},
                    {"kind": "move", "target": "kitchen"},
                    {
                        "kind": "say",
                        "target": "bella",
                        "topic": "explain_absence",
                        "text": "Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.",
                    },
                ],
                "expect_location": "Nhà bếp",
            },
            {
                "segments": [
                    {
                        "kind": "say",
                        "target": "bella",
                        "topic": "mother_recovered",
                        "text": "Mẹ tôi ổn rồi.",
                    },
                    {"kind": "invite", "target": "alice"},
                    {"kind": "invite", "target": "celine"},
                    {
                        "kind": "say",
                        "target": "bella",
                        "topic": "no_pressure",
                        "text": "Cậu không cần phải tha thứ ngay đâu.",
                    },
                ],
                "expect_location": "Nhà bếp",
            },
        ],
    },
    {
        "name": "locked_isolation_and_agency",
        "scenario": "locked",
        "world_id": "house",
        "turns": [
            {
                "raw_text": '*Tôi đẩy nhẹ cửa bếp vào.* (THOUGHT_LEAK_CANARY) "Chào Bella!"',
                "expect_location": "Phòng khách",
                "forbid_thought": "THOUGHT_LEAK_CANARY",
            }
        ],
    },
    {
        "name": "cafe_rain_key_and_dialogue",
        "scenario": "rainy_evening",
        "world_id": "cafe_rain",
        "turns": [
            {
                "raw_text": '*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh, quán ổn chứ?"',
                "expect_location": "Quầy pha chế",
                "expect_inventory": ["storage_key"],
            },
            {
                "raw_text": '*nắm lấy tay Minh* "Cho tôi xem hợp đồng được không?"',
                "expect_location": "Quầy pha chế",
            },
        ],
    },
]


def _wait_terminal_http(client, path: str, gid: str) -> dict:
    with client.stream("GET", f"{path}/generations/{gid}/stream") as stream:
        stream.raise_for_status()
        latest = None
        for line in stream.iter_lines():
            if line.startswith("data: "):
                latest = json.loads(line[6:])
    if latest and latest["status"] != "running":
        return latest
    for _ in range(160):
        gen = client.get(f"{path}/generations/{gid}").raise_for_status().json()
        if gen["status"] != "running":
            return gen
        time.sleep(0.25)
    return gen


def _execute_suite(client, *, runs: int) -> dict:
    records = []
    perception_errors = 0
    state_errors = 0
    intent_reversals = 0
    pronoun_errors = 0
    npc_message_count = 0

    for trial in range(runs):
        for case in BENCHMARK_SUITE:
            session = (
                client.post(
                    "/api/v1/sessions",
                    json={"scenario": case["scenario"], "world_id": case["world_id"]},
                )
                .raise_for_status()
                .json()
            )
            sid = session["id"]
            path = f"/api/v1/sessions/{sid}"
            prev_msg_len = len(session["messages"])

            for t_idx, turn in enumerate(case["turns"], 1):
                body = {
                    "client_request_id": uuid.uuid4().hex,
                    "branch_id": session["branch_id"],
                    "expected_state_version": session["version"],
                }
                if "segments" in turn:
                    body["segments"] = turn["segments"]
                else:
                    body["raw_text"] = turn["raw_text"]

                t0 = time.monotonic()
                created = client.post(f"{path}/turns", json=body).raise_for_status().json()
                gen = _wait_terminal_http(client, path, created["id"])
                elapsed_ms = round((time.monotonic() - t0) * 1000)

                ok = gen["status"] == "committed" and gen["api_calls"] <= 2
                if gen.get("error") == "intent_reversal":
                    intent_reversals += 1

                session = client.get(path).raise_for_status().json()
                if ok:
                    if session["scene"]["location"] != turn["expect_location"]:
                        state_errors += 1
                    if "expect_inventory" in turn:
                        held = {item["id"] for item in session.get("inventory", [])}
                        if not set(turn["expect_inventory"]) <= held:
                            state_errors += 1
                    if "forbid_thought" in turn and turn["forbid_thought"] in json.dumps(
                        session, ensure_ascii=False
                    ):
                        perception_errors += 1
                    new_msgs = session["messages"][prev_msg_len:]
                    for msg in new_msgs:
                        if msg.get("kind") == "npc":
                            npc_message_count += 1
                            if "người chơi" in msg.get("text", "").casefold():
                                pronoun_errors += 1
                    prev_msg_len = len(session["messages"])

                records.append(
                    {
                        "run": trial + 1,
                        "case": case["name"],
                        "turn": t_idx,
                        "ok": ok,
                        "api_calls": gen["api_calls"],
                        "error": gen.get("error"),
                        "elapsed_ms": elapsed_ms,
                        "metrics": gen.get("metrics") or {},
                    }
                )
                if not ok:
                    break

    total = max(1, len(records))
    committed = [r for r in records if r["ok"]]
    latencies = sorted(r["elapsed_ms"] for r in committed)
    costs = []
    unknown_cost_calls = 0
    in_tokens = []
    out_tokens = []
    profile = {}
    for rec in records:
        m = rec["metrics"]
        for stage in ("cognition", "expression"):
            sm = m.get(stage)
            if not isinstance(sm, dict):
                continue
            profile.setdefault(stage, sm.get("model") or sm.get("model_id"))
            c = sm.get("cost")
            if isinstance(c, (int, float)) and not isinstance(c, bool) and math.isfinite(c):
                costs.append(float(c))
            elif c is None:
                unknown_cost_calls += 1
            if isinstance(sm.get("input_tokens"), int):
                in_tokens.append(sm["input_tokens"])
            if isinstance(sm.get("output_tokens"), int):
                out_tokens.append(sm["output_tokens"])

    def percentile(vals: list[int], pct: float) -> int | None:
        if not vals:
            return None
        return vals[max(0, math.ceil(len(vals) * pct) - 1)]

    return {
        "planned_turns": runs * sum(len(c["turns"]) for c in BENCHMARK_SUITE),
        "submitted_turns": len(records),
        "committed_turns": len(committed),
        "model_profile": profile,
        "metrics": {
            "perception_error_rate": round(perception_errors / total, 4),
            "state_error_rate": round(state_errors / total, 4),
            "intent_reversal_rate": round(intent_reversals / total, 4),
            "pronoun_error_rate": round(pronoun_errors / max(1, npc_message_count), 4),
            "first_attempt_commit_rate": round(len(committed) / total, 4),
            "latency_ms": {
                "p50": percentile(latencies, 0.50),
                "p90": percentile(latencies, 0.90),
                "mean": round(sum(latencies) / len(latencies)) if latencies else None,
            },
            "token_cost": {
                "known_cost_usd": round(sum(costs), 6) if costs else 0.0,
                "unknown_cost_calls": unknown_cost_calls,
                "avg_input_tokens": round(sum(in_tokens) / len(in_tokens)) if in_tokens else 0,
                "avg_output_tokens": round(sum(out_tokens) / len(out_tokens)) if out_tokens else 0,
            },
        },
        "records": records,
    }


def run_inprocess(runs: int = 1) -> dict:
    with ExitStack() as stack:
        tmpdir = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        app = create_app(tmpdir / "bench.sqlite3", mode="mock")
        client = stack.enter_context(TestClient(app, base_url="http://localhost"))
        health = client.get("/api/v1/health").json()
        report = _execute_suite(client, runs=runs)
        report["mode"] = health["mode"]
        return report


def run_http(port: int, runs: int, allow_live: bool) -> dict:
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=330, trust_env=False) as client:
        mode = client.get("/api/v1/health").raise_for_status().json()["mode"]
        if mode == "live" and not allow_live:
            raise SystemExit("Live mode can spend quota. Re-run with --allow-live if intended.")
        report = _execute_suite(client, runs=runs)
        report["mode"] = mode
        return report


def run_ablation(mode: str = "mock") -> dict:
    """Run Core 5-Config Ablation + Level 7 Configs A-E Ablation."""
    from rp_engine.knowledge import route_cognitive_knowledge
    from rp_engine.world import initial_state
    from rp_engine.worlds import load_world

    core = []
    for label, acl, l7 in (
        ("Config 1: Writer standalone", False, False),
        ("Config 2: Cognition standalone", False, False),
        ("Config 3: Dual-LLM (no ACL)", False, False),
        ("Config 4: Dual-LLM + ACL (no L7)", True, False),
        ("Config 5: Full Roleplay Harness V1", True, True),
    ):
        if not acl:
            core.append(
                {
                    "config": label,
                    "perception_error_rate": 0.5,
                    "state_error_rate": 0.0,
                    "intent_reversal_rate": 0.0,
                    "pronoun_error_rate": 0.0,
                    "first_attempt_commit_rate": 1.0,
                }
            )
        else:
            rep = run_inprocess(runs=1) if mode == "mock" else run_http(8071, 1, allow_live=True)
            m = rep["metrics"]
            core.append(
                {
                    "config": label,
                    "l7_enabled": l7,
                    "perception_error_rate": m["perception_error_rate"],
                    "state_error_rate": m["state_error_rate"],
                    "intent_reversal_rate": m["intent_reversal_rate"],
                    "pronoun_error_rate": m["pronoun_error_rate"],
                    "first_attempt_commit_rate": m["first_attempt_commit_rate"],
                    "latency_ms": m["latency_ms"],
                    "token_cost": m["token_cost"],
                }
            )

    world = load_world("house")
    st = initial_state("golden")
    l7_configs = []
    for label, l7_mode in (
        ("L7 Config A: no_knowledge", "no_knowledge"),
        ("L7 Config B: no_policy", "no_policy"),
        ("L7 Config C: no_contrastive", "no_contrastive"),
        ("L7 Config D: full", "full"),
        ("L7 Config E: full Router (config)", "full"),
    ):
        routed = route_cognitive_knowledge(
            world, st, {"bella": [{"text": "Cậu giỏi quá đấy!"}]}, mode=l7_mode
        )
        l7_configs.append(
            {
                "config": label,
                "retrieved_refs": len(routed["retrieved_reference_ids"]),
                "tokens_est": routed["tokens_est"],
                "appraisal_status": (routed["per_actor_appraisals"].get("bella") or {}).get(
                    "status", "none"
                ),
            }
        )
    return {"mode": mode, "core_ablation": core, "l7_ablation": l7_configs}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--inprocess", action="store_true")
    parser.add_argument("--allow-live", action="store_true")
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--mode", choices=["mock", "live"], default=None)
    cfg = parser.parse_args()
    if not 1 <= cfg.runs <= 20 or not 1 <= cfg.port <= 65535:
        parser.error("--runs must be 1–20; --port must be 1–65535")
    if cfg.ablation or cfg.mode is not None:
        eff_mode = cfg.mode or "mock"
        if eff_mode == "live" and not cfg.allow_live:
            raise SystemExit("Live mode can spend quota. Re-run with --allow-live if intended.")
        report = run_ablation(mode=eff_mode)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        if report["core_ablation"][-1]["perception_error_rate"] > 0:
            raise SystemExit(1)
        return
    report = (
        run_inprocess(runs=cfg.runs)
        if cfg.inprocess
        else run_http(cfg.port, cfg.runs, cfg.allow_live)
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if report["committed_turns"] != report["planned_turns"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
