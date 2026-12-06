"""Derived retrieval indexes in the same SQLite database as branch checkpoints."""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import struct
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from threading import Lock

from .memory import (
    _dense_embedding,
    _dense_vector_local,
    _embedding_mode,
    _embedding_model,
    _ephemeral_ranking,
    _fts_tokens,
    _google_embedding,
    _onnx_embedding,
    _snapshot_memories,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS memory_index_scopes (
    id INTEGER PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(id),
    actor_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    corpus_hash TEXT NOT NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    dimensions INTEGER NOT NULL CHECK (dimensions >= 0),
    UNIQUE (branch_id, actor_id)
);
CREATE TABLE IF NOT EXISTS memory_index_documents (
    id INTEGER PRIMARY KEY,
    scope_id INTEGER NOT NULL REFERENCES memory_index_scopes(id) ON DELETE CASCADE,
    memory_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    UNIQUE (scope_id, memory_id)
);
"""

# Each scope holds one authorized corpus. FTS5's BM25 statistics and vec0's KNN
# candidate selection therefore have no rows from actors or branches outside it.
_FTS_COLUMNS = """
    memory_id UNINDEXED,
    content,
    retrieval_questions,
    tokenize = 'unicode61 remove_diacritics 0'
"""
Ranking = tuple[dict[str, float], dict[str, float]]


@dataclass(frozen=True)
class _Document:
    memory_id: str
    content: str
    questions: str
    fingerprint: str


def _documents(memories: Iterable[dict]) -> dict[str, _Document]:
    docs = {}
    for memory in memories:
        content = memory["content"]
        questions = " | ".join(memory["retrieval_questions"])
        fingerprint = hashlib.sha256(
            json.dumps([content, questions], ensure_ascii=False).encode()
        ).hexdigest()
        docs[memory["id"]] = _Document(memory["id"], content, questions, fingerprint)
    return docs


def _corpus_hash(docs: dict[str, _Document]) -> str:
    return hashlib.sha256(
        json.dumps(sorted((key, doc.fingerprint) for key, doc in docs.items())).encode()
    ).hexdigest()


def _load_sqlite_vec(db: sqlite3.Connection) -> None:
    import sqlite_vec

    db.enable_load_extension(True)
    try:
        sqlite_vec.load(db)
    finally:
        db.enable_load_extension(False)


def _embedding_blob(vector, dimension):
    if (
        vector is None
        or len(vector) != dimension
        or not any(vector)
        or not all(math.isfinite(value) for value in vector)
    ):
        return None
    return struct.pack(f"<{dimension}f", *vector)


def _document_vector(provider: str, doc: _Document):
    text = f"{doc.content} | {doc.questions}" if doc.questions else doc.content
    if provider == "onnx":
        return _onnx_embedding(text, is_query=False)
    if provider == "google":
        return _google_embedding(text)
    return _dense_vector_local(text)


class MemoryIndex:
    def __init__(self, transaction: Callable):
        self._transaction = transaction
        self._lock = Lock()

    def for_snapshot(
        self,
        branch_id: str,
        version: int,
        state: dict,
        world: dict,
        *,
        trace: list[dict] | None = None,
    ):
        """Return a ranker bound to the immutable state of one branch checkpoint."""
        fingerprints = {}

        def rank(actor_id: str, eligible: list[dict], query: str) -> Ranking:
            docs = _documents(eligible)
            signature = _corpus_hash(docs)
            if actor_id not in fingerprints:
                base_docs = _documents(_snapshot_memories(world, state, actor_id))
                fingerprints[actor_id] = _corpus_hash(base_docs)
            if signature != fingerprints[actor_id]:
                # S2 can recall memories provisionally disclosed in the current
                # turn. Keep its ranking outside the persisted S0 index.
                if trace is not None:
                    trace.append({"path": "projected_memory"})
                return _ephemeral_ranking(eligible, query)
            try:
                return self._rank(branch_id, version, actor_id, docs, signature, query, trace)
            except (sqlite3.Error, ImportError, OSError):
                if trace is not None:
                    trace.append({"path": "sqlite_unavailable"})
                return _ephemeral_ranking(eligible, query)

        return rank

    @staticmethod
    def _find(db, branch_id, actor_id):
        return db.execute(
            "SELECT * FROM memory_index_scopes WHERE branch_id = ? AND actor_id = ?",
            (branch_id, actor_id),
        ).fetchone()

    @staticmethod
    def _existing_documents(db, scope_id):
        return {
            row["memory_id"]: row
            for row in db.execute(
                "SELECT * FROM memory_index_documents WHERE scope_id = ?", (scope_id,)
            )
        }

    @staticmethod
    def _profile(scope):
        return (scope["provider"], scope["model"], scope["dimensions"]) if scope else None

    @staticmethod
    def _search(db, scope_id, query, query_vector, count) -> Ranking:
        lexical, vector = {}, {}
        if tokens := _fts_tokens(query):
            fts = f"memory_fts_{scope_id}"
            fts_query = " OR ".join(f'"{token}"' for token in tokens)
            for mem_id, rank in db.execute(
                f"SELECT memory_id, bm25({fts}, 0.0, 1.0, 0.7) FROM {fts} WHERE {fts} MATCH ?",
                (fts_query,),
            ):
                lexical[mem_id] = abs(rank) / (1.0 + abs(rank))

        if query_vector and (blob := _embedding_blob(query_vector, len(query_vector))) is not None:
            vectors = f"memory_vec_{scope_id}"
            # Materialize vec0's KNN result before joining to the document IDs.
            rows = db.execute(
                f"""WITH ranked AS MATERIALIZED (
                       SELECT rowid, distance FROM {vectors}
                       WHERE embedding MATCH ? AND k = ? ORDER BY distance
                   )
                   SELECT docs.memory_id, ranked.distance FROM ranked
                   JOIN memory_index_documents docs ON docs.id = ranked.rowid
                   WHERE docs.scope_id = ?""",
                (blob, count, scope_id),
            )
            for mem_id, distance in rows:
                if (
                    distance is not None
                    and math.isfinite(distance)
                    and (sim := 1.0 - distance) > 0.05
                ):
                    vector[mem_id] = sim
        return lexical, vector

    def _rank(self, branch_id, version, actor_id, docs, signature, query, trace):
        vector, provider = (
            _dense_embedding(query.strip(), is_query=True) if query.strip() else ([], "local")
        )
        profile = provider, _embedding_model(provider), len(vector)
        path = "read"
        with self._lock:
            with self._transaction() as db:
                scope = self._find(db, branch_id, actor_id)
                previous = self._profile(scope)
                if (
                    previous == profile
                    and scope["corpus_hash"] == signature
                    and scope["version"] == version
                ):
                    if profile[2]:
                        _load_sqlite_vec(db)
                    result = self._search(db, scope["id"], query, vector, len(docs))
                else:
                    result = None
                    existing = self._existing_documents(db, scope["id"]) if scope else {}
            if result is None:
                path = "sync"
                rebuild_vector = previous != profile
                updates = {
                    mem_id: doc
                    for mem_id, doc in docs.items()
                    if mem_id not in existing or existing[mem_id]["fingerprint"] != doc.fingerprint
                }
                embed_docs = docs if rebuild_vector else updates
                blobs = (
                    {
                        mem_id: _embedding_blob(_document_vector(provider, doc), profile[2])
                        for mem_id, doc in embed_docs.items()
                    }
                    if profile[2]
                    else {}
                )
                if provider != "local" and any(blob is None for blob in blobs.values()):
                    # A partial provider outage must not leave a warm index with
                    # missing vectors or mix differently trained vector spaces.
                    vector = _dense_vector_local(query.strip())
                    provider = "local"
                    profile = provider, _embedding_model(provider), len(vector)
                    rebuild_vector = previous != profile
                    embed_docs = docs if rebuild_vector else updates
                    blobs = {
                        mem_id: _embedding_blob(_document_vector(provider, doc), profile[2])
                        for mem_id, doc in embed_docs.items()
                    }
                with self._transaction(write=True) as db:
                    if self._find(db, branch_id, actor_id) != scope:
                        raise sqlite3.OperationalError(
                            "Memory index changed during synchronization."
                        )
                    if (previous and previous[2]) or profile[2]:
                        _load_sqlite_vec(db)
                    self._sync(
                        db,
                        branch_id,
                        version,
                        actor_id,
                        signature,
                        profile,
                        scope,
                        existing,
                        updates,
                        docs,
                        blobs,
                    )
                    scope = self._find(db, branch_id, actor_id)
                    result = self._search(db, scope["id"], query, vector, len(docs))
        if trace is not None:
            trace.append(
                {
                    "path": path,
                    "provider": profile[0],
                    "model": profile[1],
                    "dimensions": profile[2],
                    "requested_provider": _embedding_mode(),
                }
            )
        return result

    @staticmethod
    def _sync(
        db, branch_id, version, actor_id, signature, profile, scope, existing, updates, docs, blobs
    ):
        provider, model, dimension = profile
        if scope is None:
            scope_id = db.execute(
                """INSERT INTO memory_index_scopes
                   (branch_id, actor_id, version, corpus_hash, provider, model, dimensions)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (branch_id, actor_id, version, signature, provider, model, dimension),
            ).lastrowid
            db.execute(f"CREATE VIRTUAL TABLE memory_fts_{scope_id} USING fts5({_FTS_COLUMNS})")
        else:
            scope_id = scope["id"]
            db.execute(
                """UPDATE memory_index_scopes SET
                   version = ?, corpus_hash = ?, provider = ?, model = ?, dimensions = ? WHERE id = ?""",
                (version, signature, provider, model, dimension, scope_id),
            )
        fts, vec = f"memory_fts_{scope_id}", f"memory_vec_{scope_id}"
        rebuild_vector = MemoryIndex._profile(scope) != profile
        if rebuild_vector:
            if scope and scope["dimensions"]:
                db.execute(f"DROP TABLE {vec}")
            if dimension:
                db.execute(
                    f"CREATE VIRTUAL TABLE {vec} USING vec0(embedding float[{dimension}] distance_metric=cosine)"
                )
        for mem_id in (set(existing) - docs.keys()) | (existing.keys() & updates.keys()):
            row_id = existing[mem_id]["id"]
            db.execute(f"DELETE FROM {fts} WHERE rowid = ?", (row_id,))
            if dimension and not rebuild_vector:
                db.execute(f"DELETE FROM {vec} WHERE rowid = ?", (row_id,))
            db.execute("DELETE FROM memory_index_documents WHERE id = ?", (row_id,))
        row_ids = {key: row["id"] for key, row in existing.items() if key in docs}
        for mem_id, doc in updates.items():
            row_id = db.execute(
                "INSERT INTO memory_index_documents (scope_id, memory_id, fingerprint) VALUES (?, ?, ?)",
                (scope_id, mem_id, doc.fingerprint),
            ).lastrowid
            db.execute(
                f"INSERT INTO {fts} (rowid, memory_id, content, retrieval_questions) VALUES (?, ?, ?, ?)",
                (row_id, mem_id, doc.content, doc.questions),
            )
            row_ids[mem_id] = row_id
        if dimension:
            db.executemany(
                f"INSERT INTO {vec} (rowid, embedding) VALUES (?, ?)",
                [(row_ids[mid], blob) for mid, blob in blobs.items() if blob is not None],
            )


def drop_branch_indexes(db: sqlite3.Connection, session_id: str) -> None:
    scopes = db.execute(
        """SELECT m.id, m.dimensions FROM memory_index_scopes m
           JOIN branches b ON b.id = m.branch_id WHERE b.session_id = ?""",
        (session_id,),
    ).fetchall()
    if any(scope["dimensions"] for scope in scopes):
        _load_sqlite_vec(db)
    for scope_id, dimension in scopes:
        db.execute(f"DROP TABLE memory_fts_{scope_id}")
        if dimension:
            db.execute(f"DROP TABLE memory_vec_{scope_id}")
        db.execute("DELETE FROM memory_index_scopes WHERE id = ?", (scope_id,))
