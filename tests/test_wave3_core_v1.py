import asyncio
import json
import sqlite3
from copy import deepcopy

import httpx
import pytest
from fastapi.testclient import TestClient

from rp_engine import memory
from rp_engine.acc import compile_acc_stage, validate_acc_entry
from rp_engine.api import create_app
from rp_engine.budget import apply_cognition_budget, apply_expression_budget
from rp_engine.config import (
    load_all_policies,
    load_character_pack,
    load_engine_config,
    policy_versions_summary,
)
from rp_engine.contracts import ExpressionOutput
from rp_engine.decision import (
    apply_dynamic_updates,
    compute_speaker_score,
    sample_candidate_softmax,
)
from rp_engine.knowledge import (
    reduce_post_cognition_appraisal,
    resolve_permission,
    route_cognitive_knowledge,
)
from rp_engine.living import (
    advance_living_world,
    ensure_living_state,
    interrupt_actor_activity,
    is_speaker_on_cooldown,
    resume_paused_activities,
    set_speaker_cooldown,
)
from rp_engine.memory import (
    MEMORY_HALF_LIVES_SECONDS,
    apply_memory_decay,
    embedding_status,
    reinforce_memories,
    retrieve_memories,
)
from rp_engine.providers import build_provider
from rp_engine.questions import (
    QUESTION_BANK,
    build_pre_retrieval_queries,
    question_priority,
    resolve_question,
)
from rp_engine.service import MockBackend, Result, TurnError, render_batch
from rp_engine.simulation import (
    SOURCE_RELIABILITY,
    advance_needs,
    apply_emotion_decay,
    apply_relationship_delta,
    compute_pad,
    ensure_simulation_state,
    propagate_npc_beliefs,
    update_belief_confidence,
)
from rp_engine.world import initial_state, plan_turn, project_turn
from rp_engine.worlds import clear_world_cache, load_world


def _wait_gen(client: TestClient, sid: str, gid: str) -> dict:
    with client.stream("GET", f"/api/v1/sessions/{sid}/generations/{gid}/stream") as resp:
        assert resp.status_code == 200
        for _ in resp.iter_lines():
            pass
    return client.get(f"/api/v1/sessions/{sid}/generations/{gid}").json()


def test_01_yaml_policies_engine_config_and_character_pack(tmp_path, monkeypatch):
    cfg = load_engine_config()
    assert cfg["api_budget"]["max_llm_calls_per_generation"] == 2
    assert cfg["embedding"]["onnx_model"] == "intfloat/multilingual-e5-small"
    policies = load_all_policies()
    assert set(policies) == {
        "authority",
        "action_registry",
        "perception_rules",
        "decision_rules",
        "validation_rules",
    }
    assert policies["authority"]["commit_authority"]["allow_llm_direct_state_write"] is False
    versions = policy_versions_summary()
    assert versions["engine_schema"] >= 1 and versions["authority"] >= 1

    pack = load_character_pack("bella")
    assert pack["character_id"] == "bella" and pack["name"] == "Bella"
    assert "CHỊ" in pack["voice_examples"].upper() or "Bella" in pack["soul"]
    assert len(pack["skills"]) == 2
    assert pack["boundary_thresholds"]["physical_contact"]["require_explicit_consent"] is True

    # World referencing `"character_pack": "bella"` hydrates cleanly without mutating overrides.
    custom_worlds = tmp_path / "worlds"
    custom_worlds.mkdir()
    (custom_worlds / "pack_house.json").write_text(
        json.dumps(
            {
                "id": "pack_house",
                "name": "Pack Test",
                "clock_seconds": 68400,
                "player": {"id": "user", "name": "Bạn"},
                "locations": {"kitchen": {"name": "Nhà bếp"}},
                "edges": [],
                "doors": {},
                "scenarios": {"default": {}},
                "positions": {"user": "kitchen", "bella": "kitchen"},
                "actors": {
                    "bella": {
                        "character_pack": "bella",
                        "voice": "Giọng tùy chỉnh ưu tiên hơn pack.",
                    }
                },
                "relationships": {
                    "bella": {"anger": 0.2, "trust": 0.8, "concern": 0.1, "curiosity": 0.4}
                },
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(custom_worlds))
    clear_world_cache()
    try:
        loaded = load_world("pack_house")
        assert loaded["actors"]["bella"]["voice"] == "Giọng tùy chỉnh ưu tiên hơn pack."
        assert len(loaded["actors"]["bella"]["boundaries"]) >= 3
        assert loaded["actors"]["bella"]["appraisal_profile"]["sensitivities"]["dishonesty"] == 0.95
    finally:
        clear_world_cache()


def test_02_sqlite_vec_rag_acl_memory_lifecycle_and_onnx_fallback(monkeypatch):
    status = embedding_status()
    assert status["sqlite_vec_enabled"] is True

    world = load_world("house")
    state = initial_state("golden")
    # Celine cannot see Alice/Bella's birthday memory; Alice & Bella can.
    alice_mems = retrieve_memories(world, state, "alice", "Tại sao Bella giận chuyện sinh nhật?")
    assert any(m["id"] == "mem_082" for m in alice_mems)
    celine_mems = retrieve_memories(world, state, "celine", "Tại sao Bella giận chuyện sinh nhật?")
    assert not any(m["id"] == "mem_082" for m in celine_mems)

    # Exercise unavailable model handling without asking an SDK to download a model.
    def unavailable_model(model_name):
        raise OSError("model cache unavailable")

    monkeypatch.setattr(memory, "_get_onnx_embedder", unavailable_model)
    monkeypatch.setenv("RP_EMBEDDING_MODE", "onnx")
    monkeypatch.setenv("RP_ONNX_EMBEDDING_MODEL", "test-offline-fallback")
    _, backend = memory._dense_embedding("sinh nhật Bella", is_query=True)
    assert backend == "local"
    fallback_mems = retrieve_memories(world, state, "alice", "sinh nhật Bella")
    assert any(m["id"] == "mem_082" for m in fallback_mems)

    # §28 Memory lifecycle: reinforcement slows decay; non-decaying core_identity stays at 1.0.
    assert MEMORY_HALF_LIVES_SECONDS["core_identity"] is None
    st_a = deepcopy(state)
    st_b = deepcopy(state)
    base_rec = {
        "content": "Hai người từng hứa ăn tối.",
        "witnesses": ["user", "alice"],
        "memory_type": "dialogue_detail",
        "turn": 1,
        "importance": 0.4,
        "emotional_intensity": 0.3,
        "recall_strength": 1.0,
        "recall_count": 0,
    }
    st_a["memories"]["m_plain"] = deepcopy(base_rec)
    st_b["memories"]["m_recalled"] = deepcopy(base_rec)
    st_a["memories"]["m_core"] = {
        "content": "Giá trị cốt lõi",
        "witnesses": ["alice"],
        "memory_type": "core_identity",
        "turn": 1,
        "recall_strength": 1.0,
    }
    for _ in range(5):
        reinforce_memories(st_b, ["m_recalled"])
    assert st_b["memories"]["m_recalled"]["recall_count"] == 5
    apply_memory_decay(st_a, 10 * 86400)
    apply_memory_decay(st_b, 10 * 86400)
    assert st_a["memories"]["m_core"]["recall_strength"] == 1.0
    assert (
        st_b["memories"]["m_recalled"]["recall_strength"]
        > st_a["memories"]["m_plain"]["recall_strength"]
    )


def test_onnx_retrieval_uses_optional_adapter_offline(monkeypatch):
    fastembed = pytest.importorskip("fastembed")
    seen = []

    class OfflineTextEmbedding:
        def __init__(self, model_name, *, local_files_only):
            assert model_name == "test-offline-embedding"
            assert local_files_only is True

        def embed(self, texts):
            for text in texts:
                seen.append(text)
                yield [1.0, 0.2, 0.0]

    monkeypatch.setattr(fastembed, "TextEmbedding", OfflineTextEmbedding)
    monkeypatch.setenv("RP_EMBEDDING_MODE", "onnx")
    monkeypatch.setenv("RP_ONNX_EMBEDDING_MODEL", "test-offline-embedding")
    monkeypatch.setattr(memory, "_ONNX_EMBED_CACHE", {})
    memory._get_onnx_embedder.cache_clear()
    try:
        assert embedding_status()["onnx_installed"] is True
        assert memory._dense_embedding("sinh nhật Bella", is_query=True) == ([1.0, 0.2, 0.0], "onnx")
        rows = retrieve_memories(load_world("house"), initial_state("golden"), "alice", "sinh nhật Bella")
        assert any(row["id"] == "mem_082" for row in rows)
        assert seen.count("query: sinh nhật Bella") == 1
        assert any(text.startswith("passage: ") for text in seen)
    finally:
        memory._get_onnx_embedder.cache_clear()


def test_03_immutable_events_table_branches_acl_and_config_policies_api(tmp_path):
    db_path = tmp_path / "events.sqlite3"
    app = create_app(db_path, mode="mock")
    with TestClient(app, base_url="http://localhost") as c:
        pol = c.get("/api/v1/config/policies")
        assert pol.status_code == 200
        pol_json = pol.json()
        assert pol_json["embedding"]["sqlite_vec_enabled"] is True
        assert pol_json["api_budget"]["max_llm_calls_per_generation"] == 2

        sess = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid = sess["id"]
        g1 = c.post(
            f"/api/v1/sessions/{sid}/turns",
            json={
                "client_request_id": "ev_t1",
                "expected_state_version": 0,
                "branch_id": sess["branch_id"],
                "segments": [
                    {"kind": "thought", "text": "suy nghĩ riêng tư không được lưu"},
                    {
                        "kind": "say",
                        "target": "alice",
                        "topic": "ask_about_bella",
                        "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
                    },
                ],
            },
        ).json()
        res1 = _wait_gen(c, sid, g1["id"])
        assert res1["status"] == "committed"

        ev_player = c.get(f"/api/v1/sessions/{sid}/events?scope=player").json()["events"]
        assert len(ev_player) >= 2
        assert all(ev["kind"] != "thought" for ev in ev_player)
        assert b"suy ngh" not in db_path.read_bytes()

        # Fork branch via retry -> events table preserves ancestry without mutating parent branch events.
        s1 = c.get(f"/api/v1/sessions/{sid}").json()
        g_retry = c.post(
            f"/api/v1/sessions/{sid}/generations/{g1['id']}/retry",
            json={
                "client_request_id": "ev_retry",
                "expected_state_version": s1["version"],
                "branch_id": s1["branch_id"],
                "mode": "expression",
            },
        ).json()
        _wait_gen(c, sid, g_retry["id"])
        s2 = c.get(f"/api/v1/sessions/{sid}").json()
        fork_events = c.get(
            f"/api/v1/sessions/{sid}/events?scope=debug&branch_id={s2['branch_id']}"
        ).json()["events"]
        assert len(fork_events) >= 2

        # Delete session leaves DB cleanly valid (FK clean, no orphan events).
        del_res = c.delete(f"/api/v1/sessions/{sid}")
        assert del_res.status_code == 200
        with sqlite3.connect(db_path) as conn:
            assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
            assert conn.execute("SELECT COUNT(*) FROM events").fetchone()[0] == 0


def test_04_rich_simulation_decay_needs_caps_and_belief_propagation():
    world = load_world("house")
    state = initial_state("golden")
    ensure_simulation_state(world, state)

    # §6.3 static verifier example: E0=0.85, B=0.10, H=1800s (30m), t=2700s (45m) -> ~0.3652.
    state["emotions"]["bella"]["anger"] = 0.85
    state["emotions"]["bella"]["joy"] = 0.10
    apply_emotion_decay(world, state, 2700, half_life_seconds=1800, baseline=0.10)
    assert abs(state["emotions"]["bella"]["anger"] - 0.3652) < 0.002
    assert -1.0 <= state["mood"]["bella"]["pleasure"] <= 1.0
    assert 0.0 <= state["mood"]["bella"]["arousal"] <= 1.0
    pad = compute_pad(state["emotions"]["bella"])
    assert set(pad) == {"pleasure", "arousal", "dominance"}

    # §7 Needs advance over 2 hours (+0.16 hunger, +0.24 thirst) minus satisfaction.
    before_thirst = state["needs"]["alice"]["thirst"]
    advance_needs(state, 7200, satisfied_by_actor={"alice": {"thirst": 0.10}})
    assert abs(state["needs"]["alice"]["thirst"] - min(1.0, before_thirst + 0.24 - 0.10)) < 1e-3

    # §11 & §12 NPC-NPC edges + asymmetric gain/loss caps.
    assert state["relationship_graph"]["alice->bella"]["trust"] == 0.90
    edge = state["relationship_graph"]["bella->user"]
    before_trust = edge["trust"]
    gained = apply_relationship_delta(edge, "trust", 0.50)
    assert abs(gained - 0.03) < 1e-6 and abs(edge["trust"] - (before_trust + 0.03)) < 1e-6
    lost = apply_relationship_delta(edge, "trust", -0.50)
    assert abs(lost + 0.15) < 1e-6

    # Free-play dynamic update applies §12 cap to relationship metrics.
    edge_before = edge["trust"]
    apply_dynamic_updates(
        world,
        state,
        "bella",
        {"emotion_deltas": [{"metric": "trust", "delta": 0.25}]},
        is_preset=False,
    )
    assert edge["trust"] == round(edge_before + 0.03, 3)

    # §30 Belief update & NPC-NPC belief gossip.
    b_next = update_belief_confidence(0.40, 1.0, SOURCE_RELIABILITY["heard_direct"], alpha=0.50)
    assert abs(b_next - 0.64) < 1e-4

    state["beliefs"]["alice"].append(
        {
            "id": "b_rumor_1",
            "proposition": "Người chơi chuẩn bị chuyển nhà khỏi khu phố này.",
            "confidence": 0.60,
            "truth_status": "unverified",
            "source": "t1",
            "source_chain": ["user"],
            "evidence_ids": ["e1.1"],
        }
    )
    gossip = propagate_npc_beliefs(
        world,
        state,
        speaker_id="alice",
        audience_ids=["user", "celine"],
        step_id="s2.1",
        text="Tớ nghe nói người chơi sắp chuyển nhà khỏi khu phố này đấy.",
    )
    assert len(gossip) == 1 and gossip[0]["listener_id"] == "celine"
    cel_b = state["beliefs"]["celine"][-1]
    assert cel_b["truth_status"] == "unverified"
    assert cel_b["source_chain"] == ["user", "alice"]


def test_05_des_activity_state_machine_cooldown_and_question_bank():
    world = load_world("house")
    state = initial_state("golden")
    ensure_living_state(world, state)

    # Queue a follow-up activity for Bella, interrupt, resume, finish with duration_s=0 safety.
    state["activity_tasks"]["bella"]["duration_s"] = 60
    state["activity_tasks"]["bella"]["queue"] = [
        {"id": "tea_time", "label": "making_tea", "duration_s": 0}
    ]
    assert interrupt_actor_activity(state, "bella", reason="addressed") is True
    assert state["activity_tasks"]["bella"]["status"] == "paused"
    advance_living_world(world, state, state["clock_seconds"] - 60)
    assert state["activity_tasks"]["bella"]["status"] == "paused"
    resume_paused_activities(state)
    state["clock_seconds"] += 60
    advance_living_world(world, state, state["clock_seconds"] - 60)
    assert state["activities"]["bella"] == "making_tea"
    assert state["activity_tasks"]["bella"]["progress"] == 1.0  # div-by-zero safe when duration==0

    # Speaker cooldown decreases unaddressed bystander score.
    base_score = compute_speaker_score(
        world["actors"]["celine"],
        0.70,
        directly_addressed=False,
        recent_speak_count=0,
        open_questions_count=1,
    )
    set_speaker_cooldown(state, "celine", 30)
    assert is_speaker_on_cooldown(state, "celine") is True
    cooled_score = compute_speaker_score(
        world["actors"]["celine"],
        0.70,
        directly_addressed=False,
        recent_speak_count=0,
        open_questions_count=1,
        on_cooldown=True,
    )
    assert cooled_score < base_score

    # All 34 Question Bank templates & ACL isolation.
    assert len(QUESTION_BANK) == 34
    assert abs(question_priority(0.8, 0.9, 0.5, 0.6, 0.7) - 0.72) < 1e-4
    # Alice (living_room) MUST NOT see Celine (private_room) via LOC01.
    loc_q = resolve_question("LOC01", world, state, "alice", {"target_id": "celine"})
    assert loc_q["status"] == "unknown" and loc_q["value"] is None
    # Alice sees User (living_room) via LOC01.
    loc_user = resolve_question("LOC01", world, state, "alice", {"target_id": "user"})
    assert loc_user["status"] == "known" and loc_user["value"] == "living_room"
    # Pre-retrieval queries pull evidence + open questions + active goals locally.
    queries = build_pre_retrieval_queries(
        world, state, "alice", [{"text": "Hôm qua có chuyện gì?"}]
    )
    assert len(queries) >= 2


def test_06_softmax_decision_retry_and_multi_intent():
    opts = [
        {"action_id": "bella:reassure", "utility": 0.80},
        {"action_id": "bella:explain", "utility": 0.76},
        {"action_id": "bella:decline", "utility": 0.30},
    ]
    argmax, meta0 = sample_candidate_softmax(opts, temperature=0.0, max_gap=0.15)
    assert argmax["action_id"] == "bella:reassure" and meta0["mode"] == "argmax"

    excluded, meta_ex = sample_candidate_softmax(
        opts, temperature=0.05, max_gap=0.15, seed=42, exclude_action_ids={"bella:reassure"}
    )
    assert excluded["action_id"] == "bella:explain"
    assert abs(sum(meta_ex["probabilities"].values()) - 1.0) < 1e-4

    # Free-play Decision Retry with `exclude_action_ids` switches intent in 1 API call.
    class SpyFreeBackend(MockBackend):
        cognition_calls = 0

        async def cognize(self, context):
            self.cognition_calls += 1
            a = context["actors"][0]
            opt = a["options"][0]
            return Result(
                {
                    "candidates": [
                        {
                            "npc_id": a["npc_id"],
                            "intent": opt["intent"],
                            "secondary_intent": "ask",
                            "evidence_ids": opt["evidence_ids"],
                            "fact_ids": opt["fact_ids"],
                            "cue": "Nói ngắn gọn rồi hỏi lại.",
                        }
                    ]
                },
                {"provider": "mock"},
            )

    backend = SpyFreeBackend()
    state = initial_state("golden")
    proj, cog = project_turn(
        state, [{"kind": "say", "target": "alice", "text": "Hôm nay cậu rảnh không?"}]
    )
    prop = asyncio.run(backend.cognize(cog)).payload
    _, expr1 = plan_turn(proj, cog, prop)
    first_intent = expr1["steps"][0]["intent"]
    assert expr1["steps"][0].get("secondary_intent") == "ask"
    assert expr1["steps"][0]["genre_style"]

    _, expr2 = plan_turn(
        proj,
        cog,
        prop,
        exclude_action_ids=[f"alice:{first_intent}"],
        decision_seed=7,
        decision_temperature=0.05,
    )
    assert expr2["steps"][0]["intent"] != first_intent
    assert "alice" in expr2["decision_meta"]


def test_07_validation_engine_5block_cache_and_provider_temperature(monkeypatch):
    world = load_world("house")
    state = initial_state("golden")
    step = {
        "step_id": "s1.1",
        "speaker_id": "alice",
        "speaker": "Alice",
        "intent": "respond",
        "audience_ids": ["user"],
        "pronouns": {"target_id": "user", "self_term": "tớ", "other_term": "cậu"},
        "facts": [],
    }
    ctx = {"steps": [step], "transcript": []}

    # Rejects literal "người chơi" and vulgar mismatch.
    for bad_text in ("Chào người chơi, khỏe không?", "Tao không biết chuyện đó đâu."):
        with pytest.raises(TurnError, match="^pronoun_mismatch$"):
            render_batch(
                ctx,
                ExpressionOutput(
                    messages=[{"step_id": "s1.1", "speaker_id": "alice", "text": bad_text}]
                ),
                world=world,
                state=state,
            )

    # Rejects unpermitted secret fact when Alice does not know it.
    with pytest.raises(TurnError, match="^unpermitted_fact_leak$"):
        render_batch(
            ctx,
            ExpressionOutput(
                messages=[
                    {"step_id": "s1.1", "speaker_id": "alice", "text": "Mẹ cậu phải nhập viện à?"}
                ]
            ),
            world=world,
            state=state,
        )

    # Rejects leaked private thought string.
    with pytest.raises(TurnError, match="^private_thought_leak$"):
        render_batch(
            ctx,
            ExpressionOutput(
                messages=[
                    {
                        "step_id": "s1.1",
                        "speaker_id": "alice",
                        "text": "Ừ, tớ biết bí mật ngân hàng.",
                    }
                ]
            ),
            private_thoughts=["bí mật ngân hàng"],
        )

    # 5-block Prompt Caching ordering keeps stable prefix before volatile evidence/options/events.
    ordered_cog, _ = apply_cognition_budget(
        {
            "events": [{"id": "e1.1"}],
            "actors": [{"options": [], "npc_id": "alice", "evidence": [], "memories": []}],
            "reference_knowledge": {"scope": "simulator_reference"},
        }
    )
    assert list(ordered_cog.keys()) == ["reference_knowledge", "actors", "events"]
    assert list(ordered_cog["actors"][0].keys()).index("npc_id") < list(
        ordered_cog["actors"][0].keys()
    ).index("options")

    ordered_exp, _ = apply_expression_budget({"steps": [{**step, "cue": "test", "voice": "v"}]})
    step_keys = list(ordered_exp["steps"][0].keys())
    assert step_keys.index("voice") < step_keys.index("cue")

    # Opt-in temperature forwarded on Google & non-thinking OpenRouter, omitted when thinking active.
    pytest.importorskip("openai")
    pytest.importorskip("google.genai")
    monkeypatch.setenv("OPENROUTER_API_KEY", "fake-or")
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "fake-goog")
    monkeypatch.setenv("RP_EXPRESSION_PROVIDER", "google_ai_studio")
    monkeypatch.setenv("RP_COGNITION_TEMPERATURE", "0.2")
    monkeypatch.setenv("RP_EXPRESSION_TEMPERATURE", "0.8")
    monkeypatch.setenv("RP_COGNITION_MODEL", "deepseek/deepseek-v4.1-flash-1017")
    monkeypatch.setenv("RP_COGNITION_REASONING", "off")
    captured = []

    def handler(req):
        captured.append(json.loads(req.content))
        if "openrouter" in str(req.url):
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "index": 0,
                            "finish_reason": "stop",
                            "message": {
                                "role": "assistant",
                                "content": json.dumps({"candidates": []}),
                            },
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "status": "completed",
                "steps": [
                    {
                        "type": "model_output",
                        "content": [{"type": "text", "text": json.dumps({"messages": []})}],
                    }
                ],
            },
        )

    prov = build_provider(
        "live",
        openrouter_transport=httpx.MockTransport(handler),
        google_transport=httpx.MockTransport(handler),
    )
    asyncio.run(prov.cognize({"actors": []}))
    asyncio.run(prov.express({"steps": []}))
    assert captured[0]["temperature"] == 0.2
    assert captured[1]["generation_config"]["temperature"] == 0.8


def test_08_l7_action_boundary_post_appraisal_and_l8_missing_triggers():
    world = load_world("house")
    state = initial_state("golden")
    bella = world["actors"]["bella"]

    # Action-specific BoundaryResolver respects action category & never grants via genre/emotion.
    secret_perm = resolve_permission(
        bella, state, "bella", "share_secret", genre_id="romance_slice_of_life"
    )
    assert secret_perm["status"] == "denied" and secret_perm["action"] == "share_secret"

    routed = route_cognitive_knowledge(world, state, {"bella": [{"text": "Xin lỗi"}]})
    assert "appraisals" in str(routed) or "bella" in routed["per_actor_appraisals"]
    post = reduce_post_cognition_appraisal(
        bella,
        state,
        {"scores": {"social_benefit": 0.8, "emotional_alignment": 0.7, "personal_cost": 0.2}},
        "slice_of_life",
    )
    assert post["status"] in {"resolved", "unknown"}

    # L8 triggers: time (19:00 = evening), goal, plot, action, probability + ACL knowledge entities.
    state["plot_threads"] = [{"id": "bday_arc", "status": "active"}]
    state["acc"] = {
        "enabled": True,
        "mode": "expert",
        "profile_version": 1,
        "entries": [
            {
                "id": "e_time_goal_plot",
                "kind": "knowledge",
                "content": "Buổi tối Bella đang nấu bữa tối và cố giữ ranh giới.",
                "target_models": ["cognition", "expression"],
                "activation": {
                    "all": [
                        {"type": "time", "period": "evening"},
                        {"type": "goal", "contains": "bữa tối"},
                        {"type": "plot", "plot_id": "bday_arc", "status": "active"},
                        {"type": "probability", "chance": 1.0},
                    ]
                },
            },
            {
                "id": "e_action_exp",
                "kind": "style",
                "content": "Trả lời dứt khoát khi hành động là decline.",
                "target_models": ["expression"],
                "activation": {"type": "action", "equals": "decline"},
            },
        ],
    }
    for entry in state["acc"]["entries"]:
        assert validate_acc_entry(entry) == []

    cog_acc = compile_acc_stage(
        world,
        state,
        stage="cognition",
        authorized_by_actor={
            "bella": {"text": "Xin lỗi", "entities": {"bella", "birthday_missed"}}
        },
    )
    assert "e_time_goal_plot" in cog_acc["active_entry_ids"]

    exp_acc = compile_acc_stage(
        world,
        state,
        stage="expression",
        authorized_by_actor={
            "bella": {
                "text": "Xin lỗi",
                "entities": {"bella"},
                "speaker_id": "bella",
                "action": "decline",
            }
        },
    )
    assert "e_action_exp" in exp_acc["active_entry_ids"]
