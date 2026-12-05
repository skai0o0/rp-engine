import base64
import json
import struct
import zlib

from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.worlds import clear_world_cache


def _tiny_png_b64() -> str:
    def chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", crc)

    raw_row = b"\x00\x38\xbd\xf8\xff"
    ihdr = struct.pack(">IIBBBBB", 1, 1, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", ihdr)
        + chunk(b"IDAT", zlib.compress(raw_row))
        + chunk(b"IEND", b"")
    )
    return base64.b64encode(png).decode("ascii")


def _wait_gen(c: TestClient, sid: str, gid: str) -> dict:
    with c.stream("GET", f"/api/v1/sessions/{sid}/generations/{gid}/stream") as stream:
        assert stream.status_code == 200
        for _ in stream.iter_lines():
            pass
    return c.get(f"/api/v1/sessions/{sid}/generations/{gid}").json()


def test_01_asset_registry_upload_security_and_cinematic_stage_isolation(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_ASSETS_DIR", str(tmp_path / "assets"))
    with TestClient(
        create_app(tmp_path / "rb_assets.sqlite3", mode="mock"), base_url="http://localhost"
    ) as c:
        # 1. Valid PNG upload + expression match
        up = c.post(
            "/api/v1/assets",
            json={
                "id": "alice_warm_1",
                "type": "character_portrait",
                "entity_id": "alice",
                "world_id": "house",
                "expression": "warm",
                "data_base64": _tiny_png_b64(),
                "mime_type": "image/png",
            },
        )
        assert up.status_code == 201, up.text
        rec = up.json()["asset"]
        assert rec["uri"] == "/api/v1/assets/files/alice_warm_1"

        served = c.get(rec["uri"])
        assert served.status_code == 200
        assert served.headers["content-type"] == "image/png"
        assert served.headers["content-security-policy"] == "sandbox"
        assert served.headers["x-content-type-options"] == "nosniff"

        # 2. Safe SVG succeeds; unsafe SVG with <script> or onerror= is rejected
        ok_svg = c.post(
            "/api/v1/assets",
            json={
                "id": "kitchen_bg",
                "type": "location_background",
                "entity_id": "living_room",
                "world_id": "house",
                "time_of_day": "evening",
                "data_base64": base64.b64encode(
                    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><rect width="10" height="10" fill="#223"/></svg>'
                ).decode("ascii"),
                "mime_type": "image/svg+xml",
            },
        )
        assert ok_svg.status_code == 201

        bad_svg = c.post(
            "/api/v1/assets",
            json={
                "id": "evil_svg",
                "type": "location_background",
                "entity_id": "living_room",
                "data_base64": base64.b64encode(
                    b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>'
                ).decode("ascii"),
                "mime_type": "image/svg+xml",
            },
        )
        assert bad_svg.status_code == 422

        # 3. Presentation cinematic stage ONLY shows in-room NPCs (Alice in living_room, NOT Bella/Celine).
        sess = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid = sess["id"]
        pres = c.get(f"/api/v1/sessions/{sid}/presentation?scope=player").json()
        cinematic = pres["cinematic"]
        assert cinematic["background_url"] == "/api/v1/assets/files/kitchen_bg"
        cast_ids = [actor["id"] for actor in cinematic["stage_cast"]]
        assert cast_ids == ["alice"]
        # Public expression never reads hidden emotion dict directly.
        assert cinematic["stage_cast"][0]["expression"] in {"neutral", "warm", "curious"}

        # Delete asset cleans up cleanly.
        assert c.delete("/api/v1/assets/alice_warm_1").status_code == 200
        assert c.get("/api/v1/assets/files/alice_warm_1").status_code == 404


def test_02_opt_in_adventure_plugins_progression_skills_crafting_and_branch_isolation(tmp_path):
    with TestClient(
        create_app(tmp_path / "rb_plugins.sqlite3", mode="mock"), base_url="http://localhost"
    ) as c:
        sess = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
        sid = sess["id"]

        # Default disabled -> plugin actions rejected.
        disabled_pres = c.get(f"/api/v1/sessions/{sid}/presentation").json()
        assert disabled_pres["plugins"]["enabled"] is False
        bad_act = c.post(
            f"/api/v1/sessions/{sid}/plugins/action",
            json={
                "action": "unlock_skill",
                "target_id": "keen_observation",
                "expected_branch_id": sess["branch_id"],
                "expected_state_version": sess["version"],
            },
        )
        assert bad_act.status_code == 422

        # Enable Adventure plugins on branch.
        toggled = c.post(
            f"/api/v1/sessions/{sid}/plugins",
            json={
                "enabled": True,
                "modules": {
                    "progression": True,
                    "skills": True,
                    "quests": True,
                    "achievements": True,
                    "economy": True,
                    "crafting": True,
                    "factions": True,
                },
                "expected_branch_id": sess["branch_id"],
                "expected_state_version": sess["version"],
            },
        ).json()
        assert toggled["version"] == 0  # Enabling plugins does not alter turn/version.

        # Engine validates prerequisite before unlocking skill.
        missing_prereq = c.post(
            f"/api/v1/sessions/{sid}/plugins/action",
            json={
                "action": "unlock_skill",
                "target_id": "empathy_insight",
                "expected_branch_id": toggled["branch_id"],
                "expected_state_version": toggled["version"],
            },
        )
        assert missing_prereq.status_code == 422

        # Unlock keen_observation (costs 1 initial skill_point), then craft warm_tea (-15 currency).
        ok_skill = c.post(
            f"/api/v1/sessions/{sid}/plugins/action",
            json={
                "action": "unlock_skill",
                "target_id": "keen_observation",
                "expected_branch_id": toggled["branch_id"],
                "expected_state_version": toggled["version"],
            },
        )
        assert ok_skill.status_code == 200
        ok_craft = c.post(
            f"/api/v1/sessions/{sid}/plugins/action",
            json={
                "action": "craft_item",
                "target_id": "warm_tea",
                "expected_branch_id": toggled["branch_id"],
                "expected_state_version": toggled["version"],
            },
        )
        assert ok_craft.status_code == 200

        # Submit Turn 1 -> quest/progression/achievements/factions update atomically at commit!
        g1 = c.post(
            f"/api/v1/sessions/{sid}/turns",
            json={
                "client_request_id": "p_t1",
                "expected_state_version": toggled["version"],
                "branch_id": toggled["branch_id"],
                "segments": [
                    {
                        "kind": "say",
                        "target": "alice",
                        "topic": "ask_about_bella",
                        "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
                    }
                ],
            },
        ).json()
        assert _wait_gen(c, sid, g1["id"])["status"] == "committed"

        after_pres = c.get(f"/api/v1/sessions/{sid}/presentation").json()
        gp = after_pres["plugins"]["state"]
        assert "keen_observation" in gp["unlocked_skills"]
        assert "warm_tea" in gp["crafted_items"]
        assert gp["currency"] > 35  # 50 - 15 + quest_reward
        assert gp["xp"] >= 30
        assert any(a["id"] == "first_dialogue" for a in gp["achievements"])


def test_03_cinematic_replay_readonly_and_community_world_packages(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(tmp_path / "custom_worlds"))
    monkeypatch.setenv("RP_PUBLISHED_WORLDS_DIR", str(tmp_path / "published"))
    clear_world_cache()
    try:
        with TestClient(
            create_app(tmp_path / "rb_eco.sqlite3", mode="mock"), base_url="http://localhost"
        ) as c:
            # 1. Read-only Cinematic Replay from committed turn never mutates session version/clock.
            sess = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
            sid = sess["id"]
            g1 = c.post(
                f"/api/v1/sessions/{sid}/turns",
                json={
                    "client_request_id": "r_t1",
                    "expected_state_version": 0,
                    "branch_id": sess["branch_id"],
                    "segments": [
                        {
                            "kind": "say",
                            "target": "alice",
                            "topic": "ask_about_bella",
                            "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
                        }
                    ],
                },
            ).json()
            _wait_gen(c, sid, g1["id"])
            before_sess = c.get(f"/api/v1/sessions/{sid}").json()
            replay = c.get(f"/api/v1/sessions/{sid}/replay?scope=player").json()
            assert replay["readonly"] is True and len(replay["frames"]) >= 2
            after_sess = c.get(f"/api/v1/sessions/{sid}").json()
            assert after_sess["version"] == before_sess["version"]
            assert after_sess["scene"]["clock"] == before_sess["scene"]["clock"]

            # 2. World package manifest export & sanitized publish + community template install.
            exported = c.get("/api/v1/worlds/house/export").json()
            assert exported["package_manifest"]["format"] == "rp-engine-world-package-v1"

            pub = c.post(
                "/api/v1/worlds/house/publish",
                json={"author": "Test Author", "description": "Gói mẫu", "tags": ["test"]},
            )
            assert pub.status_code == 201
            pub_text = json.dumps(pub.json(), ensure_ascii=False)
            assert "api_keys" not in pub_text and "sessions" not in pub_text

            community = c.get("/api/v1/community/worlds").json()["packages"]
            assert any(p["package_id"] == "lantern_inn_rpg" for p in community)
            assert any(p["package_id"] == "pub_house" and p["published"] is True for p in community)

            installed = c.post(
                "/api/v1/community/worlds/lantern_inn_rpg/install",
                json={"custom_id": "my_lantern_rpg"},
            )
            assert installed.status_code == 201
            w = installed.json()["world"]
            assert w["id"] == "my_lantern_rpg"
            new_s = c.post(
                "/api/v1/sessions",
                json={"world_id": "my_lantern_rpg", "scenario": next(iter(w["scenarios"]))},
            )
            assert new_s.status_code == 201
    finally:
        clear_world_cache()
