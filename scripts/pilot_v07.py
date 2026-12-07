"""Run the six-turn V0.7 pilot once, preserving partial results without replaying calls."""

import argparse
import json
import math
import os
import uuid
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from rp_engine.api import create_app
from scripts.benchmark import BENCHMARK_SUITE, HttpTurns, _usage


def cases():
    by_name = {case["name"]: case for case in BENCHMARK_SUITE}
    return [
        by_name["golden_3_turns"],
        by_name["cafe_rain_key_and_agency"],
        {
            "name": "cafe_rumor",
            "world_id": "cafe_rain",
            "scenario": "rainy_evening",
            "turns": [
                {
                    "segments": [
                        {
                            "kind": "say",
                            "target": "minh",
                            "text": "Minh ơi, tôi nghe nói quán sắp đóng cửa. Chuyện đó có thật không?",
                        }
                    ]
                }
            ],
        },
    ]


def summarize(rows):
    committed = [row for row in rows if row["status"] == "committed"]
    complete = [row for row in rows if row["calls"] is not None]
    timings = sorted(row["elapsed_ms"] for row in committed)
    terminal = sorted(row["elapsed_ms"] for row in complete)
    costs = [row["usage"]["known_cost_usd"] for row in complete]
    unknown = sum(row["usage"]["unknown_cost_calls"] for row in complete)
    all_costs_known = len(complete) == len(rows) and unknown == 0
    return {
        "attempted": len(rows),
        "committed": len(committed),
        "terminal_p50_ms": terminal[math.ceil(0.5 * len(terminal)) - 1] if terminal else None,
        "terminal_p90_ms": terminal[math.ceil(0.9 * len(terminal)) - 1] if terminal else None,
        "first_attempt_commit_rate": (
            sum(row["calls"] <= 2 for row in committed) / len(rows) if rows else None
        ),
        "committed_p90_ms": timings[math.ceil(0.9 * len(timings)) - 1] if timings else None,
        "known_cost_usd": sum(c for c in costs if c is not None)
        if any(c is not None for c in costs)
        else None,
        "unknown_cost_calls_observed": unknown,
        "unresolved_attempts": len(rows) - len(complete),
        "usd_per_commit": sum(c or 0 for c in costs) / len(committed)
        if all_costs_known and committed
        else None,
    }


def save(path, value):
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(path)


def run(client, mode, output):
    health = client.get("/api/v1/health").raise_for_status().json()
    if health["mode"] != mode:
        raise SystemExit(f"Expected {mode} backend, received {health['mode']}.")
    budget = client.get("/api/v1/config/policies").raise_for_status().json()["api_budget"]
    if budget["max_llm_calls_per_generation"] != 2 or budget["allow_third_llm_call_on_error"]:
        raise SystemExit("Backend call budget differs from approved pilot.")
    rows, samples = [], []

    def checkpoint():
        save(output / "blind.json", sorted(samples, key=lambda item: item["sample_id"]))
        save(
            output / "report.json",
            {
                "mode": mode,
                "planned_turns": 6,
                "worlds": {
                    world: summarize([row for row in rows if row["world"] == world])
                    for world in ("house", "cafe_rain")
                },
                "overall": summarize(rows),
                "turns": rows,
                "human_review": "pending",
            },
        )

    runner = HttpTurns(client)
    checkpoint()
    for case in cases():
        runner.begin_case(case)
        for number, turn in enumerate(case["turns"], 1):
            row = {
                "world": case["world_id"],
                "case": case["name"],
                "turn": number,
                "status": "unresolved",
                "calls": None,
            }
            rows.append(row)
            checkpoint()
            result = runner.submit(turn)
            row.update(
                status=result["status"],
                calls=result["api_calls"],
                error=result["error"],
                elapsed_ms=result["elapsed_ms"],
                usage=_usage(result),
                stages=[
                    {
                        k: stage.get(k)
                        for k in (
                            "stage",
                            "provider",
                            "model",
                            "prompt_version",
                            "latency_ms",
                            "input_tokens",
                            "output_tokens",
                            "cost",
                        )
                    }
                    for stage in result["stage_metrics"]
                ],
            )
            if result["status"] == "committed" and result["dialogue"]:
                row["sample_id"] = uuid.uuid4().hex
                samples.append(
                    {
                        "sample_id": row["sample_id"],
                        "world": case["world_id"],
                        "input": turn.get("segments", turn.get("raw_text")),
                        "dialogue": [
                            {"speaker": m["speaker_id"], "text": m["text"]}
                            for m in result["dialogue"]
                        ],
                    }
                )
            checkpoint()
            if result["api_calls"] > 2:
                raise SystemExit("Backend exceeded the turn call budget.")
            if result["status"] != "committed":
                break
    return sum(row["status"] == "committed" for row in rows) == 6


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="A new directory for this run")
    parser.add_argument("--port", type=int, help="Use an existing loopback backend")
    parser.add_argument("--allow-live", action="store_true")
    args = parser.parse_args()
    mode = "live" if args.allow_live else "mock"
    if args.port is None:
        if args.allow_live:
            env_file = Path(".env")
            if env_file.is_file():
                from dotenv import load_dotenv

                load_dotenv(env_file, override=False)
            keys = ["OPENROUTER_API_KEY"]
            if os.getenv("RP_EXPRESSION_PROVIDER") == "google_ai_studio":
                keys.append("GOOGLE_AI_STUDIO_API_KEY")
            if absent := [key for key in keys if not os.getenv(key, "").strip()]:
                parser.exit(2, "Missing backend credentials: " + ", ".join(absent) + "\n")
        os.environ.setdefault("HF_HUB_OFFLINE", "1")
        client = TestClient(
            create_app(args.output / "pilot.sqlite3", mode=mode), base_url="http://localhost"
        )
    else:
        client = httpx.Client(
            base_url=f"http://127.0.0.1:{args.port}", timeout=330, trust_env=False
        )
    args.output.mkdir(parents=True, exist_ok=False)
    with client:
        success = run(client, mode, args.output)
    raise SystemExit(0 if success else 1)


if __name__ == "__main__":
    main()
