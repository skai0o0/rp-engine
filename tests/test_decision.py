from rp_engine.decision import (
    apply_dynamic_updates,
    arbitrate_speakers,
    compute_speaker_score,
    compute_utility,
)
from rp_engine.world import _world, initial_state, plan_turn, project_turn
from rp_engine.worlds import load_world


def test_utility_formula_and_social_arbiter_bystander_filtering():
    world = _world()
    state = initial_state()
    # Put all three NPCs in kitchen so both direct and bystander rules apply.
    state["doors"]["kitchen_door"] = "open"
    state["positions"].update({"user": "kitchen", "alice": "kitchen", "celine": "kitchen"})

    utility = compute_utility(
        world["actors"]["bella"],
        {
            "goal_alignment": 0.9,
            "emotional_alignment": 0.8,
            "social_benefit": 0.4,
            "personal_cost": 0.1,
        },
        directly_addressed=True,
        open_questions_count=0,
    )
    # 0.35*0.9 + 0.30*0.8 + 0.20*0.4 + 0.15*0.9 = 0.77 + 0.06 direct bonus = 0.83
    assert utility == 0.83

    selected = [
        (
            "bella",
            {
                "intent": "reassure",
                "evidence_id": "e1.1",
                "is_preset": False,
                "directly_addressed": True,
            },
            {
                "npc_id": "bella",
                "intent": "reassure",
                "evidence_ids": ["e1.1"],
                "fact_ids": [],
                "scores": {
                    "goal_alignment": 0.8,
                    "emotional_alignment": 0.7,
                    "social_benefit": 0.6,
                    "personal_cost": 0.2,
                },
            },
        ),
        (
            "celine",
            {
                "intent": "ask",
                "evidence_id": "e1.1",
                "is_preset": False,
                "directly_addressed": False,
            },
            {
                "npc_id": "celine",
                "intent": "ask",
                "evidence_ids": ["e1.1"],
                "fact_ids": [],
                "scores": {
                    "goal_alignment": 0.8,
                    "emotional_alignment": 0.7,
                    "social_benefit": 0.7,
                    "personal_cost": 0.2,
                },
            },
        ),
        (
            "alice",
            {
                "intent": "listen",
                "evidence_id": "e1.1",
                "is_preset": False,
                "directly_addressed": False,
            },
            {
                "npc_id": "alice",
                "intent": "listen",
                "evidence_ids": ["e1.1"],
                "fact_ids": [],
                "scores": {
                    "goal_alignment": 0.1,
                    "emotional_alignment": 0.1,
                    "social_benefit": 0.1,
                    "personal_cost": 0.9,
                },
            },
        ),
    ]

    admitted, trace = arbitrate_speakers(
        world, state, selected, actor_memory_ids={"bella": ["mem_082"]}
    )
    admitted_ids = [row[0] for row in admitted]
    assert admitted_ids == ["bella", "celine"]
    by_id = {t["npc_id"]: t for t in trace}
    assert by_id["bella"]["selected"] is True and by_id["bella"]["memory_ids"] == ["mem_082"]
    assert by_id["celine"]["selected"] is True and by_id["celine"]["speaker_score"] >= 0.50
    assert by_id["alice"]["selected"] is False and by_id["alice"]["speaker_score"] < 0.50


def test_dynamic_updates_clamp_deltas_enforce_boundaries_and_keep_beliefs_unverified():
    world = _world()
    state = initial_state()
    state["doors"]["kitchen_door"] = "open"
    state["positions"]["user"] = "kitchen"

    # Large delta gets clamped to [-0.20, 0.20] and attenuated by Bella's emotional_regulation (0.65).
    applied = apply_dynamic_updates(
        world,
        state,
        "bella",
        {
            "npc_id": "bella",
            "evidence_ids": ["e1.1"],
            "emotion_deltas": [{"metric": "anger", "delta": -0.50}],
            "belief_proposals": [
                {"proposition": "Người chơi cố tình nói dối.", "confidence": 0.75}
            ],
            "new_questions": ["Người chơi có thật sự bận không?"],
        },
        is_preset=False,
    )
    # -0.20 * (1 - 0.5 * 0.65) = -0.135 -> round(0.615, 2) = 0.61 => -0.14
    assert applied == {"anger": -0.14}
    assert state["relationships"]["bella"]["anger"] == 0.61
    newest_belief = state["beliefs"]["bella"][-1]
    assert newest_belief["truth_status"] == "unverified"
    assert newest_belief["proposition"] == "Người chơi cố tình nói dối."
    assert any(
        q["text"] == "Người chơi có thật sự bận không?"
        for q in state["open_questions"]["bella"].values()
    )

    # Free-play Bella with anger >= 0.45 automatically keeps forbid_fully boundary.
    projected, cog = project_turn(
        state, [{"kind": "say", "target": "bella", "text": "Cậu tha thứ cho tôi đi nhé."}]
    )
    opt = cog["actors"][0]["options"][0]
    _, expr = plan_turn(
        projected,
        cog,
        {
            "candidates": [
                {
                    "npc_id": "bella",
                    "intent": opt["intent"],
                    "evidence_ids": opt["evidence_ids"],
                    "fact_ids": opt["fact_ids"],
                    "target_id": "user",
                    "cue": "Giữ ranh giới, chưa tha thứ ngay.",
                }
            ]
        },
    )
    assert "forgive_fully" in expr["steps"][0]["forbidden_outcomes"]


def test_forgive_fully_boundary_is_data_driven_not_actor_id_hardcoded():
    load_world("cafe_rain")
    state = initial_state("rainy_evening", world_id="cafe_rain")
    # Pick a non-Bella actor with high autonomy (linh: 0.85) and set high anger.
    state["relationships"]["linh"]["anger"] = 0.65
    state["positions"]["user"] = state["positions"]["linh"]
    projected, cog = project_turn(
        state, [{"kind": "say", "target": "linh", "text": "Cậu tha thứ cho tôi nhé."}]
    )
    opt = next(a for a in cog["actors"] if a["npc_id"] == "linh")["options"][0]
    _, expr = plan_turn(
        projected,
        cog,
        {
            "candidates": [
                {
                    "npc_id": "linh",
                    "intent": opt["intent"],
                    "evidence_ids": opt["evidence_ids"],
                    "fact_ids": opt["fact_ids"],
                    "target_id": "user",
                    "cue": "Vẫn giữ ranh giới, chưa tha thứ.",
                }
            ]
        },
    )
    assert "forgive_fully" in expr["steps"][0]["forbidden_outcomes"]


def test_three_tier_address_level_and_conversation_fairness():
    world = _world()
    state = initial_state()
    actor = world["actors"]["celine"]
    scores = {
        "goal_alignment": 0.6,
        "emotional_alignment": 0.6,
        "social_benefit": 0.6,
        "personal_cost": 0.4,
    }
    u_direct = compute_utility(actor, scores, address_level="direct", open_questions_count=0)
    u_group = compute_utility(actor, scores, address_level="group_broadcast", open_questions_count=0)
    u_over = compute_utility(actor, scores, address_level="overheard", open_questions_count=0)
    assert u_direct > u_group > u_over

    s_group = compute_speaker_score(
        actor,
        u_group,
        address_level="group_broadcast",
        recent_speak_count=0,
        open_questions_count=0,
    )
    s_over = compute_speaker_score(
        actor,
        u_over,
        address_level="overheard",
        recent_speak_count=0,
        open_questions_count=0,
    )
    assert s_group > s_over
    s_cooled = compute_speaker_score(
        actor,
        u_group,
        address_level="group_broadcast",
        recent_speak_count=0,
        open_questions_count=0,
        on_cooldown=True,
    )
    assert round(s_group - s_cooled, 2) == 0.15

    # Defensive handling when conversation key is absent in legacy/minimal state
    minimal_state = {k: v for k, v in state.items() if k != "conversation"}
    selected = [
        (
            "alice",
            {"intent": "respond", "is_preset": False, "address_level": "group_broadcast"},
            {"npc_id": "alice", "intent": "respond", "evidence_ids": ["e1.1"], "fact_ids": []},
        )
    ]
    admitted, trace = arbitrate_speakers(world, minimal_state, selected, actor_memory_ids={})
    assert [row[0] for row in admitted] == ["alice"]
    assert trace[0]["address_level"] == "group_broadcast"
