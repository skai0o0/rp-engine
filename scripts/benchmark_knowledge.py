"""Evaluate Vietnamese and English held-out queries against the production L7 router."""

import json
from pathlib import Path
from statistics import median
from time import perf_counter

from rp_engine.knowledge import load_knowledge_bundle, route_cognitive_knowledge
from rp_engine.memory import fold_vi
from rp_engine.world import initial_state
from rp_engine.worlds import load_world

CASES = Path(__file__).resolve().parents[1] / "tests/cognitive_knowledge/retrieval_cases.json"


def benchmark() -> dict:
    cases = json.loads(CASES.read_text(encoding="utf-8"))
    corpus = load_knowledge_bundle()
    indexed = {
        fold_vi(text)
        for record in [*corpus["records"], *corpus["contrastive"]]
        for text in (
            record["summary"], *record.get("triggers", []), *record.get("retrieval_terms_en", [])
        )
    }
    state, world = initial_state(), load_world("house")
    measurements = []
    for case in cases:
        if fold_vi(case["text"]) in indexed:
            raise ValueError(f"Held-out query indexed: {case['case']}")
        evidence = {"alice": [{"id": "held-out", "kind": case["kind"], "text": case["text"]}]}
        start = perf_counter()
        result = route_cognitive_knowledge(world, state, evidence)
        elapsed = (perf_counter() - start) * 1000
        ids = result["per_actor_reference_ids"]["alice"]
        expected = case.get("expected")
        rank = ids.index(expected) + 1 if expected in ids else None
        measurements.append({
            **case, "retrieved": ids, "rank": rank, "filter_violation": case.get("forbidden") in ids,
            "bundle_filter_violation": case.get("forbidden") in result["retrieved_reference_ids"],
            "latency_ms": round(elapsed, 3), "reference_tokens_est": result["tokens_est"],
        })
    by_language = {}
    for language in sorted({row["language"] for row in measurements}):
        rows = [row for row in measurements if row["language"] == language]
        labelled = [row for row in rows if "expected" in row]
        by_language[language] = {
            "cases": len(rows), "labelled": len(labelled),
            "recall_at_3": sum(row["rank"] is not None for row in labelled) / len(labelled),
            "mrr_at_3": round(sum(1.0 / row["rank"] for row in labelled if row["rank"]) / len(labelled), 3),
            "filter_violations": sum(row["filter_violation"] or row["bundle_filter_violation"] for row in rows),
            "median_latency_ms": round(median(row["latency_ms"] for row in rows), 3),
        }
    return {"knowledge_version": corpus["manifest"]["knowledge_version"], "by_language": by_language, "cases": measurements}


if __name__ == "__main__":
    print(json.dumps(benchmark(), ensure_ascii=True, indent=2))
