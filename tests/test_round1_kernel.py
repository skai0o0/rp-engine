import asyncio
import json
import sqlite3
from time import sleep
from typing import get_args

import pytest
import yaml
from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.contracts import Modality, RetryRequest, Segment, TurnRequest
from rp_engine.parser import parse_free_text
from rp_engine.service import MockBackend, Result, TurnService
from rp_engine.store import Store
from rp_engine.world import initial_state, project_turn
from rp_engine.worlds import load_world


def test_lifecycle_hooks_do_not_publish_an_aborted_turn_and_retry_from_s1(tmp_path):
    class FailFirstWriter(MockBackend):
        async def express(self, context):
            return Result({"messages": []}, {})

    async def run():
        path = tmp_path / "lifecycle.sqlite3"
        store = Store(path)
        session = store.create_session("golden", initial_state())
        sid, root = session["id"], session["branch_id"]
        notices = []
        hook_names = (
            "before_action",
            "after_action",
            "before_cognition",
            "after_cognition",
            "before_expression",
            "after_expression",
            "before_commit",
            "after_commit",
        )
        service = TurnService(
            store, FailFirstWriter(), hooks={name: (notices.append,) for name in hook_names}
        )
        claim = service.submit(
            sid,
            TurnRequest(
                client_request_id="turn",
                expected_state_version=0,
                branch_id=root,
                raw_text='*mở cửa bếp* "Chào Alice!"',
            ),
        )
        await asyncio.gather(*service.tasks)
        failed = store.generation(sid, claim["id"])
        assert failed["status"] == "failed" and failed["api_calls"] == 2
        assert failed["error"] == "writer_plan_mismatch"
        assert store.session(sid)["version"] == 0
        assert store.list_events(sid) == []
        assert store.cognition_checkpoint(sid, claim["id"])["proposal"]["candidates"]
        assert {notice.stage for notice in notices if notice.action_id} == {"CONTEXT_BUILD"}
        assert [notice.outcome for notice in notices if notice.outcome] == ["ok", "ok"]
        assert {"before_commit", "after_commit"}.isdisjoint(
            notice["name"] for notice in failed["metrics"]["lifecycle"]["hooks"]
        )
        assert failed["metrics"]["lifecycle"]["stages"] == [
            "TURN_START",
            "INPUT_RECEIVED",
            "CONTEXT_BUILD",
            "BEFORE_COGNITION",
            "COGNITION",
            "AFTER_COGNITION",
            "SIMULATION",
            "BEFORE_EXPRESSION",
            "EXPRESSION",
            "AFTER_EXPRESSION",
            "TURN_END",
        ]

        store = Store(path)
        store.recover()
        notices.clear()

        def verify_committed(notice):
            assert store.generation(sid, notice.generation_id)["status"] == "committed"
            notices.append(notice)

        service = TurnService(
            store,
            MockBackend(),
            hooks={
                **{name: (notices.append,) for name in hook_names},
                "after_commit": (verify_committed,),
            },
        )
        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id="retry",
                expected_state_version=0,
                branch_id=root,
                mode="decision",
            ),
            retry_of=claim["id"],
        )
        await asyncio.gather(*service.tasks)
        done = store.generation(sid, retry["id"])
        assert done["status"] == "committed" and done["api_calls"] == 1
        assert done["plan"]["expression"]["steps"]
        assert [notice.stage for notice in notices] == [
            "BEFORE_EXPRESSION",
            "AFTER_EXPRESSION",
            "STATE_COMMIT",
            "STATE_COMMIT",
        ]
        assert [event["kind"] for event in store.list_events(sid)] == ["open", "say", "npc_say"]
        assert store.list_events(sid, root) == []

        claim = service.submit(
            sid,
            TurnRequest(
                client_request_id="next",
                expected_state_version=1,
                branch_id=done["branch_id"],
                raw_text='"Chào Alice!"',
            ),
        )
        await asyncio.gather(*service.tasks)
        next_turn = store.generation(sid, claim["id"])
        assert next_turn["status"] == "committed"
        assert next_turn["metrics"]["lifecycle"]["stages"] == [
            "TURN_START",
            "INPUT_RECEIVED",
            "CONTEXT_BUILD",
            "BEFORE_COGNITION",
            "COGNITION",
            "AFTER_COGNITION",
            "SIMULATION",
            "BEFORE_EXPRESSION",
            "EXPRESSION",
            "AFTER_EXPRESSION",
            "STATE_COMMIT",
            "TURN_END",
        ]
        assert {item["name"] for item in next_turn["metrics"]["lifecycle"]["hooks"]} == set(
            hook_names
        )

    asyncio.run(run())


def test_event_write_failure_rolls_back_all_events_and_snapshot(tmp_path):
    async def run():
        path = tmp_path / "event-failure.sqlite3"
        store = Store(path)
        session = store.create_session("locked", initial_state("locked"))
        sid, root = session["id"], session["branch_id"]
        with sqlite3.connect(path) as db:
            db.execute(
                """CREATE TRIGGER deny_blocked_event BEFORE INSERT ON events
                   WHEN NEW.kind = 'say' BEGIN SELECT RAISE(ABORT, 'injected event failure'); END"""
            )
        service = TurnService(store, MockBackend())
        request = TurnRequest(
            client_request_id="fails",
            expected_state_version=0,
            branch_id=root,
            raw_text='*mở cửa bếp rồi đi vào* "Chào Bella!"',
        )
        failed = service.submit(sid, request)
        await asyncio.gather(*service.tasks)
        assert store.generation(sid, failed["id"])["status"] == "failed"
        assert store.session(sid)["version"] == 0
        assert store.list_events(sid) == []

        with sqlite3.connect(path) as db:
            db.execute("DROP TRIGGER deny_blocked_event")
        done = service.submit(sid, request.model_copy(update={"client_request_id": "passes"}))
        await asyncio.gather(*service.tasks)
        assert store.generation(sid, done["id"])["status"] == "committed"
        opened, moved, said = store.list_events(sid)
        assert [event["kind"] for event in (opened, moved, said)] == ["open", "move", "say"]
        assert said["payload"]["caused_by"] == moved["id"]
        assert said["witnesses"] == ["user"]

    asyncio.run(run())


@pytest.mark.parametrize("listener_status", ["sleeping", "awake", "busy"])
def test_d03_committed_speech_witnesses_follow_listener_status(tmp_path, listener_status):
    class AliceReplyBackend(MockBackend):
        async def cognize(self, context):
            actors = [actor for actor in context["actors"] if actor["npc_id"] == "alice"]
            return await super().cognize({**context, "actors": actors})

    async def run():
        store = Store(tmp_path / "speech-witnesses.sqlite3")
        state = initial_state("golden")
        state["positions"]["celine"] = state["positions"]["user"]
        state["actor_status"]["celine"] = listener_status
        session = store.create_session("golden", state)
        sid, branch_id = session["id"], session["branch_id"]
        service = TurnService(store, AliceReplyBackend())
        claim = service.submit(
            sid,
            TurnRequest(
                client_request_id="speech-witnesses",
                expected_state_version=0,
                branch_id=branch_id,
                segments=[Segment(kind="say", target="alice", volume="normal", text="Chào Alice!")],
            ),
        )
        await asyncio.gather(*service.tasks)

        done = store.generation(sid, claim["id"])
        assert done["status"] == "committed" and done["api_calls"] == 2
        assert done["branch_id"] == branch_id and done["committed_version"] == 1
        said, reply = store.list_events(sid, branch_id)
        assert (said["kind"], said["actor_id"]) == ("say", "user")
        assert (reply["kind"], reply["actor_id"]) == ("npc_say", "alice")
        assert said["turn"] == reply["turn"] == 1
        [step] = done["plan"]["expression"]["steps"]
        assert step["step_id"] == reply["id"]

        committed = store.session(sid)["state"]
        assert committed["positions"]["celine"] == committed["positions"]["alice"]
        assert committed["actor_status"]["celine"] == listener_status
        audience = {"user"}
        if listener_status == "awake":
            audience.add("celine")
        witnesses = audience | {"alice"}
        assert set(said["witnesses"]) == witnesses
        assert set(step["audience_ids"]) == audience
        assert set(reply["witnesses"]) == witnesses
        assert set(committed["memories"]["mem_t1_u1"]["witnesses"]) == witnesses
        assert set(committed["memories"]["mem_t1_n1"]["witnesses"]) == witnesses
        player_log, reply_log = committed["recent_log"]
        assert (player_log["speaker_id"], reply_log["speaker_id"]) == ("user", "alice")
        assert set(player_log["witnesses"]) == set(reply_log["witnesses"]) == witnesses

        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id="retry-witnesses",
                expected_state_version=1,
                branch_id=branch_id,
                mode="expression",
            ),
            retry_of=done["id"],
        )
        await asyncio.gather(*service.tasks)
        regenerated = store.generation(sid, retry["id"])
        assert regenerated["status"] == "committed" and regenerated["api_calls"] == 1
        fork = regenerated["branch_id"]
        assert fork != branch_id
        assert regenerated["base_branch_id"] == branch_id and regenerated["base_version"] == 0
        assert regenerated["committed_version"] == 1
        retry_say, retry_reply = store.list_events(sid, fork)
        assert (retry_say["id"], retry_reply["id"]) == (said["id"], reply["id"])
        assert retry_say["branch_id"] == retry_reply["branch_id"] == fork
        assert set(retry_say["witnesses"]) == set(retry_reply["witnesses"]) == witnesses
        fork_state = store.session(sid)["state"]
        assert set(fork_state["memories"]["mem_t1_n1"]["witnesses"]) == witnesses
        assert store.list_events(sid, branch_id) == [said, reply]
        assert store.switch(sid, branch_id, fork, 1)["state"] == committed

    asyncio.run(run())


def test_d03_unsafe_legacy_audience_requires_replanning_on_new_branch(tmp_path):
    class CaptureWriter(MockBackend):
        def __init__(self):
            super().__init__()
            self.audiences = []

        async def express(self, context):
            self.audiences.append([step["audience_ids"] for step in context["steps"]])
            return await super().express(context)

    async def run():
        path = tmp_path / "legacy-audience.sqlite3"
        store = Store(path)
        state = initial_state("golden")
        state["positions"]["celine"] = state["positions"]["user"]
        state["actor_status"]["celine"] = "sleeping"
        session = store.create_session("golden", state)
        sid, root = session["id"], session["branch_id"]
        service = TurnService(store, MockBackend())
        claim = service.submit(
            sid,
            TurnRequest(
                client_request_id="original-speech",
                expected_state_version=0,
                branch_id=root,
                segments=[Segment(kind="say", target="alice", volume="normal", text="Chào Alice!")],
            ),
        )
        await asyncio.gather(*service.tasks)
        original = store.generation(sid, claim["id"])
        assert original["status"] == "committed" and original["api_calls"] == 2
        old_state = store.session(sid)["state"]
        old_messages = store.session(sid)["messages"]
        old_events = store.list_events(sid, root)

        # Reproduce the audience list stored by a pre-D03 Expression plan.
        old_plan = original["plan"]
        old_plan["expression"].pop("reply_perception_version", None)
        [legacy_step] = old_plan["expression"]["steps"]
        legacy_step["audience_ids"] = ["user", "celine"]
        with sqlite3.connect(path) as db:
            db.execute(
                "UPDATE generations SET plan = ? WHERE id = ?",
                (json.dumps(old_plan), original["id"]),
            )

        store = Store(path)
        store.recover()
        backend = CaptureWriter()
        service = TurnService(store, backend)
        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id="retry-speech",
                expected_state_version=1,
                branch_id=root,
                mode="expression",
            ),
            retry_of=original["id"],
        )
        await asyncio.gather(*service.tasks)
        rejected = store.generation(sid, retry["id"])
        assert rejected["status"] == "failed" and rejected["api_calls"] == 0
        assert rejected["error"] == "retry_unavailable"
        assert backend.audiences == []
        assert store.session(sid)["branch_id"] == root
        assert store.session(sid)["version"] == 1
        assert store.list_events(sid, root) == old_events

        recovery = service.submit(
            sid,
            RetryRequest(
                client_request_id="replan-speech",
                expected_state_version=1,
                branch_id=root,
                mode="full",
            ),
            retry_of=original["id"],
        )
        await asyncio.gather(*service.tasks)
        done = store.generation(sid, recovery["id"])
        assert done["status"] == "committed" and done["api_calls"] == 2
        fork = done["branch_id"]
        assert fork != root and done["base_branch_id"] == root and done["base_version"] == 0
        assert done["committed_version"] == 1
        assert backend.audiences == [[["user"]]]
        said, reply = store.list_events(sid, fork)
        assert (said["kind"], reply["kind"]) == ("say", "npc_say")
        assert said["branch_id"] == reply["branch_id"] == fork
        assert set(said["witnesses"]) == set(reply["witnesses"]) == {"user", "alice"}

        reopened = Store(path)
        reopened.recover()
        fork_state = reopened.session(sid)["state"]
        assert set(fork_state["memories"]["mem_t1_n1"]["witnesses"]) == {"user", "alice"}
        assert reopened.list_events(sid, root) == old_events
        assert reopened.generation(sid, original["id"])["plan"] == old_plan
        source = reopened.switch(sid, root, fork, 1)
        assert source["state"] == old_state and source["messages"] == old_messages

    asyncio.run(run())


def test_legacy_save_reopens_and_retries_with_current_prompt_versions(tmp_path):
    async def run():
        path = tmp_path / "legacy.sqlite3"
        store = Store(path)
        session = store.create_session("golden", initial_state())
        sid, root = session["id"], session["branch_id"]
        service = TurnService(store, MockBackend())
        claim = service.submit(
            sid,
            TurnRequest(
                client_request_id="old-turn",
                expected_state_version=0,
                branch_id=root,
                raw_text='"Chào Alice!"',
            ),
        )
        await asyncio.gather(*service.tasks)
        old = store.generation(sid, claim["id"])
        old_plan = old["plan"]
        del old_plan["prompt_versions"]
        with sqlite3.connect(path) as db:
            db.execute("ALTER TABLE generations DROP COLUMN cognition_checkpoint")
            db.execute(
                "UPDATE generations SET plan = ?, metrics = '{}' WHERE id = ?",
                (json.dumps(old_plan), claim["id"]),
            )

        reopened = Store(path)
        reopened.recover()
        assert reopened.cognition_checkpoint(sid, claim["id"]) is None
        service = TurnService(reopened, MockBackend())
        retry = service.submit(
            sid,
            RetryRequest(
                client_request_id="retry-old",
                expected_state_version=1,
                branch_id=root,
                mode="expression",
            ),
            retry_of=claim["id"],
        )
        await asyncio.gather(*service.tasks)
        done = reopened.generation(sid, retry["id"])
        assert done["status"] == "committed" and done["api_calls"] == 1
        assert done["metrics"]["prompt_version_source"] == "legacy_current"
        assert reopened.session(sid)["version"] == 1
        assert reopened.session(sid)["branch_id"] != root

    asyncio.run(run())


def test_all_channels_modalities_and_unperformed_door_and_speech_stay_local():
    state = initial_state()
    world = load_world()
    assert [
        Segment(kind=kind, text="test").channel
        for kind in (
            "say",
            "interact",
            "thought",
            "emotion",
            "emote",
            "intention",
            "narration",
            "ooc",
        )
        if kind != "interact"
    ] == ["speech", "thought", "emotion", "expression", "intention", "narration", "ooc"]
    assert Segment(kind="open", target="kitchen_door").channel == "action"
    assert len(get_args(Modality)) == 10
    for modality in get_args(Modality):
        segment = Segment(kind="open", target="kitchen_door", modality=modality)
        projected, context = project_turn(state, [segment.model_dump(exclude_none=True)])
        assert context["events"][0]["modality"] == modality
        assert projected["doors"]["kitchen_door"] == (
            "open" if modality == "performed" else "closed"
        )

    thoughts = []
    segments = parse_free_text(
        '[emotion: bối rối] Tôi định nói "NO_INTENTION" '
        '"Chào (NO_PRIVACY (NO_NESTED)) Alice!" [ooc: NO_OOC]',
        world,
        state,
        private_thoughts=thoughts,
    )
    assert [segment["kind"] for segment in segments] == ["emotion", "intention", "say", "ooc"]
    assert thoughts == ["NO_PRIVACY (NO_NESTED)"]
    _, context = project_turn(state, segments)
    assert not any(secret in repr(context) for secret in ("NO_INTENTION", "NO_PRIVACY", "NO_OOC"))
    _, context = project_turn(state, parse_free_text("Lời nhập không đánh dấu", world, state))
    assert context["actors"] == []
    assert context["events"][0]["outcome"] == "not_performed"
    _, context = project_turn(
        state, [{"kind": "say", "modality": "thought", "text": "LEGACY_PRIVATE_THOUGHT"}]
    )
    assert context["events"] == [] and context["actors"] == []


def test_native_world_compiles_yaml_character_pack_into_actual_session(tmp_path, monkeypatch):
    monkeypatch.setenv("RP_CUSTOM_WORLDS_DIR", str(tmp_path / "compiled"))
    source = {
        "id": "compile_lab",
        "name": "Compiled Lab",
        "clock_seconds": 42,
        "locations": {"studio": {"name": "Studio"}},
        "positions": {"user": "studio", "bella": "studio"},
        "actors": {"bella": {"character_pack": "bella"}},
        "scenarios": {"demo": {"label": "Demo", "doors": {}}},
    }
    with TestClient(create_app(tmp_path / "world.sqlite3"), base_url="http://localhost") as client:
        bad = {**source, "actors": {"bella": {"character_pack": "../bella"}}}
        response = client.post("/api/v1/worlds/compile", json={"payload": bad})
        assert response.status_code == 422
        assert response.json()["detail"]["code"] == "invalid_character_pack"
        response = client.post(
            "/api/v1/worlds/compile", json={"format": "yaml", "document": yaml.safe_dump(source)}
        )
        assert response.status_code == 201, response.json()
        actor = response.json()["world"]["actors"]["bella"]
        assert all(
            actor[key] for key in ("soul", "voice_examples", "personality", "boundaries", "skills")
        )
        response = client.post(
            "/api/v1/worlds/compile", json={"payload": {**source, "id": "compile_json"}}
        )
        assert response.status_code == 201
        session = client.post(
            "/api/v1/sessions", json={"world_id": source["id"], "scenario": "demo"}
        ).json()
        url = f"/api/v1/sessions/{session['id']}"
        response = client.post(
            f"{url}/turns",
            json={
                "client_request_id": "world-turn",
                "branch_id": session["branch_id"],
                "expected_state_version": 0,
                "raw_text": '"Bella à, chào cậu!"',
            },
        )
        assert response.status_code == 202, response.json()
        generation_url = f"{url}/generations/{response.json()['id']}"
        for _ in range(300):
            generation = client.get(generation_url).json()
            if generation["status"] != "running":
                break
            sleep(0.01)
        assert generation["status"] == "committed" and generation["api_calls"] == 2
        event = client.get(f"{url}/events").json()["events"][-1]
        assert event["actor_id"] == "bella"
        assert event["world_clock"] == 62
