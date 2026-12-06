import gzip
import hashlib
import json
from pathlib import Path

from fastapi.testclient import TestClient

from rp_engine.api import create_app

BASELINE = Path(__file__).resolve().parent / "fixtures/v06_branched"


def test_frozen_v06_branched_save_upgrade_and_restart(tmp_path, monkeypatch):
    source = BASELINE / "save.sqlite3.gz"
    manifest = json.loads((BASELINE / "manifest.json").read_text(encoding="utf-8"))
    frozen = gzip.decompress(source.read_bytes())
    assert hashlib.sha256(frozen).hexdigest() == manifest["sqlite_sha256"]
    db = tmp_path / "upgrade.sqlite3"
    db.write_bytes(frozen)
    monkeypatch.setenv("RP_EMBEDDING_MODE", "local")
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("RP_MAX_CLIENT_SCOPE", "debug")
    url = "/api/v1/sessions/" + manifest["session_id"]
    branches = manifest["branches"]
    exports = {
        branch["id"]: json.loads(
            (
                BASELINE / f"{'main' if branch['parent_branch_id'] is None else 'fork'}-author.json"
            ).read_text(encoding="utf-8")
        )
        for branch in branches
    }

    def body(response, status=200):
        assert response.status_code == status, response.text
        return response.json()

    def switch(client, current, target):
        if current["branch_id"] == target:
            return current
        return body(
            client.post(
                url + "/branches/switch",
                json={
                    "branch_id": target,
                    "expected_branch_id": current["branch_id"],
                    "expected_state_version": current["version"],
                },
            )
        )

    def check_export(client, current, expected):
        actual = body(client.get(url + "/export", params={"scope": "author"}))
        assert actual["messages"] == expected["messages"]
        assert actual["state"] == expected["state"]
        assert current["version"] == expected["state"]["turn"]

    with TestClient(create_app(db, mode="mock"), base_url="http://localhost") as client:
        current = body(client.get(url))
        assert current["branch_id"] == manifest["active_branch_id"]
        assert current["branches"] == branches
        for branch in branches:
            current = switch(client, current, branch["id"])
            check_export(client, current, exports[branch["id"]])
        for branch in branches:
            current = switch(client, current, branch["id"])
            generation = body(
                client.post(
                    url + "/turns",
                    json={
                        "client_request_id": "upgrade-play-" + branch["id"],
                        "expected_state_version": current["version"],
                        "branch_id": branch["id"],
                        "segments": [
                            {
                                "kind": "say",
                                "target": "bella"
                                if branch["parent_branch_id"] is None
                                else "alice",
                                "text": "Branch continuation " + branch["id"],
                            }
                        ],
                    },
                ),
                202,
            )
            stream = client.get(url + "/generations/" + generation["id"] + "/stream")
            assert stream.status_code == 200 and "event: terminal" in stream.text
            done = body(client.get(url + "/generations/" + generation["id"]))
            assert done["status"] == "committed", done
            current = body(client.get(url))
            assert current["branch_id"] == branch["id"]
            assert current["version"] == branch["version"] + 1
        saved = {branch["id"]: None for branch in branches}
        for branch in branches:
            current = switch(client, current, branch["id"])
            saved[branch["id"]] = body(client.get(url + "/export", params={"scope": "author"}))

    with TestClient(create_app(db, mode="mock"), base_url="http://localhost") as client:
        current = body(client.get(url))
        for branch in branches:
            current = switch(client, current, branch["id"])
            check_export(client, current, saved[branch["id"]])
            assert current["version"] == branch["version"] + 1
            messages = str(saved[branch["id"]]["messages"])
            assert "Branch continuation " + branch["id"] in messages
            other = next(item["id"] for item in branches if item["id"] != branch["id"])
            assert "Branch continuation " + other not in messages
