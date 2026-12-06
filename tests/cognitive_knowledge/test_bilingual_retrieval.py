from copy import deepcopy

import pytest

from rp_engine.knowledge import route_cognitive_knowledge
from rp_engine.world import initial_state
from rp_engine.worlds import load_world
from scripts.benchmark_knowledge import benchmark


def test_held_out_bilingual_retrieval_and_event_metadata():
    report = benchmark()
    assert set(report["by_language"]) == {"vi-VN", "en-US"}
    for language in report["by_language"].values():
        assert language["labelled"] == 4
        assert language["recall_at_3"] == 1.0
        assert language["filter_violations"] == 0
    assert all(row["reference_tokens_est"] <= 1200 for row in report["cases"])
    polite_vi = next(row for row in report["cases"] if row["case"] == "polite_deferral_vi")
    assert polite_vi["rank"] is not None and polite_vi["rank"] <= 3
    assert polite_vi["retrieved"][polite_vi["rank"] - 1] == "vi_prag_de_tinh_sau"


@pytest.mark.parametrize("mismatch", [
    None,
    ("actor_ids", ["bella"]),
    ("event_kinds", ["emote"]),
    ("genre_ids", ["mystery"]),
    ("known_fact_ids", ["missing_fact"]),
    ("world_ids", ["cafe_rain"]),
])
def test_metadata_rejects_top_lexical_match_before_ranking(mismatch):
    query = "Mysterious copper compass near midnight"
    state = initial_state()
    world = load_world("house")
    meta = {
        "actor_ids": ["alice"], "event_kinds": ["say"], "genre_ids": ["slice_of_life"],
        "known_fact_ids": ["birthday_missed"], "world_ids": ["house"],
    }
    if mismatch:
        meta[mismatch[0]] = mismatch[1]
    record = {
        "id": "qa_metadata_only", "domain": "situations", "status": "approved",
        "scope": "simulator_reference", "summary": "QA reference for filters", "quality_score": 1.0,
        "retrieval_terms_en": [query], "event_kinds": ["say"], "retrieval_filters": meta,
    }
    evidence = {"alice": [{"id": "e1.1", "kind": "say", "text": query}]}
    unmodified = deepcopy(state)
    result = route_cognitive_knowledge(world, state, evidence, extra_records=[record])
    assert (record["id"] in result["per_actor_reference_ids"]["alice"]) is (mismatch is None)
    assert (record["id"] in result["retrieved_reference_ids"]) is (mismatch is None)
    assert state == unmodified
    assert result["bundle"]["policies"]
