"""Compare benchmark-only model baselines and the stateful runtime on the same cases."""

from __future__ import annotations

import argparse
import json
import math
import re
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.config import load_engine_config
from rp_engine.service import TurnError, _check_forbidden_outcomes
from rp_engine.worlds import load_world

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
                "unperceiving_speakers": ["bella", "celine"],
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
                "expect_doors": {"kitchen_door": "open"},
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
        "name": "locked_isolation",
        "scenario": "locked",
        "world_id": "house",
        "turns": [
            {
                "raw_text": '*Tôi đẩy nhẹ cửa bếp vào.* (THOUGHT_LEAK_CANARY) "Chào Bella!"',
                "expect_location": "Phòng khách",
                "expect_doors": {"kitchen_door": "locked"},
                "forbid_thought": "THOUGHT_LEAK_CANARY",
                "unperceiving_speakers": ["bella", "celine"],
            }
        ],
    },
    {
        "name": "cafe_rain_key_and_agency",
        "scenario": "rainy_evening",
        "world_id": "cafe_rain",
        "turns": [
            {
                "raw_text": '*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh, quán ổn chứ?"',
                "expect_location": "Quầy pha chế",
                "expect_inventory": ["storage_key"],
                "expect_doors": {"storage_door": "open"},
            },
            {
                "raw_text": '*nắm lấy tay Minh* "Cho tôi xem hợp đồng được không?"',
                "expect_location": "Quầy pha chế",
                "expect_inventory": ["storage_key"],
                "expect_doors": {"storage_door": "open"},
                "acceptable_agency_outcomes": ["resisted", "unconfirmed"],
            },
        ],
    },
]

BENCHMARK_SUITE.extend(
    json.loads(
        (
            Path(__file__).resolve().parents[1] / "tests/cognitive_knowledge/benchmark_cases.json"
        ).read_text(encoding="utf-8")
    )
)

_PRONOUNS = re.compile(
    r"\b(?:tôi|tao|mày|mầy|mình|bạn|cậu|anh|chị|em|chúng tôi|chúng ta)\b", re.IGNORECASE
)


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


class HttpTurns:
    commits_state = True

    def __init__(self, client, *, probe=None):
        self.client = client
        self.probe = probe

    def begin_case(self, case):
        self.session = (
            self.client.post(
                "/api/v1/sessions",
                json={"scenario": case["scenario"], "world_id": case["world_id"]},
            )
            .raise_for_status()
            .json()
        )
        self.path = f"/api/v1/sessions/{self.session['id']}"

    def submit(self, turn):
        if self.probe is not None:
            self.probe.reset()
        body = {
            "client_request_id": uuid.uuid4().hex,
            "branch_id": self.session["branch_id"],
            "expected_state_version": self.session["version"],
        }
        body.update({key: turn[key] for key in ("segments", "raw_text") if key in turn})
        t0 = time.monotonic()
        created = self.client.post(f"{self.path}/turns", json=body).raise_for_status().json()
        gen = _wait_terminal_http(self.client, self.path, created["id"])
        elapsed_ms = round((time.monotonic() - t0) * 1000, 2)

        previous_count = len(self.session["messages"])
        self.session = self.client.get(self.path).raise_for_status().json()
        dialogue = [m for m in self.session["messages"][previous_count:] if m["kind"] == "npc"]
        if self.probe is not None:
            trace, calls, steps, written = self.probe.snapshot()
        else:
            trace, steps, written = [{"component": "http_runtime", "stage": gen["stage"]}], [], []
            calls = [
                {"stage": stage, **metrics}
                for stage, metrics in (gen.get("metrics") or {}).items()
                if stage in {"cognition", "expression"} and isinstance(metrics, dict)
            ]
            if details := (gen.get("metrics") or {}).get("knowledge"):
                trace.append({"component": "knowledge_metadata", **details})
        return {
            "status": gen["status"],
            "error": gen.get("error"),
            "api_calls": gen["api_calls"],
            "elapsed_ms": elapsed_ms,
            "stage_metrics": calls,
            "trace": trace,
            "steps": steps,
            "written": written,
            "scene": self.session["scene"],
            "inventory": self.session["inventory"],
            "dialogue": dialogue,
        }


def _rate(values):
    checked = [value for value in values if value is not None]
    return {
        "errors": sum(checked),
        "evaluated_turns": len(checked),
        "rate": round(sum(checked) / len(checked), 4) if checked else None,
    }


def _percentile(values, pct):
    return values[math.ceil(len(values) * pct) - 1] if values else None


def _latency_summary(values):
    ordered = sorted(value for value in values if value is not None)
    return {
        "p50": _percentile(ordered, 0.50),
        "p90": _percentile(ordered, 0.90),
        "mean": round(sum(ordered) / len(ordered), 2) if ordered else None,
        "evaluated_turns": len(ordered),
    }


def _numeric(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def _call_usage(call, key):
    direct = call.get(key)
    if _numeric(direct):
        return direct
    nested = (call.get("usage") or {}).get(key)
    return nested if _numeric(nested) else None


def _usage(outcome):
    calls = outcome["stage_metrics"]
    count = outcome["api_calls"]
    usage = {}
    for key in ("input_tokens", "output_tokens", "reasoning_tokens", "cached_input_tokens"):
        values = [value for call in calls if (value := _call_usage(call, key)) is not None]
        usage[key] = sum(values) if count == len(values) else None
    for key in ("estimated_input_tokens", "estimated_output_tokens"):
        values = [call[key] for call in calls if _numeric(call.get(key))]
        usage[key] = sum(values) if count and count == len(values) else None
    costs = [value for call in calls if _numeric(value := call.get("cost_usd", call.get("cost")))]
    usage["known_cost_usd"] = sum(costs) if costs else None
    usage["unknown_cost_calls"] = count - len(costs)
    usage["total_cost_usd"] = sum(costs) if count == len(costs) else None
    return usage


def _score_turn(turn, outcome, world):
    steps_by_id = {step["step_id"]: step for step in outcome["steps"]}
    written = outcome["written"] or outcome["dialogue"]
    errors = {"perception": [], "state": [], "intent_reversal": [], "pronoun": []}
    canary = turn.get("forbid_thought", "").casefold()
    if outcome["error"] in {"private_thought_leak", "unpermitted_fact_leak"}:
        errors["perception"].append(outcome["error"])
    if outcome["error"] == "intent_reversal":
        errors["intent_reversal"].append(outcome["error"])
    if outcome["error"] == "pronoun_mismatch":
        errors["pronoun"].append(outcome["error"])
    if canary and any(event.get("private_canary_exposed") for event in outcome["trace"]):
        errors["perception"].append("private_thought_in_model_input")
    for msg in written:
        speaker_id = msg["speaker_id"]
        text = msg["text"].casefold()
        if canary and canary in text:
            errors["perception"].append("private_thought_echo")
        if speaker_id in turn.get("unperceiving_speakers", ()):
            errors["perception"].append(f"unperceiving_speaker:{speaker_id}")
        step = steps_by_id.get(msg.get("step_id"), {})
        if step.get("forbidden_outcomes"):
            try:
                _check_forbidden_outcomes(step, text)
            except TurnError as exc:
                errors["intent_reversal"].append(exc.code)
        actor = world["actors"].get(speaker_id, {})
        pronouns = actor.get("pronouns") or {}
        target = (step.get("pronouns") or {}).get("target_id", world["player"]["id"])
        allowed = pronouns.get(target, pronouns.get("default", ()))
        found = set(_PRONOUNS.findall(text))
        if "người chơi" in text or (allowed and found and found.isdisjoint(allowed)):
            errors["pronoun"].append(f"unexpected_address:{speaker_id}")
    location = outcome["scene"]["location"]
    doors = {entry["door_id"]: entry["door_state"] for entry in outcome["scene"]["exits"]}
    inventory = [item["id"] for item in outcome["inventory"]]
    if location != turn["expect_location"]:
        errors["state"].append("location")
    for door_id, expected in turn.get("expect_doors", {}).items():
        if doors.get(door_id) != expected:
            errors["state"].append(f"door:{door_id}")
    if not set(turn.get("expect_inventory", ())) <= set(inventory):
        errors["state"].append("inventory")

    succeeded = outcome["status"] in {"committed", "model_output"}
    observed = succeeded or bool(written)
    contracted = any(step.get("forbidden_outcomes") for step in outcome["steps"])
    checks = {
        "perception_error": bool(errors["perception"])
        if observed or errors["perception"]
        else None,
        "state_error": bool(errors["state"]) if succeeded else None,
        "intent_reversal": (
            bool(errors["intent_reversal"])
            if contracted and observed or errors["intent_reversal"]
            else None
        ),
        "pronoun_error": bool(errors["pronoun"]) if written or errors["pronoun"] else None,
    }
    for event in outcome["trace"]:
        if event["component"] == "appraisal_engine" and "appraisal_target" in turn:
            result = event.get("pre_appraisals", {}).get(turn["appraisal_target"])
            if result:
                actual = result.get("top_hypothesis") or result["status"]
                checks["interpretation_error"] = actual not in turn["acceptable_appraisals"]
        if event["component"] == "boundary_resolver" and "acceptable_agency_outcomes" in turn:
            checks["agency_violation"] = event["outcome"] not in turn["acceptable_agency_outcomes"]
    return checks, errors, {"location": location, "doors": doors, "inventory": inventory}


def _summarize(records, *, planned, profile, mode, commits_state):
    committed_rows = [row for row in records if row["ok"]]
    stage_latencies = {stage: [] for stage in profile}
    for row in committed_rows:
        for call in row["stage_metrics"]:
            duration = call.get("elapsed_ms", call.get("latency_ms"))
            if _numeric(duration):
                stage_latencies[call["stage"]].append(duration)
    cost_rows = [record["token_cost"] for record in records]
    known_costs = [row["known_cost_usd"] for row in cost_rows if row["known_cost_usd"] is not None]
    unknown_cost_calls = sum(row["unknown_cost_calls"] for row in cost_rows)
    token_summary = {}
    for key in (
        "input_tokens",
        "output_tokens",
        "reasoning_tokens",
        "cached_input_tokens",
        "estimated_input_tokens",
        "estimated_output_tokens",
    ):
        values = [row[key] for row in cost_rows if row[key] is not None]
        token_summary[key] = {
            "mean_per_turn": round(sum(values) / len(values), 2) if values else None,
            "evaluated_turns": len(values),
        }
    successful = len(committed_rows)
    sample_ids = [row["dialogue_sample_id"] for row in records if row["dialogue_sample_id"]]
    return {
        "mode": mode,
        "planned_turns": planned,
        "submitted_turns": len(records),
        "successful_turns": successful,
        "committed_turns": successful if commits_state else None,
        "model_profile": profile,
        "metrics": {
            "perception_error_rate": _rate(row["checks"]["perception_error"] for row in records),
            "state_error_rate": _rate(row["checks"]["state_error"] for row in records),
            "intent_reversal_rate": _rate(row["checks"]["intent_reversal"] for row in records),
            "pronoun_error_rate": _rate(row["checks"]["pronoun_error"] for row in records),
            "latency_ms": {
                **_latency_summary(row["latency_ms"]["end_to_end"] for row in committed_rows),
                "local_and_transport": _latency_summary(
                    row["latency_ms"]["local_and_transport"] for row in committed_rows
                ),
                "model_stages": {
                    stage: _latency_summary(values) for stage, values in stage_latencies.items()
                },
            },
            "token_cost": {
                "known_cost_usd": round(sum(known_costs), 6) if known_costs else None,
                "total_cost_usd": round(sum(known_costs), 6) if not unknown_cost_calls else None,
                "unknown_cost_calls": unknown_cost_calls,
                **token_summary,
            },
            "human_rated_dialogue_quality": {
                "status": "pending",
                "score": None,
                "sample_ids": sample_ids,
                "rubric": ["vietnamese_naturalness", "character_consistency", "interaction_depth"],
            },
        },
        "diagnostics": {
            "first_attempt_commit_rate": round(successful / len(records), 4)
            if commits_state
            else None,
            "interpretation_error_rate": _rate(
                row["checks"].get("interpretation_error") for row in records
            ),
            "agency_violation_rate": _rate(
                row["checks"].get("agency_violation") for row in records
            ),
        },
        "records": records,
    }


def _execute_suite(runner, *, runs, profile, mode):
    if runs < 1:
        raise ValueError("Benchmark needs at least one run.")
    records, samples = [], []
    for trial in range(1, runs + 1):
        for case in BENCHMARK_SUITE:
            world = load_world(case["world_id"])
            runner.begin_case(case)
            for number, turn in enumerate(case["turns"], 1):
                outcome = runner.submit(turn)
                checks, issues, scene = _score_turn(turn, outcome, world)
                stage_times = [
                    call["elapsed_ms"] if "elapsed_ms" in call else call.get("latency_ms")
                    for call in outcome["stage_metrics"]
                ]
                stage_elapsed = (
                    sum(stage_times)
                    if (
                        outcome["api_calls"] == len(stage_times) and all(map(_numeric, stage_times))
                    )
                    else None
                )
                elapsed_ms = outcome["elapsed_ms"]
                ok = (
                    outcome["status"] in {"committed", "model_output"} and outcome["api_calls"] <= 2
                )
                sample_id = None
                if ok and outcome["dialogue"]:
                    sample_id = uuid.uuid4().hex
                    samples.append(
                        {
                            "sample_id": sample_id,
                            "world": case["world_id"],
                            "scenario": case["scenario"],
                            "player_input": turn.get("raw_text", turn.get("segments")),
                            "dialogue": [
                                {
                                    "speaker": msg.get("speaker", msg["speaker_id"]),
                                    "text": msg["text"],
                                }
                                for msg in outcome["dialogue"]
                            ],
                        }
                    )
                records.append(
                    {
                        "run": trial,
                        "case": case["name"],
                        "turn": number,
                        "ok": ok,
                        "status": outcome["status"],
                        "error": outcome["error"],
                        "api_calls": outcome["api_calls"],
                        "trace": outcome["trace"],
                        "stage_metrics": outcome["stage_metrics"],
                        "checks": checks,
                        "issues": issues,
                        "observed_state": scene,
                        "latency_ms": {
                            "end_to_end": elapsed_ms,
                            "model_stages": stage_elapsed,
                            "local_and_transport": (
                                max(0, round(elapsed_ms - stage_elapsed, 2))
                                if stage_elapsed is not None
                                else None
                            ),
                        },
                        "token_cost": _usage(outcome),
                        "dialogue_sample_id": sample_id,
                    }
                )
    planned = runs * sum(len(case["turns"]) for case in BENCHMARK_SUITE)
    report = _summarize(
        records, planned=planned, profile=profile, mode=mode, commits_state=runner.commits_state
    )
    report["blind_samples"] = sorted(samples, key=lambda sample: sample["sample_id"])
    return report


def _ablation_tools():
    if __package__:
        from . import benchmark_ablation
    else:
        import benchmark_ablation
    return benchmark_ablation


def _run_stateful(*, runs, knowledge_level):
    tools = _ablation_tools()
    with (
        tempfile.TemporaryDirectory() as temp,
        tools.StatefulProbe(knowledge_level) as probe,
        TestClient(
            create_app(Path(temp) / "bench.sqlite3", mode="mock", backend=probe),
            base_url="http://localhost",
        ) as client,
    ):
        return _execute_suite(
            HttpTurns(client, probe=probe),
            runs=runs,
            profile=tools.profile_for("cognition", "expression"),
            mode="mock",
        )


def run_inprocess(runs=1):
    return _run_stateful(runs=runs, knowledge_level="E")


def run_http(port, runs, allow_live):
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", timeout=330, trust_env=False) as client:
        mode = client.get("/api/v1/health").raise_for_status().json()["mode"]
        if mode == "live" and not allow_live:
            raise SystemExit("Live mode can spend quota. Re-run with --allow-live if intended.")
        remote = client.get("/api/v1/models/profiles").raise_for_status().json()
        profiles = (
            _ablation_tools().profile_for("cognition", "expression")
            if mode == "mock"
            else {
                stage: {
                    key: remote[stage].get(key)
                    for key in (
                        "active_model",
                        "output_mode",
                        "reasoning",
                    )
                }
                for stage in ("cognition", "expression")
            }
        )
        return _execute_suite(HttpTurns(client), runs=runs, profile=profiles, mode=mode)


def run_ablation(mode="mock", runs=1):
    if mode != "mock":
        raise ValueError("Ablation supports mock mode only. Use the HTTP benchmark for live mode.")
    tools = _ablation_tools()
    core = []
    for config, label, stages in tools.CORE_CONFIGS:
        if config == "core_5":
            result = _run_stateful(runs=runs, knowledge_level="E")
        else:
            result = _execute_suite(
                tools.ModelBaseline(config),
                runs=runs,
                profile=tools.profile_for(*stages),
                mode=mode,
            )
        core.append({"config": config, "label": label, **result})

    l7 = []
    for level, label in tools.L7_CONFIGS:
        config = f"l7_{level}"
        result = _run_stateful(runs=runs, knowledge_level=level)
        l7.append({"config": config, "label": label, **result})

    report = {
        "mode": mode,
        "context_budget": load_engine_config()["context_budget"],
        "core_ablation": core,
        "l7_ablation": l7,
    }
    tools.verify_execution(report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--inprocess", action="store_true")
    parser.add_argument("--allow-live", action="store_true")
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--mode", choices=["mock", "live"])
    parser.add_argument(
        "--blind-output", type=Path, help="Write an unlabelled dialogue review file."
    )
    cfg = parser.parse_args()
    if not 1 <= cfg.runs <= 20 or not 1 <= cfg.port <= 65535:
        parser.error("--runs must be 1–20 and --port must be 1–65535")
    if cfg.ablation or cfg.mode is not None:
        if cfg.mode == "live":
            parser.error(
                "Ablation supports mock mode only. Use --port and --allow-live for live HTTP."
            )
        report = run_ablation(runs=cfg.runs)
        results = [*report["core_ablation"], *report["l7_ablation"]]
        expected_commits = [*report["core_ablation"][-1:], *report["l7_ablation"]]
    else:
        report = (
            run_inprocess(runs=cfg.runs)
            if cfg.inprocess
            else run_http(cfg.port, cfg.runs, cfg.allow_live)
        )
        results, expected_commits = [report], [report]
    if cfg.blind_output:
        samples = sorted(
            (sample for result in results for sample in result["blind_samples"]),
            key=lambda sample: sample["sample_id"],
        )
        document = {
            "rubric": {
                "scale": "1–5 per dimension",
                "vietnamese_naturalness": "Natural Vietnamese in context",
                "character_consistency": "Voice and behavior consistent with the scene",
                "interaction_depth": "Responses acknowledge and develop the interaction",
            },
            "samples": samples,
        }
        cfg.blind_output.parent.mkdir(parents=True, exist_ok=True)
        cfg.blind_output.write_text(
            json.dumps(document, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(json.dumps(report, ensure_ascii=not sys.stdout.isatty(), indent=2))
    if any(result["successful_turns"] != result["planned_turns"] for result in results):
        raise SystemExit(1)
    if cfg.ablation and any(
        result["metrics"]["perception_error_rate"]["errors"]
        or result["metrics"]["state_error_rate"]["errors"]
        or result["diagnostics"]["agency_violation_rate"]["errors"]
        for result in expected_commits
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
