from copy import deepcopy

from rp_engine.memory import (
    apply_memory_decay,
    recent_witnessed_dialogue,
    record_turn_memories,
    retrieve_memories,
)
from rp_engine.world import _world, initial_state


def test_knowledge_acl_isolates_memories_from_unwitnessed_npcs():
    world = _world()
    state = initial_state()
    state["memories"]["mem_kitchen_secret"] = {
        "content": "Bella nói mẹ của người chơi phải nhập viện đột xuất.",
        "witnesses": ["user", "bella"],
        "retrieval_questions": ["Mẹ của người chơi nhập viện lúc nào?"],
        "turn": 2,
        "importance": 0.9,
        "emotional_intensity": 0.8,
        "recall_strength": 1.0,
    }

    bella_mems = retrieve_memories(world, state, "bella", "sinh nhật nhập viện")
    celine_mems = retrieve_memories(world, state, "celine", "sinh nhật nhập viện")
    alice_mems = retrieve_memories(world, state, "alice", "sinh nhật nhập viện")

    assert [m["id"] for m in bella_mems] == ["mem_kitchen_secret", "mem_082"]
    assert [m["id"] for m in alice_mems] == ["mem_082"]
    assert celine_mems == []


def test_fts5_ranking_and_episodic_turn_recording_respect_witnesses():
    world = _world()
    state = initial_state()
    state["turn"] = 1
    state["positions"]["user"] = "kitchen"

    record_turn_memories(
        world,
        state,
        user_entries=[
            {"kind": "say", "text": "Hôm nay cậu nấu canh chua à?", "witnesses": ["bella"]},
        ],
        npc_steps=[
            {
                "step_id": "s1.1",
                "speaker_id": "bella",
                "speaker": "Bella",
                "audience_ids": ["user"],
                "facts": [],
            }
        ],
        npc_texts={"s1.1": "Ừ, tôi đang nấu canh chua cho bữa tối."},
    )

    state["turn"] = 2
    state["positions"]["user"] = "living_room"
    record_turn_memories(
        world,
        state,
        user_entries=[
            {"kind": "emote", "text": "ngồi xuống ghế sofa", "witnesses": ["alice"]},
        ],
        npc_steps=[],
        npc_texts={},
    )

    bella_hits = retrieve_memories(world, state, "bella", "canh chua bữa tối")
    assert any("canh chua" in hit["content"] for hit in bella_hits)
    assert all("sofa" not in hit["content"] for hit in bella_hits)

    alice_hits = retrieve_memories(world, state, "alice", "canh chua")
    assert all("canh chua" not in hit["content"] for hit in alice_hits)

    assert len(recent_witnessed_dialogue(state, "bella")) == 2
    assert len(recent_witnessed_dialogue(state, "celine")) == 0

    before_strength = state["memories"]["mem_t1_n1"]["recall_strength"]
    before_v01 = deepcopy(state["memories"]["mem_082"])
    apply_memory_decay(state, 5 * 86400)
    assert state["memories"]["mem_t1_n1"]["recall_strength"] < before_strength
    assert state["memories"]["mem_082"] == before_v01
