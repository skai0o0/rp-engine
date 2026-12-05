import math

from hypothesis import given, settings
from hypothesis import strategies as st

from rp_engine.decision import sample_candidate_softmax
from rp_engine.memory import apply_memory_decay, retrieve_memories
from rp_engine.simulation import (
    advance_needs,
    apply_emotion_decay,
    apply_relationship_delta,
    ensure_simulation_state,
    update_belief_confidence,
)
from rp_engine.world import initial_state, plan_turn, project_turn
from rp_engine.worlds import load_world


@given(thought_body=st.text(alphabet="abcdefghijklmnopqrstuvwxyzàáảãạ ", min_size=10, max_size=40))
@settings(max_examples=25, deadline=None)
def test_prop_private_thought_never_leaks_to_events_or_context(thought_body: str):
    canary = f"secretthought {thought_body.strip()}"
    state = initial_state("golden")
    proj, cog = project_turn(
        state,
        [
            {"kind": "thought", "text": canary},
            {"kind": "say", "target": "alice", "text": "Chào Alice, hôm nay sao rồi?"},
        ],
    )
    assert canary not in str(cog)
    assert all(ev["kind"] != "thought" for ev in proj["_turn"]["commit_events"])
    assert canary not in str(proj["_turn"]["commit_events"])
    new_state, expr = plan_turn(
        proj,
        cog,
        {
            "candidates": [
                {
                    "npc_id": "alice",
                    "intent": cog["actors"][0]["options"][0]["intent"],
                    "evidence_ids": cog["actors"][0]["options"][0]["evidence_ids"],
                    "fact_ids": cog["actors"][0]["options"][0]["fact_ids"],
                }
            ]
        },
    )
    assert canary not in str(new_state)
    assert canary not in str(expr["steps"])


@given(
    elapsed=st.integers(min_value=0, max_value=200_000),
    anger0=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    trust_delta=st.floats(min_value=-1.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    belief_sig=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    reliability=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=40, deadline=None)
def test_prop_simulation_updates_always_bounded_and_finite(
    elapsed: int,
    anger0: float,
    trust_delta: float,
    belief_sig: float,
    reliability: float,
):
    world = load_world("house")
    state = initial_state("golden")
    ensure_simulation_state(world, state)
    state["emotions"]["bella"]["anger"] = anger0
    apply_emotion_decay(world, state, elapsed)
    for val in state["emotions"]["bella"].values():
        assert math.isfinite(val) and 0.0 <= val <= 1.0

    advance_needs(state, elapsed)
    for val in state["needs"]["bella"].values():
        assert math.isfinite(val) and 0.0 <= val <= 1.0

    edge = state["relationship_graph"]["bella->user"]
    apply_relationship_delta(edge, "trust", trust_delta)
    assert 0.0 <= edge["trust"] <= 1.0

    conf = update_belief_confidence(0.5, belief_sig, reliability)
    assert math.isfinite(conf) and 0.0 <= conf <= 1.0

    apply_memory_decay(state, elapsed)
    for mem in state["memories"].values():
        if "recall_strength" in mem:
            assert 0.05 <= mem["recall_strength"] <= 1.0


@given(
    u1=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    u2=st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False),
    temp=st.floats(min_value=0.0, max_value=0.5, allow_nan=False, allow_infinity=False),
)
@settings(max_examples=40, deadline=None)
def test_prop_softmax_probabilities_sum_to_one(u1: float, u2: float, temp: float):
    _, meta = sample_candidate_softmax(
        [{"action_id": "a", "utility": u1}, {"action_id": "b", "utility": u2}],
        temperature=temp,
        max_gap=1.0,
        seed=123,
    )
    total = sum(meta["probabilities"].values())
    assert abs(total - 1.0) < 1e-4


@given(query=st.text(alphabet="abcdefghijklmnopqrstuvwxyzàáảãạ ", min_size=1, max_size=30))
@settings(max_examples=30, deadline=None)
def test_prop_memory_acl_never_leaks_unwitnessed_memories(query: str):
    world = load_world("house")
    state = initial_state("golden")
    state["memories"]["secret_mem"] = {
        "content": f"Bí mật riêng của Alice {query}",
        "witnesses": ["alice"],
        "turn": 1,
        "recall_strength": 1.0,
    }
    celine_hits = retrieve_memories(world, state, "celine", query)
    assert all(m["id"] != "secret_mem" for m in celine_hits)
