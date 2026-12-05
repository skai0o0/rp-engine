"""Level 9 Client Presentation & Creator Studio acceptance tests (docs/10)."""

from __future__ import annotations

import asyncio
from copy import deepcopy

from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.presentation import qualitative_relationship_label, sanitize_asset_url
from rp_engine.service import MockBackend


def _client(tmp_path, monkeypatch, backend=None):
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(tmp_path / "custom_worlds"))
    return TestClient(
        create_app(tmp_path / "level9.sqlite3", mode="mock", backend=backend),
        base_url="http://localhost",
    )


def _submit_and_wait(c: TestClient, session: dict, req_id: str, payload: dict) -> tuple[dict, dict]:
    sid = session["id"]
    resp = c.post(
        f"/api/v1/sessions/{sid}/turns",
        json={
            "client_request_id": req_id,
            "expected_state_version": session["version"],
            "branch_id": session["branch_id"],
            **payload,
        },
    )
    assert resp.status_code == 202, resp.text
    gid = resp.json()["id"]
    stream = c.get(f"/api/v1/sessions/{sid}/generations/{gid}/stream")
    assert stream.status_code == 200
    gen = c.get(f"/api/v1/sessions/{sid}/generations/{gid}").json()
    updated = c.get(f"/api/v1/sessions/{sid}").json()
    return gen, updated


def test_01_visibility_resolver_player_author_debug_isolation(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as c:
        s0 = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid = s0["id"]

        player_v0 = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        assert player_v0["scope"] == "player"
        assert player_v0["debug"] is None

        nodes_by_id = {n["id"]: n for n in player_v0["world_map"]["nodes"]}
        assert set(nodes_by_id) == {"living_room", "kitchen", "hallway"}
        assert "private_room" not in nodes_by_id
        assert nodes_by_id["kitchen"]["occupants"] == []

        chars_v0 = {ch["id"]: ch for ch in player_v0["characters"]}
        assert chars_v0["alice"]["presence"] == "in_scene"
        assert chars_v0["alice"]["location"] == "Phòng khách"
        assert chars_v0["alice"]["relationship_label"] == "Thân thiện"
        assert "relationships" not in chars_v0["alice"]
        assert "goals" not in chars_v0["alice"]

        for remote_id in ("bella", "celine"):
            assert chars_v0[remote_id]["presence"] == "away"
            assert chars_v0[remote_id]["location"] is None
            assert chars_v0[remote_id]["location_id"] is None
            assert chars_v0[remote_id]["status"] == "unknown"
            assert chars_v0[remote_id]["relationship_label"] == "Chưa rõ gần đây"
            assert "relationships" not in chars_v0[remote_id]
            assert "goals" not in chars_v0[remote_id]

        graph_targets = {e["target"] for e in player_v0["relationships_graph"]["edges"]}
        assert graph_targets == {"alice"}
        assert all("metrics" not in e for e in player_v0["relationships_graph"]["edges"])
        assert [q["owner_id"] for q in player_v0["quests"]] == ["alice"]
        assert player_v0["memories"] == []

        insp_player = c.get(f"/api/v1/sessions/{sid}/inspector?scope=player").json()
        insp_chars = {ch["id"]: ch for ch in insp_player["characters"]}
        assert insp_chars["bella"]["location"] == "Không rõ"
        assert insp_chars["bella"]["beliefs"] == []
        assert insp_chars["alice"]["knowledge"] == []
        assert insp_chars["alice"]["relationships"] == {}

        # Advance 1 turn so debug telemetry exists, then verify author vs debug scopes.
        gen, _ = _submit_and_wait(
            c,
            s0,
            "v9-vis-1",
            {
                "segments": [
                    {
                        "kind": "say",
                        "target": "alice",
                        "topic": "ask_about_bella",
                        "text": "Bella hôm nay thế nào rồi?",
                    }
                ]
            },
        )
        assert gen["status"] == "committed"

        author_v1 = c.get(f"/api/v1/sessions/{sid}/presentation?scope=author").json()
        assert author_v1["scope"] == "author"
        assert author_v1["debug"] is None
        author_nodes = {n["id"] for n in author_v1["world_map"]["nodes"]}
        assert "private_room" in author_nodes
        author_chars = {ch["id"]: ch for ch in author_v1["characters"]}
        assert isinstance(author_chars["bella"]["relationships"], dict)
        assert author_chars["bella"]["goals"]
        assert len(author_v1["memories"]) >= 1

        debug_v1 = c.get(f"/api/v1/sessions/{sid}/presentation?scope=debug").json()
        assert debug_v1["scope"] == "debug"
        assert isinstance(debug_v1["debug"], dict)
        assert "last_decision" in debug_v1["debug"]
        assert "last_knowledge" in debug_v1["debug"]
        assert "last_metrics" in debug_v1["debug"]


def test_02_creator_studio_create_play_export_delete_custom_world(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as c:
        assert c.delete("/api/v1/worlds/house").status_code == 403
        assert c.delete("/api/v1/worlds/nonexistent_world_xyz").status_code == 404

        protected_post = c.post(
            "/api/v1/worlds",
            json={
                "id": "house",
                "name": "Override",
                "locations": {"room_a": {"name": "Phòng A"}},
                "positions": {"user": "room_a", "npc": "room_a"},
                "actors": {"npc": {"name": "NPC", "voice": "Nhẹ"}},
            },
        )
        assert protected_post.status_code == 403, protected_post.text
        assert protected_post.json()["detail"]["code"] == "builtin_world_protected"

        bad_world = c.post(
            "/api/v1/worlds",
            json={
                "id": "broken",
                "name": "Broken",
                "locations": {},
                "positions": {},
                "actors": {},
            },
        )
        assert bad_world.status_code == 422
        assert bad_world.json()["detail"]["code"] == "invalid_world_pack"

        created = c.post(
            "/api/v1/worlds",
            json={
                "id": "tea_garden",
                "name": "Vườn trà chiều",
                "default_genre": "romance_slice_of_life",
                "scenario_id": "tea_garden_intro",
                "scenario_label": "Chiều trà thơm",
                "locations": {
                    "patio": {"name": "Hiên trà"},
                    "tea_room": {"name": "Phòng pha trà"},
                },
                "edges": [{"ends": ["patio", "tea_room"]}],
                "positions": {"user": "patio", "lan": "patio"},
                "actors": {
                    "lan": {
                        "name": "Lan",
                        "voice": "Nhẹ nhàng, điềm tĩnh.",
                        "avatar_url": "https://example.com/lan.png",
                    }
                },
            },
        )
        assert created.status_code == 201, created.text
        assert created.json()["world"]["id"] == "tea_garden"

        listed = {w["id"]: w for w in c.get("/api/v1/worlds").json()["worlds"]}
        assert "tea_garden" in listed
        assert listed["tea_garden"]["builtin"] is False
        assert listed["tea_garden"]["default_genre"] == "romance_slice_of_life"

        sess_resp = c.post(
            "/api/v1/sessions",
            json={"world_id": "tea_garden", "scenario": "tea_garden_intro"},
        )
        assert sess_resp.status_code == 201, sess_resp.text
        sess = sess_resp.json()
        assert sess["world_id"] == "tea_garden"
        assert sess["genre"] == "romance_slice_of_life"

        gen, _ = _submit_and_wait(
            c,
            sess,
            "tea-turn-1",
            {"raw_text": '"Hôm nay trà có vị gì thế Lan?"'},
        )
        assert gen["status"] == "committed" and gen["api_calls"] == 2

        exported = c.get("/api/v1/worlds/tea_garden/export")
        assert exported.status_code == 200
        assert exported.json()["id"] == "tea_garden"
        assert "lan" in exported.json()["actors"]

        c.delete(f"/api/v1/sessions/{sess['id']}")
        deleted = c.delete("/api/v1/worlds/tea_garden")
        assert deleted.status_code == 200
        assert deleted.json() == {"deleted": True, "id": "tea_garden"}
        assert "tea_garden" not in {w["id"] for w in c.get("/api/v1/worlds").json()["worlds"]}


def test_03_char_v2_and_world_v2_importer(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as c:
        char_resp = c.post(
            "/api/v1/worlds/import",
            json={
                "payload": {
                    "id": "mai_card",
                    "character_name": "Mai",
                    "voice": "Thẳng thắn, ấm áp.",
                    "boundaries": ["Không bịa đặt thông tin"],
                    "goal": "Hoàn thành bản thảo sách",
                }
            },
        )
        assert char_resp.status_code == 201, char_resp.text
        char_world = char_resp.json()["world"]
        assert char_world["id"] == "card_mai_card"
        char_scenario = next(iter(char_world["scenarios"]))

        s_char = c.post(
            "/api/v1/sessions",
            json={"world_id": char_world["id"], "scenario": char_scenario},
        )
        assert s_char.status_code == 201, s_char.text
        pres_char = c.get(
            f"/api/v1/sessions/{s_char.json()['id']}/presentation?scope=player"
        ).json()
        assert [ch["name"] for ch in pres_char["characters"]] == ["Mai"]

        world_v2_resp = c.post(
            "/api/v1/worlds/import",
            json={
                "payload": {
                    "world_id": "dorm_v2",
                    "world_name": "Ký túc xá V2",
                    "genre": "drama",
                    "rooms": [
                        {"id": "lobby", "name": "Sảnh KTX"},
                        {"id": "room_304", "name": "Phòng 304"},
                    ],
                    "characters": [
                        {"id": "an", "name": "An", "location": "lobby", "voice": "Bình tĩnh"}
                    ],
                }
            },
        )
        assert world_v2_resp.status_code == 201, world_v2_resp.text
        v2_world = world_v2_resp.json()["world"]
        assert v2_world["id"] == "dorm_v2"
        v2_scenario = next(iter(v2_world["scenarios"]))

        s_v2 = c.post(
            "/api/v1/sessions",
            json={"world_id": "dorm_v2", "scenario": v2_scenario},
        )
        assert s_v2.status_code == 201, s_v2.text
        pres_v2 = c.get(f"/api/v1/sessions/{s_v2.json()['id']}/presentation?scope=player").json()
        assert {n["id"] for n in pres_v2["world_map"]["nodes"]} == {"lobby", "room_304"}

        bad_import = c.post("/api/v1/worlds/import", json={"payload": {"broken": True}})
        assert bad_import.status_code == 422
        assert bad_import.json()["detail"]["code"] == "invalid_world_pack"


def test_04_model_profiles_endpoint_hides_api_keys(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-or-v1-canary-openrouter-999")
    monkeypatch.setenv("GOOGLE_AI_STUDIO_API_KEY", "AIzaSyCanaryGoogleKey888")
    with _client(tmp_path, monkeypatch) as c:
        configured = c.get("/api/v1/models/profiles")
        assert configured.status_code == 200
        assert "sk-or-v1" not in configured.text
        assert "AIzaSy" not in configured.text
        assert "Canary" not in configured.text and "canary" not in configured.text

        payload = configured.json()
        assert payload["cognition"]["api_key_configured"] is True
        assert payload["expression"]["api_key_configured"] is True
        assert payload["cognition"]["models"]
        assert payload["expression"]["models"]
        assert payload["cognition"]["reasoning_support"]

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_AI_STUDIO_API_KEY", raising=False)
    with _client(tmp_path, monkeypatch) as c2:
        unconfigured = c2.get("/api/v1/models/profiles").json()
        assert unconfigured["cognition"]["api_key_configured"] is False
        assert unconfigured["expression"]["api_key_configured"] is False


def test_05_session_rename_and_branch_map_journal_consistency(tmp_path, monkeypatch):
    with _client(tmp_path, monkeypatch) as c:
        s0 = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid = s0["id"]
        assert s0["title"] == ""

        renamed = c.post(
            f"/api/v1/sessions/{sid}/rename",
            json={"title": "Đêm mưa ở nhà chung"},
        )
        assert renamed.status_code == 200, renamed.text
        assert renamed.json()["title"] == "Đêm mưa ở nhà chung"
        sessions = {item["id"]: item for item in c.get("/api/v1/sessions").json()["sessions"]}
        assert sessions[sid]["title"] == "Đêm mưa ở nhà chung"

        pres0 = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        assert pres0["title"] == "Đêm mưa ở nhà chung"
        assert pres0["chapter"]["number"] == 1
        assert pres0["world_map"]["current_location_id"] == "living_room"
        branch_main = s0["branch_id"]

        # Turn 1 stays in living_room, Turn 2 moves to kitchen, Turn 3 talks to Bella -> Chapter 2.
        g1, s1 = _submit_and_wait(
            c,
            s0,
            "branch-t1",
            {"segments": [{"kind": "say", "target": "alice", "text": "Bella đang làm gì thế?"}]},
        )
        assert g1["status"] == "committed"

        g2, s2 = _submit_and_wait(
            c,
            s1,
            "branch-t2",
            {
                "segments": [
                    {"kind": "open", "target": "kitchen_door"},
                    {"kind": "move", "target": "kitchen"},
                    {"kind": "say", "target": "bella", "topic": "greet", "text": "Chào Bella."},
                ]
            },
        )
        assert g2["status"] == "committed"

        g3, s3 = _submit_and_wait(
            c,
            s2,
            "branch-t3",
            {"segments": [{"kind": "say", "target": "bella", "text": "Cậu ổn chứ?"}]},
        )
        assert g3["status"] == "committed"

        pres_ch2 = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        assert pres_ch2["chapter"]["number"] == 2
        assert pres_ch2["world_map"]["current_location_id"] == "kitchen"
        chars_ch2 = {ch["id"]: ch for ch in pres_ch2["characters"]}
        assert chars_ch2["bella"]["presence"] == "in_scene"
        assert chars_ch2["alice"]["presence"] == "away"

        # Retrying Turn 1 forks back to living_room & Chapter 1 cleanly.
        retry = c.post(
            f"/api/v1/sessions/{sid}/generations/{g1['id']}/retry",
            json={
                "client_request_id": "branch-retry",
                "expected_state_version": s3["version"],
                "branch_id": s3["branch_id"],
            },
        )
        assert retry.status_code == 202, retry.text
        retry_gid = retry.json()["id"]
        assert c.get(f"/api/v1/sessions/{sid}/generations/{retry_gid}/stream").status_code == 200
        branched = c.get(f"/api/v1/sessions/{sid}").json()
        assert branched["branch_id"] != branch_main
        pres_branch = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        assert pres_branch["branch_id"] == branched["branch_id"]
        assert pres_branch["chapter"]["number"] == 1
        assert pres_branch["world_map"]["current_location_id"] == "living_room"
        assert {ch["id"]: ch for ch in pres_branch["characters"]}["alice"]["presence"] == "in_scene"

        # Switching back to Main restores kitchen occupancy & Chapter 2.
        switched = c.post(
            f"/api/v1/sessions/{sid}/branches/switch",
            json={
                "branch_id": branch_main,
                "expected_branch_id": branched["branch_id"],
                "expected_state_version": branched["version"],
            },
        )
        assert switched.status_code == 200
        pres_back = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        assert pres_back["branch_id"] == branch_main
        assert pres_back["world_map"]["current_location_id"] == "kitchen"
        assert pres_back["chapter"]["number"] == 2


def test_06_asset_url_sanitization_and_fallback(tmp_path, monkeypatch):
    assert (
        sanitize_asset_url("https://cdn.example.com/alice.png")
        == "https://cdn.example.com/alice.png"
    )
    assert sanitize_asset_url("/assets/alice.png") == "/assets/alice.png"
    for unsafe in (
        None,
        "",
        "   ",
        "http://localhost:3071/avatar.jpg",
        "javascript:alert(1)",
        "JAVASCRIPT:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "data:image/png;base64,iVBORw0KGgo=",
        "vbscript:msgbox(1)",
        "//evil.example.com/x.png",
        "file:///etc/passwd",
    ):
        assert sanitize_asset_url(unsafe) is None

    assert qualitative_relationship_label({"trust": 0.85, "anger": 0.0}) == "Thân thiện"
    assert qualitative_relationship_label({"trust": 0.4, "anger": 0.75}) == "Đang căng thẳng"

    with _client(tmp_path, monkeypatch) as c:
        created = c.post(
            "/api/v1/worlds",
            json={
                "id": "avatar_test",
                "name": "Kiểm thử ảnh",
                "scenario_id": "avatar_test_intro",
                "locations": {"hall": {"name": "Sảnh"}},
                "edges": [],
                "positions": {"user": "hall", "safe_npc": "hall", "xss_npc": "hall"},
                "assets": {
                    "portraits": {
                        "safe_npc": "https://cdn.example.com/linh.png",
                        "xss_npc": "javascript:alert(1)",
                    }
                },
                "actors": {
                    "safe_npc": {
                        "name": "Linh",
                        "voice": "Nhẹ.",
                    },
                    "xss_npc": {
                        "name": "Quân",
                        "voice": "Gọn.",
                    },
                },
            },
        )
        assert created.status_code == 201, created.text
        sess = c.post(
            "/api/v1/sessions",
            json={"world_id": "avatar_test", "scenario": "avatar_test_intro"},
        ).json()
        pres = c.get(f"/api/v1/sessions/{sess['id']}/presentation?scope=player").json()
        chars = {ch["id"]: ch for ch in pres["characters"]}
        assert chars["safe_npc"]["avatar"] == {
            "url": "https://cdn.example.com/linh.png",
            "fallback": "initials",
            "initial": "L",
        }
        assert chars["xss_npc"]["avatar"] == {
            "url": None,
            "fallback": "initials",
            "initial": "Q",
        }


def test_07_p0_avatar_preservation_full_v2_importer_and_scope_ceiling(tmp_path, monkeypatch):
    # 1. actor.avatar_url survives world creation and unsafe values remain redacted.
    with _client(tmp_path, monkeypatch) as c:
        created = c.post(
            "/api/v1/worlds",
            json={
                "id": "actor_avatar_direct",
                "name": "Kiểm thử avatar trực tiếp",
                "scenario_id": "actor_avatar_direct_intro",
                "locations": {"room": {"name": "Phòng"}},
                "edges": [],
                "positions": {"user": "room", "npc_ok": "room", "npc_bad": "room"},
                "actors": {
                    "npc_ok": {
                        "name": "Hà",
                        "voice": "Nhẹ.",
                        "avatar_url": "https://cdn.example.com/ha.png",
                    },
                    "npc_bad": {
                        "name": "Khải",
                        "voice": "Trầm.",
                        "avatar_url": "https://evil.test/\nscript",
                    },
                },
            },
        )
        assert created.status_code == 201, created.text
        s_av = c.post(
            "/api/v1/sessions",
            json={"world_id": "actor_avatar_direct", "scenario": "actor_avatar_direct_intro"},
        ).json()
        pres_av = c.get(f"/api/v1/sessions/{s_av['id']}/presentation?scope=player").json()
        chars_av = {ch["id"]: ch for ch in pres_av["characters"]}
        assert chars_av["npc_ok"]["avatar"]["url"] == "https://cdn.example.com/ha.png"
        assert chars_av["npc_bad"]["avatar"]["url"] is None

        # 2. Full RP Lab v2 char-v2 and world-v2 schemas import cleanly; fictional=False rejected.
        non_fictional = c.post(
            "/api/v1/worlds/import",
            json={
                "payload": {
                    "format": "char-v2",
                    "id": "real_person",
                    "meta": {"name": "X", "fictional": False},
                }
            },
        )
        assert non_fictional.status_code == 422

        char_v2_full = c.post(
            "/api/v1/worlds/import",
            json={
                "payload": {
                    "format": "char-v2",
                    "id": "vy_full",
                    "meta": {"name": "Tường Vy", "age": 22, "fictional": True},
                    "core": {
                        "one_liner": "Thủ thư thích cà phê đen.",
                        "boundaries": ["Không tiết lộ nhật ký thư viện"],
                    },
                    "voice": {
                        "dialect": "Nam Bộ",
                        "tone": "Nhẹ nhàng nhưng dứt khoát",
                        "pronoun_defaults": {"close_peer": {"self": "tui", "call": "cậu"}},
                        "modes": {"in_person": {"style": "Nói chậm rãi, mỉm cười nhẹ."}},
                    },
                    "appearance": {"avatar_url": "https://cdn.example.com/vy.png"},
                }
            },
        )
        assert char_v2_full.status_code == 201, char_v2_full.text
        vy_world = char_v2_full.json()["world"]
        assert vy_world["actors"]["vy_full"]["name"] == "Tường Vy"
        assert vy_world["actors"]["vy_full"]["pronouns"]["user"] == ["tui", "cậu"]
        assert "{" not in vy_world["actors"]["vy_full"]["voice"]

        world_v2_full = c.post(
            "/api/v1/worlds/import",
            json={
                "payload": {
                    "format": "world-v2",
                    "id": "ktx_hoa_phuong",
                    "meta": {"name": "KTX Hoa Phượng", "genre": "drama"},
                    "clock": {"mode": "calendar", "start": {"hour": 8, "minute": 30}},
                    "locations": {
                        "san_ktx": {"name": "Sảnh KTX", "parent": None},
                        "phong_304": {"name": "Phòng 304", "parent": "san_ktx"},
                    },
                    "characters": {
                        "thao": {
                            "meta": {"name": "Thảo", "age": 21, "fictional": True},
                            "core": {"boundaries": ["Không cho mượn chìa khóa"]},
                            "voice": {
                                "tone": "Bình tĩnh",
                                "modes": {"in_person": {"style": "Gọn gàng"}},
                            },
                        }
                    },
                    "cast": [
                        {"id": "thao", "start_location": "phong_304", "goal": "Ôn thi cuối kỳ"}
                    ],
                    "relationships": {
                        "edges": {"thao": {"user": {"default": {"self": "mình", "call": "bạn"}}}}
                    },
                    "initial_facts": [
                        {
                            "id": "mat_dien_ktx",
                            "text": "Tối nay khu B cúp điện.",
                            "known_by": ["all"],
                        }
                    ],
                }
            },
        )
        assert world_v2_full.status_code == 201, world_v2_full.text
        ktx_w = world_v2_full.json()["world"]
        assert ktx_w["default_genre"] == "drama"
        assert ktx_w["positions"]["thao"] == "phong_304"
        assert ktx_w["edges"] == [{"ends": ["san_ktx", "phong_304"]}]
        ktx_scen = next(iter(ktx_w["scenarios"]))
        s_ktx = c.post(
            "/api/v1/sessions", json={"world_id": "ktx_hoa_phuong", "scenario": ktx_scen}
        ).json()
        assert s_ktx["scene"]["clock"] == "08:30:00"

        # 3. Export respects ?scope=player and rejects disallowed scope when RP_MAX_CLIENT_SCOPE=player.
        s_house = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid_h = s_house["id"]
        exp_player = c.get(f"/api/v1/sessions/{sid_h}/export?scope=player").json()
        assert exp_player["format"] == "rp-engine-player-export-v0.6"
        assert "state" not in exp_player
        assert exp_player["presentation"]["scope"] == "player"
        assert exp_player["presentation"]["debug"] is None

    monkeypatch.setenv("RP_MAX_CLIENT_SCOPE", "player")
    with _client(tmp_path, monkeypatch) as c_locked:
        s_locked = c_locked.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid_l = s_locked["id"]
        assert (
            c_locked.get(f"/api/v1/sessions/{sid_l}/presentation?scope=player").status_code == 200
        )
        assert c_locked.get(f"/api/v1/sessions/{sid_l}/export").status_code == 200
        assert "state" not in c_locked.get(f"/api/v1/sessions/{sid_l}/export").json()
        for url in (
            f"/api/v1/sessions/{sid_l}/presentation?scope=author",
            f"/api/v1/sessions/{sid_l}/presentation?scope=debug",
            f"/api/v1/sessions/{sid_l}/inspector?scope=debug",
            f"/api/v1/sessions/{sid_l}/acc?scope=author",
            f"/api/v1/sessions/{sid_l}/export?scope=author",
        ):
            r = c_locked.get(url)
            assert r.status_code == 403 and r.json()["detail"]["code"] == "scope_forbidden"
        r_prev = c_locked.post(
            f"/api/v1/sessions/{sid_l}/acc/preview",
            json={"draft_text": "hello", "view_scope": "debug"},
        )
        assert r_prev.status_code == 403 and r_prev.json()["detail"]["code"] == "scope_forbidden"


def test_08_wave2_cancel_edit_discovered_rooms_graph_nodes_and_genre_step(tmp_path, monkeypatch):
    class _SlowSpyBackend(MockBackend):
        def __init__(self):
            self.delay = 0.0
            self.writer_contexts: list[dict] = []

        async def cognize(self, context: dict):
            if self.delay > 0:
                await asyncio.sleep(self.delay)
            return await super().cognize(context)

        async def express(self, context: dict):
            self.writer_contexts.append(deepcopy(context))
            return await super().express(context)

    spy = _SlowSpyBackend()
    with _client(tmp_path, monkeypatch, backend=spy) as c:
        s0 = c.post("/api/v1/sessions", json={"scenario": "golden", "genre": "drama"}).json()
        sid = s0["id"]

        # 1. Cancel in-flight generation preserves state cleanly.
        spy.delay = 2.0
        running = c.post(
            f"/api/v1/sessions/{sid}/turns",
            json={
                "client_request_id": "w2-cancel-1",
                "expected_state_version": 0,
                "branch_id": s0["branch_id"],
                "raw_text": '"Alo Alice?"',
            },
        ).json()
        assert running["status"] == "running"
        cancelled = c.post(f"/api/v1/sessions/{sid}/generations/{running['id']}/cancel", json={})
        assert cancelled.status_code == 200, cancelled.text
        assert cancelled.json()["status"] == "failed"
        assert cancelled.json()["error"] == "cancelled"
        assert c.get(f"/api/v1/sessions/{sid}").json()["version"] == 0

        # 2. Writer steps receive session genre, and discovered rooms remain on player map.
        spy.delay = 0.0
        g1, s1 = _submit_and_wait(
            c,
            s0,
            "w2-t1",
            {"segments": [{"kind": "say", "target": "alice", "text": "Chào Alice!"}]},
        )
        assert g1["status"] == "committed"
        assert spy.writer_contexts[-1]["steps"][0]["genre"] == "drama"

        g2, s2 = _submit_and_wait(
            c,
            s1,
            "w2-t2",
            {
                "segments": [
                    {"kind": "move", "target": "hallway"},
                    {"kind": "move", "target": "private_room"},
                ]
            },
        )
        assert g2["status"] == "committed"
        pres_pr = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        nodes = {n["id"]: n for n in pres_pr["world_map"]["nodes"]}
        assert {"living_room", "hallway", "private_room"} <= set(nodes)
        assert nodes["living_room"]["occupants"] == []
        graph_node_ids = {n["id"] for n in pres_pr["relationships_graph"]["nodes"]}
        assert {"user", "celine"} <= graph_node_ids

        # 3. Edit historical turn forks cleanly from before Turn 2 and preserves parent lineage.
        edit_resp = c.post(
            f"/api/v1/sessions/{sid}/generations/{g2['id']}/edit",
            json={
                "client_request_id": "w2-edit-t2",
                "expected_state_version": s2["version"],
                "branch_id": s2["branch_id"],
                "raw_text": '"Tôi đổi ý, ở lại phòng khách nói chuyện tiếp với Alice."',
            },
        )
        assert edit_resp.status_code == 202, edit_resp.text
        edit_gid = edit_resp.json()["id"]
        assert c.get(f"/api/v1/sessions/{sid}/generations/{edit_gid}/stream").status_code == 200
        edited_sess = c.get(f"/api/v1/sessions/{sid}").json()
        assert edited_sess["branch_id"] != s2["branch_id"]
        assert edited_sess["scene"]["location"] == "Phòng khách"
        fork_meta = next(b for b in edited_sess["branches"] if b["id"] == edited_sess["branch_id"])
        assert fork_meta["parent_branch_id"] == s2["branch_id"]
        assert fork_meta["parent_version"] == s1["version"]
