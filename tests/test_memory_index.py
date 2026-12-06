from __future__ import annotations

import json
import sqlite3

from fastapi.testclient import TestClient

from rp_engine import memory, memory_index
from rp_engine.api import create_app
from rp_engine.memory import retrieve_memories
from rp_engine.service import MockBackend
from rp_engine.store import Store
from rp_engine.world import initial_state
from rp_engine.worlds import load_world


def _index_scopes(path):
    with sqlite3.connect(path) as conn:
        conn.row_factory = sqlite3.Row
        return [dict(row) for row in conn.execute("SELECT * FROM memory_index_scopes ORDER BY id")]


def test_persistent_rag_isolates_acl_and_reuses_vectors_across_restart(tmp_path, monkeypatch):
    world, state = load_world("house"), initial_state()
    state["memories"]["secret"] = {
        "content": "PRIVATE_CELINE_CANARY",
        "retrieval_questions": ["Ai giữ tin bí mật?"],
        "witnesses": ["celine"],
    }
    monkeypatch.setenv("RP_EMBEDDING_MODE", "local")
    embedded = []
    original = memory_index._document_vector

    def spy(provider, document):
        embedded.append(document.content)
        return original(provider, document)

    monkeypatch.setattr(memory_index, "_document_vector", spy)

    path = tmp_path / "rag.sqlite3"
    store = Store(path)
    session = store.create_session("golden", state)
    # Simulate a database created before the derived index tables existed.
    with sqlite3.connect(path) as conn:
        conn.execute("DROP TABLE memory_index_documents")
        conn.execute("DROP TABLE memory_index_scopes")
    store = Store(path)
    assert store.session(session["id"])["state"] == state
    key = session["branch_id"], session["version"]
    trace = []
    ranker = store.memory_index.for_snapshot(*key, state, world, trace=trace)
    expected = retrieve_memories(world, state, "alice", "Vì sao Bella tránh mặt?", ranker=ranker)
    assert {row["id"] for row in expected} == {"mem_082"}
    assert embedded and all("PRIVATE_CELINE_CANARY" not in text for text in embedded)
    assert trace[0]["path"] == "sync"

    scope = _index_scopes(path)[0]
    assert (scope["branch_id"], scope["actor_id"], scope["provider"], scope["dimensions"]) == (
        session["branch_id"],
        "alice",
        "local",
        256,
    )
    with sqlite3.connect(path) as conn:
        fts_name, vector_name = (f"memory_{kind}_{scope['id']}" for kind in ("fts", "vec"))
        ddl = dict(
            conn.execute(
                "SELECT name, sql FROM sqlite_master WHERE name IN (?, ?)", (fts_name, vector_name)
            )
        )
        assert "USING fts5" in ddl[fts_name]
        assert "USING vec0" in ddl[vector_name]
        assert conn.execute(f"SELECT memory_id FROM {fts_name}").fetchall() == [("mem_082",)]

    embedded.clear()
    reopened = Store(path)
    ranker = reopened.memory_index.for_snapshot(*key, state, world, trace=trace)
    assert (
        retrieve_memories(world, state, "alice", "Vì sao Bella tránh mặt?", ranker=ranker)
        == expected
    )
    assert not embedded
    assert trace[-1]["path"] == "read"

    imported = reopened.import_session("golden", state, [])
    imported_ranker = reopened.memory_index.for_snapshot(
        imported["branch_id"], imported["version"], state, world, trace=trace
    )
    assert (
        retrieve_memories(world, state, "alice", "Vì sao Bella tránh mặt?", ranker=imported_ranker)
        == expected
    )
    assert trace[-1]["path"] == "sync"
    reopened.delete_session(session["id"])
    assert {row["branch_id"] for row in _index_scopes(path)} == {imported["branch_id"]}


def test_persistent_rag_rebuilds_vectors_for_model_and_dimension_changes(tmp_path, monkeypatch):
    path = tmp_path / "rag.sqlite3"
    store = Store(path)
    world, state = load_world("house"), initial_state()
    session = store.create_session("golden", state)
    trace = []
    ranker = store.memory_index.for_snapshot(
        session["branch_id"], session["version"], state, world, trace=trace
    )
    dims = 3

    def embed(text, *, is_query=False):
        return [1.0] * dims

    monkeypatch.setenv("RP_EMBEDDING_MODE", "onnx")
    monkeypatch.setattr(memory, "_onnx_embedding", embed)
    monkeypatch.setattr(memory_index, "_onnx_embedding", embed)
    for dims, model in (
        (3, "test-model-a"),
        (4, "test-model-a"),
        (4, "test-model-b"),
    ):
        monkeypatch.setenv("RP_ONNX_EMBEDDING_MODEL", model)
        candidates = retrieve_memories(world, state, "alice", "Bella", ranker=ranker)
        assert [row["id"] for row in candidates] == ["mem_082"]
        assert trace[-1]["path"] == "sync"
        scope = _index_scopes(path)[0]
        assert (scope["model"], scope["dimensions"]) == (model, dims)
        with sqlite3.connect(path) as conn:
            ddl = conn.execute(
                "SELECT sql FROM sqlite_master WHERE name = ?", (f"memory_vec_{scope['id']}",)
            ).fetchone()[0]
        assert f"float[{dims}]" in ddl


def test_turn_service_uses_pinned_rag_on_historical_retry(tmp_path, monkeypatch):
    class RecordingBackend(MockBackend):
        def __init__(self):
            self.contexts = []

        async def cognize(self, context):
            self.contexts.append(context)
            return await super().cognize(context)

    monkeypatch.setenv("RP_EMBEDDING_MODE", "local")
    path = tmp_path / "rag.sqlite3"
    backend = RecordingBackend()
    with TestClient(
        create_app(path, mode="mock", backend=backend), base_url="http://localhost"
    ) as client:
        session = (
            client.post("/api/v1/sessions", json={"scenario": "golden"}).raise_for_status().json()
        )
        session_url = f"/api/v1/sessions/{session['id']}"

        def submit(path, request, **body):
            nonlocal session
            generation = (
                client.post(
                    f"{session_url}/{path}",
                    json={
                        "branch_id": session["branch_id"],
                        "expected_state_version": session["version"],
                        "client_request_id": request,
                        **body,
                    },
                )
                .raise_for_status()
                .json()
            )
            generation_url = f"{session_url}/generations/{generation['id']}"
            client.get(f"{generation_url}/stream").raise_for_status()
            done = client.get(generation_url).raise_for_status().json()
            assert done["status"] == "committed"
            session = client.get(session_url).raise_for_status().json()
            return done

        def speech(text):
            return [{"kind": "say", "target": "alice", "text": text}]

        root = session["branch_id"]
        first = submit("turns", "one", segments=speech("Nhắc tôi chuyện sinh nhật Bella nhé."))
        submit("turns", "two", segments=speech("ALICE_LATER_MEMORY_CANARY chìa khóa."))
        third = submit("turns", "three", segments=speech("Chìa khóa ở đâu?"))
        assert "ALICE_LATER_MEMORY_CANARY" in json.dumps(backend.contexts[-1])
        assert third["metrics"]["memory_retrieval"][0]["path"] == "sync"

        retried = submit(f"generations/{first['id']}/retry", "fork", mode="full")
        assert retried["api_calls"] <= 2
        assert "ALICE_LATER_MEMORY_CANARY" not in json.dumps(backend.contexts[-1])
        assert session["branch_id"] != root

        submit("turns", "child", segments=speech("Chìa khóa ở đâu?"))
        assert "ALICE_LATER_MEMORY_CANARY" not in json.dumps(backend.contexts[-1])
        scopes = {(row["branch_id"], row["version"]) for row in _index_scopes(path)}
        assert (root, 0) in scopes
        assert (session["branch_id"], 1) in scopes
