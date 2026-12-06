from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.service import MockBackend, Result

T1 = [
    {"kind": "thought", "text": "canary_owner_only_f257c8"},
    {
        "kind": "say",
        "target": "alice",
        "topic": "ask_about_bella",
        "text": "Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.",
    },
]
T2 = [
    {"kind": "open", "target": "kitchen_door"},
    {"kind": "move", "target": "kitchen"},
    {
        "kind": "say",
        "target": "bella",
        "topic": "explain_absence",
        "text": "Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.",
    },
]
T3 = [
    {"kind": "say", "target": "bella", "topic": "mother_recovered", "text": "Mẹ tôi ổn rồi."},
    {"kind": "invite", "target": "alice"},
    {"kind": "invite", "target": "celine"},
    {
        "kind": "say",
        "target": "bella",
        "topic": "no_pressure",
        "text": "Cậu không cần phải tha thứ ngay đâu.",
    },
]


class SpyBackend(MockBackend):
    def __init__(self, *, bad_writer=False):
        self.cognition = []
        self.writer = []
        self.bad_writer = bad_writer

    async def cognize(self, context):
        self.cognition.append(context)
        return await super().cognize(context)

    async def express(self, context):
        self.writer.append(context)
        if self.bad_writer:
            self.bad_writer = False
            return Result(
                {"messages": [{"step_id": "bogus", "speaker_id": "user", "text": "draft-secret"}]},
                {},
            )
        return await super().express(context)


def client(path, backend=None):
    return TestClient(create_app(path, mode="mock", backend=backend), base_url="http://localhost")


def request_meta(session, req):
    return {
        "client_request_id": req,
        "expected_state_version": session["version"],
        "branch_id": session["branch_id"],
    }


def new(c, scenario="golden"):
    response = c.post("/api/v1/sessions", json={"scenario": scenario})
    assert response.status_code == 201, response.text
    return response.json(), "/api/v1/sessions/" + response.json()["id"]


def submit(c, path, session, req, segments):
    response = c.post(path + "/turns", json={**request_meta(session, req), "segments": segments})
    assert response.status_code == 202, response.text
    return response.json()["id"]


def settle(c, path, gid):
    url = path + "/generations/" + gid
    stream = c.get(url + "/stream")
    assert stream.status_code == 200
    assert "event: terminal" in stream.text
    assert '"messages"' not in stream.text and '"plan"' not in stream.text
    return c.get(url).json(), c.get(path).json()


def test_golden_three_turns_api_and_ownership(tmp_path):
    path_db = tmp_path / "gold.sqlite3"
    backend = SpyBackend()
    with client(path_db, backend) as c:
        s, url = new(c)
        for i, (segments, clock) in enumerate(
            zip([T1, T2, T3], ["19:00:20", "19:01:00", "19:01:45"]), 1
        ):
            gid = submit(c, url, s, f"turn-{i}", segments)
            # Same request ID and expected base must return the first generation, not charge again.
            assert gid == submit(c, url, s, f"turn-{i}", segments)
            gen, s = settle(c, url, gid)
            assert gen["status"] == "committed", gen
            assert gen["api_calls"] == 2 and s["version"] == i
            assert s["scene"]["clock"] == clock
        assert len(backend.cognition) == len(backend.writer) == 3
        assert set(backend.writer[0]) == {"steps"}
        assert any(m["speaker_id"] == "alice" for m in s["messages"])
        assert any(m["speaker_id"] == "celine" for m in s["messages"])
        assert s["scene"]["location"] == "Nhà bếp"
        assert "state" not in s and "plan" not in str(gen)
        assert "canary_owner_only_f257c8" not in repr((backend.cognition, backend.writer, s, gen))
    assert b"canary_owner_only_f257c8" not in path_db.read_bytes()


def test_locked_door_does_not_admit_speech(tmp_path):
    backend = SpyBackend()
    with client(tmp_path / "locked.db", backend) as c:
        s, url = new(c, "locked")
        gid = submit(c, url, s, "blocked", T2)
        g, s = settle(c, url, gid)
        assert g["status"] == "committed", g
        assert g["api_calls"] == 0 and g["can_retry"] is False
        assert backend.cognition == [] and backend.writer == []
        assert s["scene"]["location"] == "Phòng khách"
        assert not any(m["speaker_id"] == "bella" for m in s["messages"])
        assert not any("nhập viện" in m["text"] for m in s["messages"])


def test_abort_persists_checkpoint_and_retry_forks_after_restart(tmp_path):
    path_db = tmp_path / "rollback.db"
    first = SpyBackend(bad_writer=True)
    with client(path_db, first) as c:
        s, url = new(c)
        root = s["branch_id"]
        gid = submit(c, url, s, "abort-me", T1)
        failed, same = settle(c, url, gid)
        assert failed["status"] == "failed" and failed["can_retry"]
        assert same["version"] == 0 and same["messages"] == s["messages"]
        assert same["branch_id"] == root and "draft-secret" not in str(same)
    second = SpyBackend()
    with client(path_db, second) as c:
        s = c.get(url).json()
        assert s["last_generation"]["id"] == gid
        r = c.post(f"{url}/generations/{gid}/retry", json=request_meta(s, "retry"))
        assert r.status_code == 202, r.text
        final, fork = settle(c, url, r.json()["id"])
        assert final["status"] == "committed" and final["api_calls"] == 1
        assert fork["version"] == 1 and fork["branch_id"] != root
        assert not second.cognition and len(second.writer) == 1
        assert first.writer[0] == second.writer[0]
        switch = c.post(
            url + "/branches/switch",
            json={
                "branch_id": root,
                "expected_branch_id": fork["branch_id"],
                "expected_state_version": fork["version"],
            },
        )
        assert switch.status_code == 200 and switch.json()["version"] == 0


def test_full_retry_before_plan_survives_restart_and_repeated_failure(tmp_path):
    class UnavailableModel(MockBackend):
        async def cognize(self, context):
            raise TimeoutError

    db = tmp_path / "full-retry.sqlite3"
    with client(db, UnavailableModel()) as c:
        session, url = new(c)
        submitted = c.post(url + "/turns", json={**request_meta(session, "first"), "segments": T1})
        assert submitted.status_code == 202
        assert submitted.json()["can_full_retry"] is False
        failed_id = submitted.json()["id"]
        failed, fresh = settle(c, url, failed_id)
        assert (failed["error"], failed["can_retry"], failed["can_full_retry"]) == (
            "timeout",
            False,
            True,
        )
        assert "input_segments" not in failed
        assert not fresh["turn_history"]
        again = c.post(
            f"{url}/generations/{failed_id}/retry",
            json={**request_meta(fresh, "again"), "mode": "full"},
        )
        assert again.status_code == 202
        second_id = again.json()["id"]
        second, unchanged = settle(c, url, second_id)
        assert second["can_full_retry"] and not second["can_retry"]
        assert unchanged["version"] == 0

    with client(db, MockBackend()) as c:
        fresh = c.get(url).json()
        assert fresh["last_generation"]["id"] == second_id
        assert fresh["last_generation"]["can_full_retry"]
        resumed = c.post(
            f"{url}/generations/{second_id}/retry",
            json={**request_meta(fresh, "resume"), "mode": "full"},
        )
        assert resumed.status_code == 202
        done, fork = settle(c, url, resumed.json()["id"])
        assert done["status"] == "committed" and done["api_calls"] == 2
        assert fork["branch_id"] != session["branch_id"] and fork["version"] == 1
        assert len(fork["branches"]) == 2


def test_boundary_rejects_external_origin_and_redacts_invalid_input(tmp_path):
    with client(tmp_path / "access.db") as c:
        assert (
            c.post(
                "/api/v1/sessions", json={}, headers={"Origin": "https://elsewhere.invalid"}
            ).status_code
            == 403
        )
        assert c.get("/api/v1/health", headers={"Host": "wrong.invalid"}).status_code == 400
        s, url = new(c)
        r = c.post(
            url + "/turns",
            json={
                **request_meta(s, "private"),
                "segments": [
                    {"kind": "thought", "text": "redact-me", "unknown": "do-not-echo"},
                ],
            },
        )
        assert r.status_code == 422 and "redact-me" not in r.text and "do-not-echo" not in r.text

        def small_chunks():
            yield b'{"scenario":'
            yield b'"golden"}'

        ok = c.post(
            "/api/v1/sessions",
            content=small_chunks(),
            headers={"Content-Type": "APPLICATION/JSON; charset=utf-8"},
        )
        assert ok.status_code == 201, ok.text

        def large_chunks():
            yield b'{"scenario":"golden","pad":"'
            yield b"x" * 100_000
            yield b'"}'

        too_big = c.post(
            "/api/v1/sessions",
            content=large_chunks(),
            headers={"Content-Type": "application/json"},
        )
        assert too_big.status_code == 413
        assert too_big.json() == {"detail": {"code": "payload_too_large"}}


def test_live_budget_model_deadline_preserves_history(tmp_path):
    import asyncio

    class SlowWriter(SpyBackend):
        async def express(self, context):
            self.writer.append(context)
            await asyncio.sleep(5)
            raise AssertionError("must not reach this line after deadline")

    backend = SlowWriter()
    app = create_app(tmp_path / "deadline.db", mode="mock", backend=backend, deadline=0.25)
    with TestClient(app, base_url="http://localhost") as c:
        s, url = new(c)
        gid = submit(c, url, s, "timeout", T1)
        g, current = settle(c, url, gid)
        assert g["status"] == "failed" and g["error"] == "timeout" and g["can_retry"]
        assert g["api_calls"] == 2 and len(backend.cognition) == len(backend.writer) == 1
        assert current["version"] == 0 and not current["messages"]
        assert current["branch_id"] == s["branch_id"]


def test_historical_retry_truncates_transcript_and_keeps_old_branch(tmp_path):
    with client(tmp_path / "history.db") as c:
        s0, url = new(c)
        gid1 = submit(c, url, s0, "first", T1)
        _, s1 = settle(c, url, gid1)
        gid2 = submit(c, url, s1, "second", T2)
        _, s2 = settle(c, url, gid2)
        assert s2["scene"]["location"] == "Nhà bếp"
        r = c.post(url + f"/generations/{gid1}/retry", json=request_meta(s2, "past"))
        assert r.status_code == 202, r.text
        final, branch = settle(c, url, r.json()["id"])
        assert final["api_calls"] == 1 and final["status"] == "committed"
        assert branch["branch_id"] != s0["branch_id"] and branch["version"] == 1
        assert branch["scene"]["location"] == "Phòng khách"
        assert not any("nhập viện" in m["text"] for m in branch["messages"])
        reply = c.post(
            url + "/branches/switch",
            json={
                "branch_id": s2["branch_id"],
                "expected_branch_id": branch["branch_id"],
                "expected_state_version": branch["version"],
            },
        )
        assert reply.status_code == 200
        assert reply.json()["messages"] == s2["messages"]


def test_free_text_close_door_and_inspector_isolation(tmp_path):
    path_db = tmp_path / "v02.sqlite3"
    backend = SpyBackend()
    with client(path_db, backend) as c:
        s0, url = new(c)
        gid1 = c.post(
            url + "/turns",
            json={
                **request_meta(s0, "free-1"),
                "raw_text": '*mở cửa bếp, đi vào nhà bếp* (CANARY_THOUGHT_V02) "Chào Bella!"',
            },
        ).json()["id"]
        g1, s1 = settle(c, url, gid1)
        assert g1["status"] == "committed" and g1["api_calls"] == 2
        assert s1["scene"]["location"] == "Nhà bếp"
        assert len(s1["turn_history"]) == 1 and s1["turn_history"][0]["id"] == gid1
        assert "CANARY_THOUGHT_V02" not in repr((backend.cognition, backend.writer, s1))

        # Closing the kitchen door and stepping back out isolates subsequent speech in living_room.
        gid2 = c.post(
            url + "/turns",
            json={
                **request_meta(s1, "free-2"),
                "raw_text": '*đi ra phòng khách, đóng cửa bếp* *mỉm cười* "Alice ơi, tớ quay lại rồi."',
            },
        ).json()["id"]
        g2, s2 = settle(c, url, gid2)
        assert g2["status"] == "committed"
        assert s2["scene"]["location"] == "Phòng khách"
        assert s2["scene"]["exits"][0]["door_state"] == "closed"
        assert any(m["kind"] == "action" and m["text"] == "mỉm cười" for m in s2["messages"])
        assert len(s2["turn_history"]) == 2

        insp = c.get(url + "/inspector").json()
        assert insp["version"] == 2
        assert len(insp["characters"]) == 3
        bella = next(ch for ch in insp["characters"] if ch["id"] == "bella")
        alice = next(ch for ch in insp["characters"] if ch["id"] == "alice")
        assert all("Alice ơi" not in m["content"] for m in bella["recent_memories"])
        assert any("Alice ơi" in m["content"] for m in alice["recent_memories"])
        assert "CANARY_THOUGHT_V02" not in repr(insp)
    assert b"CANARY_THOUGHT_V02" not in path_db.read_bytes()
