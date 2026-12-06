"""Comprehensive multi-NPC group chat & Vietnamese prose parsing regression tests."""

from __future__ import annotations

import asyncio
import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from rp_engine.config import load_policy
from rp_engine.contracts import TurnRequest
from rp_engine.decision import arbitrate_speakers, compute_speaker_score
from rp_engine.living import is_speaker_on_cooldown
from rp_engine.parser import parse_free_text
from rp_engine.service import MockBackend, TurnService
from rp_engine.store import Store
from rp_engine.world import (
    ProposalError,
    initial_state,
    mock_proposal,
    plan_turn,
    project_turn,
)
from rp_engine.worlds import load_world

FIXTURE_WORLD = Path(__file__).resolve().parent / "fixtures" / "campus_life_nem.json"


@pytest.fixture
def campus_env(tmp_path, monkeypatch):
    custom_dir = tmp_path / "custom_worlds"
    custom_dir.mkdir(parents=True)
    shutil.copy2(FIXTURE_WORLD, custom_dir / "campus_life_nem.json")
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(custom_dir))
    monkeypatch.setenv("RP_EMBEDDING_MODE", "local")
    world = load_world("campus_life_nem")
    state = initial_state("noon_hangout", world_id="campus_life_nem")
    return world, state, tmp_path


def test_complex_multi_npc_unquoted_and_quoted_campus_life_nem(campus_env):
    world, state, tmp_path = campus_env
    assert state["actor_status"]["minh_thu"] == "awake"
    assert state["actor_status"]["ngoc_anh"] == "busy"

    unquoted_raw = (
        "*vẫy tay với Thư rồi nhìn sang Ánh* "
        "(Mình hơi đói bụng) "
        "Chào Thư và Ánh, trưa nay ăn cơm sườn chưa?"
    )
    quoted_raw = (
        "*vẫy tay với Thư rồi nhìn sang Ánh* "
        "(Mình hơi đói bụng) "
        '"Chào Thư và Ánh, trưa nay ăn cơm sườn chưa?"'
    )
    for raw in (unquoted_raw, quoted_raw):
        thoughts: list[str] = []
        segs = parse_free_text(raw, world, state, private_thoughts=thoughts)
        assert thoughts == ["Mình hơi đói bụng"]
        assert [s["kind"] for s in segs] == ["emote", "say"]
        assert segs[0]["target"] == "minh_thu"
        assert segs[0]["targets"] == ["minh_thu", "ngoc_anh"]
        assert segs[1]["target"] == "minh_thu"
        assert segs[1]["targets"] == ["minh_thu", "ngoc_anh"]
        assert "modality" not in segs[1]

        projected, cog = project_turn(state, segs)
        assert [ev["outcome"] for ev in cog["events"]] == ["ok", "ok"]
        actor_map = {a["npc_id"]: a for a in cog["actors"]}
        # Both awake Minh Thư and busy Ngọc Ánh perceive with direct address_level,
        # while Trúc Vy in library is strictly isolated.
        assert set(actor_map) == {"minh_thu", "ngoc_anh"}
        assert "truc_vy" not in actor_map
        for aid in ("minh_thu", "ngoc_anh"):
            assert actor_map[aid]["address_level"] == "direct"
            assert actor_map[aid]["directly_addressed"] is True
            assert [ev["kind"] for ev in actor_map[aid]["evidence"]] == ["emote", "say"]

        prospective, expr = plan_turn(projected, cog, mock_proposal(cog))
        step_ids = [st["speaker_id"] for st in expr["steps"]]
        assert set(step_ids) == {"minh_thu", "ngoc_anh"}
        for st in expr["steps"]:
            assert [he["kind"] for he in st["heard_events"]] == ["emote", "say"]
            assert st["heard_speech"]["text"] == "Chào Thư và Ánh, trưa nay ăn cơm sườn chưa?"
        # Private thought leak check across every projection/plan artifact.
        dump = json.dumps((segs, cog, expr, prospective), ensure_ascii=False)
        assert "Mình hơi đói bụng" not in dump

    # End-to-end TurnService submit with unquoted free text & MockBackend (max 2 LLM calls)
    store = Store(tmp_path / "campus.sqlite3")
    session = store.create_session("noon_hangout", state)
    service = TurnService(store, MockBackend())

    async def run():
        claim = service.submit(
            session["id"],
            TurnRequest(
                client_request_id="multi-npc-1",
                expected_state_version=0,
                branch_id=session["branch_id"],
                raw_text=unquoted_raw,
            ),
        )
        await asyncio.gather(*service.tasks)
        return store.generation(session["id"], claim["id"]), store.session(session["id"])

    gen, updated = asyncio.run(run())
    assert gen["status"] == "committed"
    assert gen["api_calls"] == 2
    npc_speakers = {m["speaker_id"] for m in updated["messages"] if m["kind"] == "npc"}
    assert npc_speakers == {"minh_thu", "ngoc_anh"}
    assert "Mình hơi đói bụng" not in json.dumps(updated, ensure_ascii=False)


def test_homograph_and_short_name_collision_guards(campus_env):
    world, state, _ = campus_env
    # "Chào anh", "anh ấy", "*nhìn ánh mắt Thư*", "ánh đèn" must NOT match ngoc_anh.
    for prose in (
        '"Chào anh, khỏe không?"',
        '"Anh ấy đi đâu rồi?"',
        "*nhìn ánh mắt Thư*",
        '"Ánh đèn ngoài kia sáng quá"',
    ):
        segs = parse_free_text(prose, world, state)
        all_targets = [
            t
            for s in segs
            for t in [*(s.get("targets") or []), *([s["target"]] if s.get("target") else [])]
        ]
        assert "ngoc_anh" not in all_targets, (prose, segs)

    # Capitalized / vocative "Ánh" DOES match ngoc_anh.
    for addressed in ('"Chào Ánh!"', '"Ánh ơi, ăn cơm chưa?"', '"ánh ơi, ăn cơm chưa?"'):
        segs = parse_free_text(addressed, world, state)
        assert segs[0].get("target") == "ngoc_anh", (addressed, segs)

    # 1-token homograph "Minh" in cafe_rain must NOT match "chứng minh" or "bình minh".
    cafe_world = load_world("cafe_rain")
    cafe_state = initial_state("rainy_evening", world_id="cafe_rain")
    assert parse_free_text('"Đừng bắt tôi chứng minh điều đó."', cafe_world, cafe_state) == [
        {"kind": "say", "text": "Đừng bắt tôi chứng minh điều đó."}
    ]
    assert parse_free_text('"Bình minh lên rồi."', cafe_world, cafe_state) == [
        {"kind": "say", "text": "Bình minh lên rồi."}
    ]
    assert parse_free_text('"Chào Minh!"', cafe_world, cafe_state) == [
        {"kind": "say", "target": "minh", "text": "Chào Minh!"}
    ]

    # Ambiguous derived short names (two actors ending in "Thư") must NOT auto-alias "Thư".
    ambig_world = deepcopy(world)
    ambig_world["actors"]["anh_thu"] = deepcopy(ambig_world["actors"]["minh_thu"])
    ambig_world["actors"]["anh_thu"]["name"] = "Anh Thư"
    ambig_state = deepcopy(state)
    ambig_state["positions"]["anh_thu"] = "nem_room"
    ambig_segs = parse_free_text('"Thư ơi!"', ambig_world, ambig_state)
    assert "target" not in ambig_segs[0]


def test_group_broadcast_busy_attention_whisper_filter_and_cooldown(campus_env):
    world, state, _ = campus_env
    # Unaddressed broadcast in nem_room: both awake Minh Thư and busy Ngọc Ánh attend & speak.
    segs = parse_free_text("Hai bà ăn trưa chưa?", world, state, allow_unquoted_speech=True)
    assert segs == [{"kind": "say", "text": "Hai bà ăn trưa chưa?"}]

    projected, cog = project_turn(state, segs)
    by_id = {a["npc_id"]: a for a in cog["actors"]}
    assert set(by_id) == {"minh_thu", "ngoc_anh"}
    assert by_id["minh_thu"]["address_level"] == "group_broadcast"
    assert by_id["ngoc_anh"]["address_level"] == "group_broadcast"
    # Group broadcast does NOT force-interrupt busy Ngọc Ánh's running activity task.
    assert projected["activity_tasks"]["ngoc_anh"]["status"] == "running"

    prospective, expr = plan_turn(projected, cog, mock_proposal(cog))
    assert {st["speaker_id"] for st in expr["steps"]} == {"minh_thu", "ngoc_anh"}
    # Admitted group_broadcast speakers MUST receive cooldown!
    assert is_speaker_on_cooldown(prospective, "minh_thu") is True
    assert is_speaker_on_cooldown(prospective, "ngoc_anh") is True

    # Unaddressed whisper (~0.430 engagement) is filtered out for busy Ngọc Ánh (distraction=0.488).
    whisper_segs = parse_free_text('*thì thầm* "Nói nhỏ thôi."', world, state)
    _, whisper_cog = project_turn(state, whisper_segs)
    whisper_actors = {a["npc_id"] for a in whisper_cog["actors"]}
    assert "minh_thu" in whisper_actors
    assert "ngoc_anh" not in whisper_actors


def test_combined_interact_and_say_acl_and_forbidden_outcomes(campus_env):
    world, state, _ = campus_env
    # minh_thu has unknown physical consent -> unconfirmed -> both
    # accept_physical_contact and treat_emotion_as_consent forbidden outcomes.
    segs = parse_free_text('*nắm tay Thư* "Thư ơi đừng đi mà"', world, state)
    assert segs[0]["kind"] == "interact" and segs[0]["target"] == "minh_thu"
    assert segs[1]["kind"] == "say" and segs[1]["target"] == "minh_thu"

    projected, cog = project_turn(state, segs)
    thu = next(a for a in cog["actors"] if a["npc_id"] == "minh_thu")
    ask_opt = next(o for o in thu["options"] if o["intent"] == "ask")
    assert ask_opt["evidence_ids"] == ["e1.2"]  # Only say event supports ask!

    # Attempting to cite interact e1.1 under "ask" must be rejected.
    with pytest.raises(ProposalError, match="invalid_intent"):
        plan_turn(
            projected,
            cog,
            {
                "candidates": [
                    {
                        "npc_id": "minh_thu",
                        "intent": "ask",
                        "evidence_ids": ["e1.2", "e1.1"],
                        "fact_ids": [],
                    }
                ]
            },
        )

    # Selecting respond across [e1.2, e1.1] MUST preserve interact's forbidden_outcomes.
    _, expr = plan_turn(
        projected,
        cog,
        {
            "candidates": [
                {
                    "npc_id": "minh_thu",
                    "intent": "respond",
                    "evidence_ids": ["e1.2", "e1.1"],
                    "fact_ids": [],
                }
            ]
        },
    )
    thu_step = next(st for st in expr["steps"] if st["speaker_id"] == "minh_thu")
    assert "accept_physical_contact" in thu_step["forbidden_outcomes"]
    assert "treat_emotion_as_consent" in thu_step["forbidden_outcomes"]


def test_mixed_reachability_and_cross_room_isolation(campus_env):
    _, state, _ = campus_env
    # Mixed targets: minh_thu (nem_room) + truc_vy (library)
    _, cog = project_turn(
        state,
        [{"kind": "say", "target": "minh_thu", "targets": ["minh_thu", "truc_vy"], "text": "Chào Thư và Vy!"}],
    )
    assert cog["events"][0]["outcome"] == "ok"
    actor_map = {a["npc_id"]: a for a in cog["actors"]}
    assert actor_map["minh_thu"]["address_level"] == "direct"
    assert actor_map["ngoc_anh"]["address_level"] == "overheard"
    assert "truc_vy" not in actor_map

    # All targets unreachable -> outcome == "unreachable"
    _, unreach_cog = project_turn(
        state,
        [{"kind": "say", "target": "truc_vy", "text": "Chào Vy!"}],
    )
    assert unreach_cog["events"][0]["outcome"] == "unreachable"
    assert unreach_cog["actors"] == []


def test_conversation_state_and_policy_sync(campus_env):
    world, state, _ = campus_env
    arbiter_cfg = load_policy("decision_rules")["social_arbiter"]
    assert arbiter_cfg["cooldown_penalty"] == 0.15
    assert arbiter_cfg["bystander_threshold"] == 0.43
    assert arbiter_cfg["max_speakers"] == 3

    # Turn 1: direct to minh_thu only -> minh_thu speaks, ngoc_anh is overheard (not speaking if low score)
    segs1 = [{"kind": "say", "target": "minh_thu", "text": "Thư ăn cơm chưa?"}]
    p1, c1 = project_turn(state, segs1)
    s1, _ = plan_turn(
        p1,
        c1,
        {
            "candidates": [
                {
                    "npc_id": "minh_thu",
                    "intent": "respond",
                    "evidence_ids": ["e1.1"],
                    "fact_ids": [],
                }
            ]
        },
    )
    assert s1["conversation"]["last_speaker_id"] == "minh_thu"
    assert s1["conversation"]["turns_since_spoke"]["minh_thu"] == 0
    assert s1["conversation"]["turns_since_spoke"]["ngoc_anh"] == 1

    # Turn 2: direct to ngoc_anh, but cognition drops ngoc_anh -> pending_addressed_ids records ngoc_anh
    segs2 = [{"kind": "say", "target": "ngoc_anh", "text": "Ánh ơi, file Excel sao rồi?"}]
    p2, c2 = project_turn(s1, segs2)
    s2, _ = plan_turn(p2, c2, {"candidates": []})
    assert "ngoc_anh" in s2["conversation"]["pending_addressed_ids"]
    assert s2["conversation"]["turns_since_spoke"]["ngoc_anh"] == 2
    assert s2["conversation"]["last_speaker_id"] == "user"

    # Pending addressed + turns_since_spoke >= 2 boosts speaker score in compute_speaker_score
    base = compute_speaker_score(
        world["actors"]["ngoc_anh"],
        0.55,
        address_level="group_broadcast",
        recent_speak_count=0,
        open_questions_count=0,
    )
    boosted = compute_speaker_score(
        world["actors"]["ngoc_anh"],
        0.55,
        address_level="group_broadcast",
        recent_speak_count=0,
        open_questions_count=0,
        turns_since_spoke=2,
        pending_addressed=True,
    )
    assert boosted > base

    # max_speakers honors decision_rules.yaml (3)
    selected = [
        ("minh_thu", {"intent": "respond", "is_preset": False, "address_level": "direct"}, {"npc_id": "minh_thu", "intent": "respond", "evidence_ids": ["e1.1"], "fact_ids": []}),
        ("ngoc_anh", {"intent": "respond", "is_preset": False, "address_level": "direct"}, {"npc_id": "ngoc_anh", "intent": "respond", "evidence_ids": ["e1.1"], "fact_ids": []}),
        ("truc_vy", {"intent": "respond", "is_preset": False, "address_level": "direct"}, {"npc_id": "truc_vy", "intent": "respond", "evidence_ids": ["e1.1"], "fact_ids": []}),
    ]
    s_all = deepcopy(state)
    s_all["positions"]["truc_vy"] = "nem_room"
    admitted, _ = arbitrate_speakers(world, s_all, selected, actor_memory_ids={})
    assert len(admitted) == arbiter_cfg["max_speakers"]


def test_preposition_lowercase_homograph_and_multi_target_volume_regression(campus_env):
    world, state, _ = campus_env

    # Preposition + lowercase noun collocation ("với ánh mắt" / "với ánh nắng")
    # must NOT falsely target ngoc_anh.
    emote_segs = parse_free_text("*nhìn Thư với ánh mắt buồn*", world, state)
    assert emote_segs == [
        {"kind": "emote", "text": "nhìn Thư với ánh mắt buồn", "target": "minh_thu"}
    ]
    say_segs = parse_free_text('"Nói với ánh mắt dịu dàng"', world, state)
    assert say_segs == [{"kind": "say", "text": "Nói với ánh mắt dịu dàng"}]

    # Multi-target volume modifier (*thì thầm với Thư và Ánh* "...") must
    # attach volume="whisper" AND preserve both targets on the say segment.
    whisper_segs = parse_free_text('*thì thầm với Thư và Ánh* "Nói nhỏ nhé"', world, state)
    assert whisper_segs == [
        {
            "kind": "say",
            "text": "Nói nhỏ nhé",
            "volume": "whisper",
            "target": "minh_thu",
            "targets": ["minh_thu", "ngoc_anh"],
        }
    ]


def test_decision_retry_on_combined_interact_and_say_preserves_acl_and_forbidden(campus_env):
    world, state, _ = campus_env
    segs = parse_free_text('*nắm tay Thư* "Thư ơi đừng đi mà"', world, state)
    projected, cog = project_turn(state, segs)

    proposal = {
        "candidates": [
            {
                "npc_id": "minh_thu",
                "intent": "respond",
                "evidence_ids": ["e1.2", "e1.1"],
                "fact_ids": [],
            }
        ]
    }
    _, expr_retry = plan_turn(
        projected,
        cog,
        proposal,
        exclude_action_ids=["minh_thu:respond"],
        decision_seed=42,
        decision_temperature=0.5,
    )
    step = next(st for st in expr_retry["steps"] if st["speaker_id"] == "minh_thu")
    # Retry MUST stay within interact's allowed intents (decline/reassure) and NEVER pick ask/acknowledge/explain/listen.
    assert step["intent"] in {"decline", "reassure"}
    assert "accept_physical_contact" in step["forbidden_outcomes"]
    assert "treat_emotion_as_consent" in step["forbidden_outcomes"]
    assert step["heard_speech"]["event_id"] == "e1.2"
    # Verify scored_opts had no duplicate action_ids (deterministic softmax metadata).
    probs = expr_retry["decision_meta"]["minh_thu"]["probabilities"]
    assert set(probs) <= {"minh_thu:decline", "minh_thu:reassure"}


