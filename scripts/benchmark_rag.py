"""Measure transient and durable memory retrieval on the same fixed corpus."""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from rp_engine.memory import retrieve_memories
from rp_engine.store import Store
from rp_engine.world import initial_state
from rp_engine.worlds import load_world

CASES = (
    ("alice", "Sao Bella cứ tránh mặt tôi?", "mem_082"),
    ("bella", "Ai giữ chìa khóa?", "qa_000"),
    ("alice", "Quán có chuyện gì?", None),
    ("celine", "sinh nhật chìa khóa", None),
)


def _fixture():
    state = initial_state()
    state["turn"] = 60
    for index in range(60):
        key_memory = index % 3 == 0
        title = "Bí mật chìa khóa" if key_memory else "Cuộc trò chuyện tại quán"
        question = "Ai giữ chìa khóa?" if key_memory else "Quán có chuyện gì?"
        state["memories"][f"qa_{index:03}"] = {
            "content": f"{title} lượt {index}",
            "witnesses": ["bella" if index % 2 == 0 else "alice"],
            "retrieval_questions": [question],
            "turn": index,
            "importance": 0.5,
            "emotional_intensity": 0.4,
            "recall_strength": 1.0,
        }
    return state


def _measure(world, state, ranker, trace, runs):
    result = []
    for actor, query, target in CASES:
        latencies, paths, cold, hits = [], Counter(), [], []
        for _ in range(runs):
            trace_count = len(trace)
            start = perf_counter()
            hits = retrieve_memories(
                world, state, actor, query, limit=5, recent_limit=0, ranker=ranker
            )
            elapsed = (perf_counter() - start) * 1000
            if len(trace) > trace_count:
                path = trace[-1]["path"]
            else:
                path = "transient" if ranker is None else "empty_acl"
            paths[path] += 1
            if path == "sync":
                cold.append(round(elapsed, 3))
            else:
                latencies.append(elapsed)
        ids = [hit["id"] for hit in hits]
        leaks = [
            memory_id for memory_id in ids if actor not in state["memories"][memory_id]["witnesses"]
        ]
        ordered = sorted(latencies)
        result.append(
            {
                "actor": actor,
                "query": query,
                "ids": ids,
                "target": target,
                "target_in_top5": target in ids if target else None,
                "acl_violations": leaks,
                "paths": dict(paths),
                "cold_sync_ms": cold,
                "median_ms": round(median(ordered), 3) if ordered else None,
                "p95_ms": round(ordered[(95 * len(ordered) + 99) // 100 - 1], 3)
                if ordered
                else None,
            }
        )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=int, default=20)
    parser.add_argument("--embedding", choices=["local", "onnx"], default="local")
    options = parser.parse_args()
    if not 2 <= options.runs <= 100:
        parser.error("--runs must be 2–100")
    os.environ["RP_EMBEDDING_MODE"] = options.embedding

    world, state = load_world("house"), _fixture()
    with TemporaryDirectory() as temp:
        store = Store(Path(temp) / "memory-benchmark.sqlite3")
        session = store.create_session("golden", state)
        trace = []
        ranker = store.memory_index.for_snapshot(
            session["branch_id"], session["version"], state, world, trace=trace
        )
        transient = _measure(world, state, None, [], options.runs)
        persistent = _measure(world, state, ranker, trace, options.runs)
    profiles = sorted(
        {(row["provider"], row["model"], row["dimensions"]) for row in trace if "provider" in row}
    )
    print(
        json.dumps(
            {
                "memories": len(state["memories"]),
                "runs_per_query": options.runs,
                "requested_embedding": options.embedding,
                "effective_profiles": [
                    {"provider": provider, "model": model, "dimensions": dim}
                    for provider, model, dim in profiles
                ],
                "transient": transient,
                "persistent": persistent,
            },
            indent=2,
        )
    )
    if not any(row["paths"].get("read") for row in persistent) or any(
        row["acl_violations"] or row["target_in_top5"] is False for row in persistent
    ):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
