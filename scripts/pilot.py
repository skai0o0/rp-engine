"""Run the typed Golden scenario against a local running backend (mock by default)."""

import argparse
import json
import math
import time
import uuid

import httpx

CASES = [
    [
        {
            "kind": "say",
            "target": "alice",
            "topic": "ask_about_bella",
            "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
        }
    ],
    [
        {"kind": "open", "target": "kitchen_door"},
        {"kind": "move", "target": "kitchen"},
        {
            "kind": "say",
            "target": "bella",
            "topic": "explain_absence",
            "text": "Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.",
        },
    ],
    [
        {"kind": "say", "target": "bella", "topic": "mother_recovered", "text": "Mẹ tôi ổn rồi."},
        {"kind": "invite", "target": "alice"},
        {"kind": "invite", "target": "celine"},
        {
            "kind": "say",
            "target": "bella",
            "topic": "no_pressure",
            "text": "Cậu không cần phải tha thứ ngay đâu.",
        },
    ],
]


def run(port: int, runs: int, allow_live: bool) -> dict:
    records = []
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}/api/v1/", timeout=330, trust_env=False
    ) as c:
        mode = c.get("health").raise_for_status().json()["mode"]
        if mode == "live" and not allow_live:
            raise SystemExit("Live can spend money. Re-run with explicit --allow-live if intended.")
        for trial in range(runs):
            s = c.post("sessions", json={"scenario": "golden"}).raise_for_status().json()
            path = f"sessions/{s['id']}"
            for idx, segments in enumerate(CASES, 1):
                start = time.monotonic()
                g = (
                    c.post(
                        path + "/turns",
                        json={
                            "client_request_id": uuid.uuid4().hex,
                            "branch_id": s["branch_id"],
                            "expected_state_version": s["version"],
                            "segments": segments,
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                with c.stream("GET", f"{path}/generations/{g['id']}/stream") as stream:
                    stream.raise_for_status()
                    for line in stream.iter_lines():
                        if line.startswith("data: "):
                            g = json.loads(line[6:])
                if g["status"] == "running":
                    g = c.get(f"{path}/generations/{g['id']}").raise_for_status().json()
                ok = g["status"] == "committed" and g["api_calls"] <= 2
                elapsed = round((time.monotonic() - start) * 1000)
                records.append(
                    {
                        "run": trial + 1,
                        "turn": idx,
                        "ok": ok,
                        "calls": g["api_calls"],
                        "error": g["error"],
                        "observed_ms": elapsed,
                        "metrics": g.get("metrics"),
                    }
                )
                if not ok:
                    # The next scripted row assumes a committed previous world state.
                    break
                s = c.get(path).raise_for_status().json()
    timings = sorted(r["observed_ms"] for r in records if r["ok"])
    known_costs = []
    unknown_cost_calls = 0
    for record in records:
        metrics = record.get("metrics") or {}
        for stage in ("cognition", "expression"):
            stage_metrics = metrics.get(stage)
            if not isinstance(stage_metrics, dict):
                continue
            cost = stage_metrics.get("cost")
            if (
                isinstance(cost, (int, float))
                and not isinstance(cost, bool)
                and math.isfinite(cost)
            ):
                known_costs.append(float(cost))
            elif cost is None:
                unknown_cost_calls += 1
    return {
        "mode": mode,
        "planned_turns": runs * len(CASES),
        "submitted_turns": len(records),
        "committed_turns": len(timings),
        "first_attempt_commit_rate": round(len(timings) / len(records), 4) if records else 0.0,
        "timeout_count": sum(1 for r in records if r["error"] in {"timeout", "provider_timeout"}),
        "known_cost_usd": round(sum(known_costs), 6) if known_costs else None,
        "unknown_cost_calls": unknown_cost_calls,
        "p90_observed_ms_for_committed": timings[math.ceil(len(timings) * 0.9) - 1]
        if timings
        else None,
        "records": records,
        "notes": "Smoke fixture, not a held-out semantic benchmark; unknown costs are not zero.",
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--runs", type=int, default=1)
    parser.add_argument("--allow-live", action="store_true")
    cfg = parser.parse_args()
    if not 1 <= cfg.runs <= 30 or not 1 <= cfg.port <= 65535:
        parser.error("--runs must be 1–30; --port must be 1–65535")
    result = run(cfg.port, cfg.runs, cfg.allow_live)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result["committed_turns"] != result["planned_turns"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
