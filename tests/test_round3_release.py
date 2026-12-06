import json

from fastapi.testclient import TestClient
from test_api import T1, T2, T3, request_meta, settle, submit

from rp_engine.api import create_app
from rp_engine.plugins import ALL_PLUGIN_MODULES, normalize_plugins_config
from rp_engine.worlds import clear_world_cache, save_custom_world


def test_package_review_sanitization_and_immutable_versions(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(tmp_path / "worlds"))
    monkeypatch.setenv("RP_PUBLISHED_WORLDS_DIR", str(tmp_path / "packages"))
    monkeypatch.setenv("RP_ASSETS_DIR", str(tmp_path / "assets"))
    canary = "private_session_canary"
    payload = {
        "id": "versioned_world", "name": "Góc đọc sách",
        "locations": {"token": {"name": "Thư viện"}},
        "actors": {"hoa": {"name": "Hoa"}},
        "world_lore": {"public": "Cửa mở lúc bình minh", "api_key": canary},
        "initial_memories": {"mem_private": {"content": canary, "witnesses": ["hoa"]}},
        "entity_registry": {"actor": canary},
    }
    save_custom_world(payload)
    try:
        with TestClient(create_app(tmp_path / "pkg.db", mode="mock"), base_url="http://localhost") as c:
            base = "/api/v1/worlds/versioned_world"
            first = c.get(f"{base}/export?version=2.1.0").json()
            manifest = first["package_manifest"]
            assert manifest["version"] == "2.1.0"
            assert first["positions"]["user"] == "token" and "token" in first["locations"]
            assert canary not in json.dumps(first)
            assert first["world_lore"] == {"public": "Cửa mở lúc bình minh"}
            save_body = {"version": "2.1.0", "reviewed_hash": manifest["content_hash"]}
            saved = c.post(f"{base}/publish", json=save_body)
            assert saved.status_code == 201, saved.text
            package_id = saved.json()["package"]["package_id"]
            assert c.post(f"{base}/publish", json=save_body).status_code == 201
            package_file = tmp_path / "packages" / f"{package_id}.package.json"
            assert json.loads(package_file.read_text(encoding="utf-8"))["world"] == first

            save_custom_world({**payload, "name": "Góc đọc mới"})
            assert c.post(f"{base}/publish", json=save_body).json()["detail"]["code"] == "package_review_stale"
            updated = c.get(f"{base}/export?version=2.1.0").json()["package_manifest"]
            assert c.post(f"{base}/publish", json={**save_body, "reviewed_hash": updated["content_hash"]}).json()["detail"]["code"] == "package_version_exists"
            second = c.get(f"{base}/export?version=2.2.0").json()["package_manifest"]
            assert c.post(f"{base}/publish", json={"version": "2.2.0", "reviewed_hash": second["content_hash"]}).status_code == 201
            listing = c.get("/api/v1/community/worlds").json()["packages"]
            assert {p["version"] for p in listing if p["package_id"].startswith("pub_versioned_world")} == {"2.1.0", "2.2.0"}
            assert json.loads(package_file.read_text(encoding="utf-8"))["world"] == first
    finally:
        clear_world_cache()


def test_golden_all_plugins_enabled_and_disabled_with_retry_reload(tmp_path):
    db = tmp_path / "plugin-mvp.db"
    snapshots, roots = [], []
    for enabled in (False, True):
        with TestClient(create_app(db, mode="mock"), base_url="http://localhost") as c:
            session = c.post("/api/v1/sessions", json={"scenario": "golden"}).json()
            path = f"/api/v1/sessions/{session['id']}"
            modules = dict.fromkeys(ALL_PLUGIN_MODULES, enabled)
            updated = c.post(path + "/plugins", json={
                "enabled": enabled, "modules": modules, "expected_branch_id": session["branch_id"],
                "expected_state_version": session["version"],
            })
            assert updated.status_code == 200, updated.text
            for index, segments in enumerate((T1, T2, T3), 1):
                generation = submit(c, path, session, f"turn-{index}", segments)
                final, session = settle(c, path, generation)
                assert final["status"] == "committed" and final["api_calls"] == 2
                assert session["version"] == index
            before = c.get(path + "/presentation").json()["plugins"]
            assert before["enabled"] is enabled and before["modules"] == modules
            assert (before["state"]["currency"] > 50) is enabled
            assert (before["state"]["level"] > 1) is enabled
            assert (before["state"]["factions"]["shared_house"]["reputation"] > 10) is enabled
            assert bool(before["state"]["achievements"]) is enabled
            assert any(quest["status"] == "completed" for quest in before["state"]["quests"]) is enabled
            snapshots.append({key: session[key] for key in ("scene", "messages", "version")})
            roots.append((path, session["branch_id"], before))
            retry = c.post(path + f"/generations/{generation}/retry", json=request_meta(session, "retry-plugin"))
            final, fork = settle(c, path, retry.json()["id"])
            assert final["status"] == "committed" and final["api_calls"] == 1
            assert fork["branch_id"] != session["branch_id"]
            assert c.get(path + "/presentation").json()["plugins"] == before

    assert snapshots[0] == snapshots[1]
    with TestClient(create_app(db, mode="mock"), base_url="http://localhost") as c:
        for path, branch_id, before in roots:
            fork = c.get(path).json()
            assert c.get(path + "/presentation").json()["plugins"] == before
            switched = c.post(path + "/branches/switch", json={
                "branch_id": branch_id, "expected_branch_id": fork["branch_id"],
                "expected_state_version": fork["version"],
            })
            assert switched.status_code == 200
            assert c.get(path + "/presentation").json()["plugins"] == before

    assert not any(normalize_plugins_config({
        "enabled": True, "modules": dict.fromkeys(ALL_PLUGIN_MODULES, False)
    })["modules"].values())
