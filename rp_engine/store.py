"""SQLite checkpoints, branch heads, and session persistence for the turn engine.

A generation pins an immutable S0 snapshot at claim time. S2 and progress are
written independently, so model calls never hold a transaction open and a
failed attempt can still be retried. Only finish publishes a new snapshot.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable, Iterator
from contextlib import closing, contextmanager
from os import PathLike, fspath
from threading import Lock
from uuid import uuid4

from .lifecycle import SemanticEvent
from .memory_index import SCHEMA as MEMORY_INDEX_SCHEMA
from .memory_index import MemoryIndex, drop_branch_indexes

_SCHEMA = """
CREATE TABLE IF NOT EXISTS model_selection (
    singleton INTEGER PRIMARY KEY CHECK (singleton = 1),
    cognition_model TEXT NOT NULL,
    expression_model TEXT NOT NULL,
    decision_model TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    scenario TEXT NOT NULL,
    active_branch_id TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    FOREIGN KEY (id, active_branch_id) REFERENCES branches(session_id, id)
        DEFERRABLE INITIALLY DEFERRED
);
CREATE TABLE IF NOT EXISTS branches (
    id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    label TEXT NOT NULL,
    version INTEGER NOT NULL,
    parent_branch_id TEXT,
    parent_version INTEGER,
    UNIQUE (session_id, id),
    FOREIGN KEY (session_id, parent_branch_id) REFERENCES branches(session_id, id),
    FOREIGN KEY (parent_branch_id, parent_version) REFERENCES snapshots(branch_id, version)
);
CREATE TABLE IF NOT EXISTS snapshots (
    branch_id TEXT NOT NULL REFERENCES branches(id),
    version INTEGER NOT NULL,
    state TEXT NOT NULL,
    messages TEXT NOT NULL,
    PRIMARY KEY (branch_id, version)
);
CREATE TABLE IF NOT EXISTS generations (
    sequence INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    request_id TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    expected_branch_id TEXT NOT NULL,
    expected_version INTEGER NOT NULL,
    base_branch_id TEXT NOT NULL,
    base_version INTEGER NOT NULL,
    result_branch_id TEXT,
    result_version INTEGER,
    retry_of TEXT REFERENCES generations(id),
    retry_mode TEXT NOT NULL DEFAULT 'expression',
    status TEXT NOT NULL CHECK (status IN ('running', 'committed', 'failed')),
    stage TEXT NOT NULL CHECK (stage IN (
        'queued', 'cognition', 'decision', 'expression', 'validation', 'committed', 'failed'
    )),
    api_calls INTEGER NOT NULL DEFAULT 0 CHECK (api_calls >= 0),
    error TEXT,
    plan TEXT,
    cognition_checkpoint TEXT,
    input_segments TEXT,
    metrics TEXT NOT NULL DEFAULT '{}',
    UNIQUE (session_id, request_id),
    FOREIGN KEY (session_id, expected_branch_id) REFERENCES branches(session_id, id),
    FOREIGN KEY (session_id, base_branch_id) REFERENCES branches(session_id, id),
    FOREIGN KEY (session_id, result_branch_id) REFERENCES branches(session_id, id),
    FOREIGN KEY (expected_branch_id, expected_version) REFERENCES snapshots(branch_id, version),
    FOREIGN KEY (base_branch_id, base_version) REFERENCES snapshots(branch_id, version),
    FOREIGN KEY (result_branch_id, result_version) REFERENCES snapshots(branch_id, version)
);
CREATE UNIQUE INDEX IF NOT EXISTS one_running_generation_per_session
    ON generations(session_id) WHERE status = 'running';
CREATE INDEX IF NOT EXISTS terminal_generation_by_branch
    ON generations(session_id, COALESCE(result_branch_id, expected_branch_id), sequence DESC)
    WHERE status IN ('committed', 'failed');
CREATE TABLE IF NOT EXISTS acc_branch_states (
    branch_id TEXT PRIMARY KEY REFERENCES branches(id),
    session_id TEXT NOT NULL REFERENCES sessions(id),
    profile_version INTEGER NOT NULL DEFAULT 1,
    cognition_hash TEXT NOT NULL DEFAULT '',
    runtime_state TEXT NOT NULL DEFAULT '{}'
);
CREATE TABLE IF NOT EXISTS events (
    sequence INTEGER PRIMARY KEY,
    id TEXT NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions(id),
    branch_id TEXT NOT NULL REFERENCES branches(id),
    turn INTEGER NOT NULL,
    world_clock INTEGER NOT NULL,
    actor_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    location TEXT NOT NULL DEFAULT '',
    payload TEXT NOT NULL,
    witnesses TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_branch_turn ON events(session_id, branch_id, turn);
"""

_PROGRESS_STAGES = {"queued", "cognition", "decision", "expression", "validation"}


class StoreError(Exception):
    """An expected conflict or missing resource, safe to report to a client."""

    def __init__(self, code: str, status_code: int, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.status_code = status_code


def _json(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, path: str | PathLike[str]) -> None:
        self._path = fspath(path)
        # A private in-memory SQLite database lasts only as long as its connection.
        self._memory_lock = Lock()
        self._memory = self._open() if self._path == ":memory:" else None
        self.memory_index = MemoryIndex(self._transaction)
        with self._connection() as db:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.executescript("BEGIN IMMEDIATE;\n" + _SCHEMA + MEMORY_INDEX_SCHEMA + "COMMIT;")
            cols = {row["name"] for row in db.execute("PRAGMA table_info(generations)").fetchall()}
            sess_cols = {
                row["name"] for row in db.execute("PRAGMA table_info(sessions)").fetchall()
            }
            with db:
                db.execute("BEGIN IMMEDIATE")
                if "input_segments" not in cols:
                    db.execute("ALTER TABLE generations ADD COLUMN input_segments TEXT")
                if "cognition_checkpoint" not in cols:
                    db.execute("ALTER TABLE generations ADD COLUMN cognition_checkpoint TEXT")
                if "retry_mode" not in cols:
                    db.execute(
                        "ALTER TABLE generations ADD COLUMN retry_mode TEXT NOT NULL DEFAULT 'expression'"
                    )
                if "title" not in sess_cols:
                    db.execute("ALTER TABLE sessions ADD COLUMN title TEXT NOT NULL DEFAULT ''")
                model_cols = {row["name"] for row in db.execute("PRAGMA table_info(model_selection)")}
                if "decision_model" not in model_cols:
                    db.execute("ALTER TABLE model_selection ADD COLUMN decision_model TEXT")

    def _open(self) -> sqlite3.Connection:
        db = sqlite3.connect(
            self._path, isolation_level=None, check_same_thread=self._path != ":memory:"
        )
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        return db

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        if self._memory is not None:
            with self._memory_lock:
                yield self._memory
        else:
            with closing(self._open()) as db:
                yield db

    @contextmanager
    def _transaction(self, *, write: bool = False) -> Iterator[sqlite3.Connection]:
        with self._connection() as db, db:
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db

    def model_selection(self) -> tuple[str, str, str | None] | None:
        with self._transaction() as db:
            row = db.execute(
                "SELECT cognition_model, expression_model, decision_model "
                "FROM model_selection WHERE singleton = 1"
            ).fetchone()
        return tuple(row) if row is not None else None

    def set_model_selection(
        self, cognition_model: str, expression_model: str, decision_model: str | None = None
    ) -> None:
        with self._transaction(write=True) as db:
            db.execute(
                """INSERT INTO model_selection(singleton, cognition_model, expression_model, decision_model)
                   VALUES (1, ?, ?, ?) ON CONFLICT(singleton) DO UPDATE SET
                   cognition_model = excluded.cognition_model,
                   expression_model = excluded.expression_model,
                   decision_model = COALESCE(excluded.decision_model, model_selection.decision_model)""",
                (cognition_model, expression_model, decision_model),
            )

    @staticmethod
    def _head(db: sqlite3.Connection, session_id: str) -> sqlite3.Row:
        row = db.execute(
            """SELECT s.scenario, s.active_branch_id, COALESCE(s.title, '') AS title, b.version
               FROM sessions s JOIN branches b ON b.id = s.active_branch_id
               WHERE s.id = ?""",
            (session_id,),
        ).fetchone()
        if row is None:
            raise StoreError("session_not_found", 404, "Session not found.")
        return row

    @staticmethod
    def _check_head(head: sqlite3.Row, branch_id: str, version: int) -> None:
        if (head["active_branch_id"], head["version"]) != (branch_id, version):
            raise StoreError("stale_version", 409, "The active branch or version changed.")

    @staticmethod
    def _active(db: sqlite3.Connection, session_id: str) -> sqlite3.Row | None:
        return db.execute(
            "SELECT * FROM generations WHERE session_id = ? AND status = 'running'",
            (session_id,),
        ).fetchone()

    def _require_idle(self, db: sqlite3.Connection, session_id: str) -> None:
        if self._active(db, session_id) is not None:
            raise StoreError("generation_in_progress", 409, "A generation is already running.")

    @staticmethod
    def _attempt(db: sqlite3.Connection, session_id: str, generation_id: str) -> sqlite3.Row:
        row = db.execute(
            "SELECT * FROM generations WHERE session_id = ? AND id = ?",
            (session_id, generation_id),
        ).fetchone()
        if row is None:
            # Distinguish an absent session without exposing another session's attempts.
            Store._head(db, session_id)
            raise StoreError("generation_not_found", 404, "Generation not found.")
        return row

    @staticmethod
    def _require_running(attempt: sqlite3.Row) -> None:
        if attempt["status"] != "running":
            raise StoreError("generation_not_running", 409, "The generation is no longer running.")

    @staticmethod
    def _generation_view(attempt: sqlite3.Row) -> dict:
        result = {
            key: attempt[key]
            for key in (
                "id",
                "session_id",
                "base_branch_id",
                "base_version",
                "expected_branch_id",
                "expected_version",
                "status",
                "stage",
                "api_calls",
                "error",
                "retry_of",
                "retry_mode",
            )
        }
        result["branch_id"] = attempt["result_branch_id"] or attempt["expected_branch_id"]
        result["committed_version"] = attempt["result_version"]
        result["plan"] = json.loads(attempt["plan"]) if attempt["plan"] is not None else None
        result["input_segments"] = (
            json.loads(attempt["input_segments"]) if attempt["input_segments"] is not None else None
        )
        result["metrics"] = json.loads(attempt["metrics"])
        return result

    @staticmethod
    def _snapshot(db: sqlite3.Connection, branch_id: str, version: int) -> sqlite3.Row:
        row = db.execute(
            "SELECT state, messages FROM snapshots WHERE branch_id = ? AND version = ?",
            (branch_id, version),
        ).fetchone()
        if row is None:
            raise RuntimeError("Missing referenced snapshot.")
        return row

    @staticmethod
    def _branch_history(
        db: sqlite3.Connection, session_id: str, branch_id: str, max_version: int
    ) -> list[dict]:
        segments = []
        seen = set()
        cur_branch: str | None = branch_id
        max_ver = max_version
        while cur_branch and cur_branch not in seen:
            seen.add(cur_branch)
            row = db.execute(
                "SELECT parent_branch_id, parent_version FROM branches WHERE session_id = ? AND id = ?",
                (session_id, cur_branch),
            ).fetchone()
            if row is None:
                break
            parent_ver = row["parent_version"] or 0
            gens = db.execute(
                """SELECT id, result_version, result_branch_id, status, api_calls, retry_of, plan, input_segments
                   FROM generations
                   WHERE session_id = ? AND status = 'committed'
                     AND result_branch_id = ? AND result_version > ? AND result_version <= ?
                   ORDER BY result_version ASC""",
                (session_id, cur_branch, parent_ver, max_ver),
            ).fetchall()
            segments.append(list(gens))
            cur_branch = row["parent_branch_id"]
            max_ver = parent_ver
        history = []
        for group in reversed(segments):
            for gen in group:
                history.append(
                    {
                        "id": gen["id"],
                        "version": gen["result_version"],
                        "branch_id": gen["result_branch_id"],
                        "status": gen["status"],
                        "api_calls": gen["api_calls"],
                        "retry_of": gen["retry_of"],
                        "plan": json.loads(gen["plan"]) if gen["plan"] is not None else None,
                        "can_full_retry": gen["input_segments"] is not None,
                    }
                )
        return history

    def _session_view(self, db: sqlite3.Connection, session_id: str) -> dict:
        head = self._head(db, session_id)
        branch_id, version = head["active_branch_id"], head["version"]
        snapshot = self._snapshot(db, branch_id, version)
        active = self._active(db, session_id)
        last = db.execute(
            """SELECT * FROM generations
               WHERE session_id = ? AND status IN ('committed', 'failed')
                 AND COALESCE(result_branch_id, expected_branch_id) = ?
               ORDER BY sequence DESC LIMIT 1""",
            (session_id, branch_id),
        ).fetchone()
        branches = db.execute(
            """SELECT id, label, version, parent_branch_id, parent_version
               FROM branches WHERE session_id = ? ORDER BY rowid""",
            (session_id,),
        )
        return {
            "id": session_id,
            "scenario": head["scenario"],
            "title": head["title"],
            "branch_id": branch_id,
            "version": version,
            "state": json.loads(snapshot["state"]),
            "messages": json.loads(snapshot["messages"]),
            "branches": [dict(branch) for branch in branches],
            "active_generation": self._generation_view(active) if active is not None else None,
            "last_generation": self._generation_view(last) if last is not None else None,
            "turn_history": self._branch_history(db, session_id, branch_id, version),
        }

    def create_session(
        self, scenario: str, state: dict, messages: list[dict] | None = None
    ) -> dict:
        session_id, branch_id = uuid4().hex, uuid4().hex
        state_json = _json(state)
        messages_json = _json(messages if messages is not None else [])
        with self._transaction(write=True) as db:
            db.execute(
                "INSERT INTO sessions (id, scenario, active_branch_id, title) VALUES (?, ?, ?, '')",
                (session_id, scenario, branch_id),
            )
            db.execute(
                "INSERT INTO branches (id, session_id, label, version) VALUES (?, ?, 'Main', 0)",
                (branch_id, session_id),
            )
            db.execute(
                "INSERT INTO snapshots VALUES (?, 0, ?, ?)",
                (branch_id, state_json, messages_json),
            )
            acc_cfg = state.get("acc") or {}
            db.execute(
                "INSERT INTO acc_branch_states VALUES (?, ?, ?, ?, ?)",
                (
                    branch_id,
                    session_id,
                    int(acc_cfg.get("profile_version", 1)),
                    "",
                    _json(state.get("acc_runtime") or {}),
                ),
            )
            return self._session_view(db, session_id)

    def list_sessions(self) -> list[dict]:
        with self._transaction() as db:
            rows = db.execute(
                """SELECT s.id, s.scenario, COALESCE(s.title, '') AS title, s.active_branch_id, b.version, snap.state,
                          (SELECT COUNT(*) FROM branches b2 WHERE b2.session_id = s.id) AS branch_count
                   FROM sessions s
                   JOIN branches b ON b.id = s.active_branch_id
                   JOIN snapshots snap ON snap.branch_id = s.active_branch_id AND snap.version = b.version
                   ORDER BY s.rowid DESC"""
            ).fetchall()
            items = []
            for row in rows:
                state = json.loads(row["state"])
                seconds = int(state.get("clock_seconds", 0)) % 86400
                items.append(
                    {
                        "id": row["id"],
                        "scenario": row["scenario"],
                        "title": row["title"],
                        "world_id": state.get("world_id", "house"),
                        "branch_id": row["active_branch_id"],
                        "version": row["version"],
                        "branch_count": row["branch_count"],
                        "clock": f"{seconds // 3600:02}:{seconds % 3600 // 60:02}:{seconds % 60:02}",
                    }
                )
            return items

    def delete_session(self, session_id: str) -> None:
        with self._transaction(write=True) as db:
            self._head(db, session_id)
            self._require_idle(db, session_id)
            db.execute("PRAGMA defer_foreign_keys = ON")
            drop_branch_indexes(db, session_id)
            db.execute("DELETE FROM events WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM acc_branch_states WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM generations WHERE session_id = ?", (session_id,))
            db.execute(
                "DELETE FROM snapshots WHERE branch_id IN (SELECT id FROM branches WHERE session_id = ?)",
                (session_id,),
            )
            db.execute("DELETE FROM branches WHERE session_id = ?", (session_id,))
            db.execute("DELETE FROM sessions WHERE id = ?", (session_id,))

    def export_session(self, session_id: str) -> dict:
        with self._transaction() as db:
            view = self._session_view(db, session_id)
            return {
                "format": "rp-engine-export-v0.3",
                "scenario": view["scenario"],
                "world_id": view["state"].get("world_id", "house"),
                "state": view["state"],
                "messages": view["messages"],
            }

    def import_session(self, scenario: str, state: dict, messages: list[dict]) -> dict:
        return self.create_session(scenario, state, messages)

    def session(self, session_id: str) -> dict:
        with self._transaction() as db:
            return self._session_view(db, session_id)

    def snapshot_state(self, session_id: str, branch_id: str, version: int) -> dict:
        with self._transaction() as db:
            self._head(db, session_id)
            row = db.execute(
                """SELECT s.state FROM snapshots s
                   JOIN branches b ON b.id = s.branch_id
                   WHERE b.session_id = ? AND s.branch_id = ? AND s.version = ?""",
                (session_id, branch_id, version),
            ).fetchone()
            if row is None:
                raise StoreError("stale_version", 409, "The active branch or version changed.")
            return json.loads(row["state"])

    def inspector(self, session_id: str) -> dict:
        with self._transaction() as db:
            view = self._session_view(db, session_id)
            return {
                "branch_id": view["branch_id"],
                "version": view["version"],
                "state": view["state"],
                "last_generation": view["last_generation"],
            }

    def generation(self, session_id: str, generation_id: str) -> dict:
        with self._transaction() as db:
            return self._generation_view(self._attempt(db, session_id, generation_id))

    def claim(
        self,
        session_id: str,
        request_id: str,
        branch_id: str,
        version: int,
        fingerprint: str,
        retry_of: str | None = None,
        *,
        input_segments: list[dict] | None = None,
        retry_mode: str = "expression",
    ) -> tuple[dict, bool]:
        with self._transaction(write=True) as db:
            existing = db.execute(
                "SELECT * FROM generations WHERE session_id = ? AND request_id = ?",
                (session_id, request_id),
            ).fetchone()
            if existing is not None:
                if existing["fingerprint"] != fingerprint:
                    raise StoreError("idempotency_conflict", 409, "Request ID already used.")
                return self._generation_view(existing), False

            self._check_head(self._head(db, session_id), branch_id, version)
            self._require_idle(db, session_id)
            base_branch_id, base_version, plan = branch_id, version, None
            cognition_checkpoint = None
            segments_json = _json(input_segments) if input_segments is not None else None
            if retry_of is not None:
                source = self._attempt(db, session_id, retry_of)
                if source["status"] not in {"failed", "committed"}:
                    raise StoreError(
                        "retry_unavailable", 409, "No saved state available for retry."
                    )
                base_branch_id, base_version = source["base_branch_id"], source["base_version"]
                if input_segments is None:
                    segments_json = source["input_segments"]
                if retry_mode == "expression":
                    if source["plan"] is None:
                        raise StoreError(
                            "retry_unavailable", 409, "No saved plan available for retry."
                        )
                    plan = source["plan"]
                    cognition_checkpoint = source["cognition_checkpoint"]
                elif retry_mode == "decision":
                    cognition_checkpoint = source["cognition_checkpoint"]
                    if cognition_checkpoint is None and (
                        source["plan"] is None or segments_json is None
                    ):
                        raise StoreError(
                            "retry_unavailable",
                            409,
                            "No saved proposal or input segments for decision retry.",
                        )
                elif retry_mode == "full":
                    if segments_json is None:
                        raise StoreError(
                            "retry_unavailable",
                            409,
                            "No saved input segments available for full retry.",
                        )
                    plan = None
                else:
                    raise StoreError("retry_unavailable", 409, "Unsupported retry mode.")

            generation_id = uuid4().hex
            db.execute(
                """INSERT INTO generations (
                       id, session_id, request_id, fingerprint, expected_branch_id,
                       expected_version, base_branch_id, base_version, retry_of, retry_mode,
                       status, stage, plan, input_segments, cognition_checkpoint
                   ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'running', 'queued', ?, ?, ?)""",
                (
                    generation_id,
                    session_id,
                    request_id,
                    fingerprint,
                    branch_id,
                    version,
                    base_branch_id,
                    base_version,
                    retry_of,
                    retry_mode,
                    plan,
                    segments_json,
                    cognition_checkpoint,
                ),
            )
            return self._generation_view(self._attempt(db, session_id, generation_id)), True

    def base_state(self, session_id: str, generation_id: str) -> dict:
        snapshot = self.base_checkpoint(session_id, generation_id)
        return {"state": snapshot["state"], "messages": snapshot["messages"]}

    def base_checkpoint(self, session_id: str, generation_id: str) -> dict:
        with self._transaction() as db:
            attempt = self._attempt(db, session_id, generation_id)
            base = self._snapshot(db, attempt["base_branch_id"], attempt["base_version"])
            return {
                "state": json.loads(base["state"]),
                "messages": json.loads(base["messages"]),
                "branch_id": attempt["base_branch_id"],
                "version": attempt["base_version"],
            }

    def progress(
        self,
        session_id: str,
        generation_id: str,
        *,
        stage: str,
        api_calls: int,
        metrics: dict | None = None,
    ) -> None:
        if stage not in _PROGRESS_STAGES:
            raise ValueError("Invalid running generation stage.")
        metrics_json = _json(metrics) if metrics is not None else None
        with self._transaction(write=True) as db:
            self._require_running(self._attempt(db, session_id, generation_id))
            db.execute(
                """UPDATE generations SET stage = ?, api_calls = ?, metrics = COALESCE(?, metrics)
                   WHERE id = ?""",
                (stage, api_calls, metrics_json, generation_id),
            )

    def save_plan(self, session_id: str, generation_id: str, plan: dict) -> None:
        # Canonicalize keys so two serializations of the same plan compare equally.
        plan_json = json.dumps(
            plan, ensure_ascii=False, allow_nan=False, separators=(",", ":"), sort_keys=True
        )
        with self._transaction(write=True) as db:
            attempt = self._attempt(db, session_id, generation_id)
            self._require_running(attempt)
            saved = attempt["plan"]
            if saved is None:
                db.execute(
                    "UPDATE generations SET plan = ? WHERE id = ?", (plan_json, generation_id)
                )
            elif saved != plan_json:
                raise StoreError("plan_conflict", 409, "The generation already has a saved plan.")

    def cognition_checkpoint(self, session_id: str, generation_id: str) -> dict | None:
        with self._transaction() as db:
            saved = self._attempt(db, session_id, generation_id)["cognition_checkpoint"]
            return json.loads(saved) if saved is not None else None

    def save_cognition_checkpoint(
        self, session_id: str, generation_id: str, checkpoint: dict
    ) -> None:
        with self._transaction(write=True) as db:
            attempt = self._attempt(db, session_id, generation_id)
            self._require_running(attempt)
            checkpoint_json = _json(checkpoint)
            saved = attempt["cognition_checkpoint"]
            if saved is not None:
                if saved != checkpoint_json:
                    raise StoreError("checkpoint_conflict", 409, "S1 is already pinned.")
                return
            db.execute(
                "UPDATE generations SET cognition_checkpoint = ? WHERE id = ?",
                (checkpoint_json, generation_id),
            )

    def finish(
        self,
        session_id: str,
        generation_id: str,
        state: dict,
        messages: list[dict],
        *,
        events: tuple[SemanticEvent, ...] = (),
        base_version: int | None = None,
    ) -> dict:
        state_json = _json(state)
        with self._transaction(write=True) as db:
            attempt = self._attempt(db, session_id, generation_id)
            self._require_running(attempt)
            expected_branch, expected_version = (
                attempt["expected_branch_id"],
                attempt["expected_version"],
            )
            self._check_head(self._head(db, session_id), expected_branch, expected_version)

            base_branch = attempt["base_branch_id"]
            if base_version is not None and base_version != attempt["base_version"]:
                raise StoreError("stale_state", 409, "The state delta uses a stale checkpoint.")
            base_version = attempt["base_version"]
            base = self._snapshot(db, base_branch, base_version)
            messages_json = _json(json.loads(base["messages"]) + messages)
            new_version = base_version + 1
            branch_id = expected_branch
            if attempt["retry_of"] is not None:
                branch_id = uuid4().hex
                count = db.execute(
                    "SELECT COUNT(*) FROM branches WHERE session_id = ?", (session_id,)
                ).fetchone()[0]
                db.execute(
                    """INSERT INTO branches (id, session_id, label, version, parent_branch_id, parent_version)
                       VALUES (?, ?, ?, ?, ?, ?)""",
                    (
                        branch_id,
                        session_id,
                        f"Retry {count}",
                        new_version,
                        base_branch,
                        base_version,
                    ),
                )
                db.execute(
                    "INSERT INTO snapshots VALUES (?, ?, ?, ?)",
                    (branch_id, base_version, base["state"], base["messages"]),
                )
            else:
                db.execute("UPDATE branches SET version = ? WHERE id = ?", (new_version, branch_id))

            db.execute(
                "INSERT INTO snapshots VALUES (?, ?, ?, ?)",
                (branch_id, new_version, state_json, messages_json),
            )
            if attempt["retry_of"] is not None:
                db.execute(
                    "UPDATE sessions SET active_branch_id = ? WHERE id = ?", (branch_id, session_id)
                )
            acc_cfg = state.get("acc") or {}
            cog_hash = ""
            if attempt["plan"]:
                try:
                    cog_hash = str(json.loads(attempt["plan"]).get("acc_cognition_hash") or "")
                except Exception:  # noqa: BLE001
                    cog_hash = ""
            db.execute(
                """INSERT INTO acc_branch_states (branch_id, session_id, profile_version, cognition_hash, runtime_state)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(branch_id) DO UPDATE SET
                     profile_version = excluded.profile_version,
                     cognition_hash = excluded.cognition_hash,
                     runtime_state = excluded.runtime_state""",
                (
                    branch_id,
                    session_id,
                    int(acc_cfg.get("profile_version", 1)),
                    cog_hash,
                    _json(state.get("acc_runtime") or {}),
                ),
            )
            db.execute(
                """UPDATE generations SET status = 'committed', stage = 'committed',
                       result_branch_id = ?, result_version = ? WHERE id = ?""",
                (branch_id, new_version, generation_id),
            )
            for ev in events:
                db.execute(
                    """INSERT INTO events (
                           id, session_id, branch_id, turn, world_clock,
                           actor_id, kind, location, payload, witnesses
                       ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        ev.id,
                        session_id,
                        branch_id,
                        ev.turn,
                        ev.world_clock,
                        ev.actor_id,
                        ev.kind,
                        ev.location,
                        _json(ev.payload),
                        _json(ev.witnesses),
                    ),
                )
            return self._generation_view(self._attempt(db, session_id, generation_id))

    def complete_lifecycle(self, session_id: str, generation_id: str, metrics: dict) -> None:
        with self._transaction(write=True) as db:
            self._attempt(db, session_id, generation_id)
            db.execute(
                "UPDATE generations SET metrics = ? WHERE id = ? AND status = 'committed'",
                (_json(metrics), generation_id),
            )

    def list_events(
        self, session_id: str, branch_id: str | None = None, *, limit: int = 50
    ) -> list[dict]:
        with self._transaction() as db:
            head = self._head(db, session_id)
            target_branch = branch_id or head["active_branch_id"]
            exists = db.execute(
                "SELECT 1 FROM branches WHERE session_id = ? AND id = ?",
                (session_id, target_branch),
            ).fetchone()
            if exists is None:
                raise StoreError("branch_not_found", 404, "Branch not found.")

            segments: list[list[sqlite3.Row]] = []
            seen: set[str] = set()
            cur_branch: str | None = target_branch
            max_turn: int | None = None
            while cur_branch and cur_branch not in seen:
                seen.add(cur_branch)
                row = db.execute(
                    "SELECT parent_branch_id, parent_version FROM branches WHERE session_id = ? AND id = ?",
                    (session_id, cur_branch),
                ).fetchone()
                if row is None:
                    break
                parent_ver = int(row["parent_version"] or 0)
                min_turn = 0
                if row["parent_branch_id"] is not None:
                    fork_snap = self._snapshot(db, row["parent_branch_id"], parent_ver)
                    min_turn = int(json.loads(fork_snap["state"]).get("turn", 0))
                if max_turn is None:
                    ev_rows = db.execute(
                        """SELECT * FROM events
                           WHERE session_id = ? AND branch_id = ? AND turn > ?
                           ORDER BY turn ASC, sequence ASC""",
                        (session_id, cur_branch, min_turn),
                    ).fetchall()
                else:
                    ev_rows = db.execute(
                        """SELECT * FROM events
                           WHERE session_id = ? AND branch_id = ? AND turn > ? AND turn <= ?
                           ORDER BY turn ASC, sequence ASC""",
                        (session_id, cur_branch, min_turn, max_turn),
                    ).fetchall()
                segments.append(list(ev_rows))
                cur_branch = row["parent_branch_id"]
                max_turn = min_turn if cur_branch else None

            ordered: list[dict] = []
            for group in reversed(segments):
                for r in group:
                    ordered.append(
                        {
                            "sequence": r["sequence"],
                            "id": r["id"],
                            "session_id": r["session_id"],
                            "branch_id": r["branch_id"],
                            "turn": r["turn"],
                            "world_clock": r["world_clock"],
                            "actor_id": r["actor_id"],
                            "kind": r["kind"],
                            "location": r["location"],
                            "payload": json.loads(r["payload"]),
                            "witnesses": json.loads(r["witnesses"]),
                        }
                    )
            return ordered[-max(1, limit) :]

    def fail(self, session_id: str, generation_id: str, error: str) -> dict:
        with self._transaction(write=True) as db:
            attempt = self._attempt(db, session_id, generation_id)
            if attempt["status"] == "failed":
                return self._generation_view(attempt)
            self._require_running(attempt)
            db.execute(
                "UPDATE generations SET status = 'failed', stage = 'failed', error = ? WHERE id = ?",
                (error, generation_id),
            )
            return self._generation_view(self._attempt(db, session_id, generation_id))

    def rename_session(self, session_id: str, title: str) -> dict:
        with self._transaction(write=True) as db:
            self._head(db, session_id)
            self._require_idle(db, session_id)
            db.execute("UPDATE sessions SET title = ? WHERE id = ?", (title.strip(), session_id))
            return self._session_view(db, session_id)

    def switch(
        self, session_id: str, target_branch_id: str, expected_branch_id: str, expected_version: int
    ) -> dict:
        with self._transaction(write=True) as db:
            self._check_head(self._head(db, session_id), expected_branch_id, expected_version)
            self._require_idle(db, session_id)
            target = db.execute(
                "SELECT 1 FROM branches WHERE id = ? AND session_id = ?",
                (target_branch_id, session_id),
            ).fetchone()
            if target is None:
                raise StoreError("branch_not_found", 404, "Branch not found.")
            db.execute(
                "UPDATE sessions SET active_branch_id = ? WHERE id = ?",
                (target_branch_id, session_id),
            )
            return self._session_view(db, session_id)

    def update_state_fields(
        self,
        session_id: str,
        expected_branch_id: str,
        expected_version: int,
        updater: Callable[[dict], dict],
    ) -> dict:
        """Apply an engine-validated state mutation atomically at head without calling LLMs."""
        with self._transaction(write=True) as db:
            self._check_head(self._head(db, session_id), expected_branch_id, expected_version)
            self._require_idle(db, session_id)
            snap = self._snapshot(db, expected_branch_id, expected_version)
            state = json.loads(snap["state"])
            next_state = updater(state)
            db.execute(
                "UPDATE snapshots SET state = ? WHERE branch_id = ? AND version = ?",
                (_json(next_state), expected_branch_id, expected_version),
            )
            return self._session_view(db, session_id)

    def update_genre(
        self, session_id: str, genre_id: str, expected_branch_id: str, expected_version: int
    ) -> dict:
        """Update active genre presentation framing without mutating world facts or permissions."""
        with self._transaction(write=True) as db:
            self._check_head(self._head(db, session_id), expected_branch_id, expected_version)
            self._require_idle(db, session_id)
            snap = self._snapshot(db, expected_branch_id, expected_version)
            state = json.loads(snap["state"])
            state["genre"] = genre_id
            db.execute(
                "UPDATE snapshots SET state = ? WHERE branch_id = ? AND version = ?",
                (_json(state), expected_branch_id, expected_version),
            )
            return self._session_view(db, session_id)

    def update_acc(
        self,
        session_id: str,
        acc_config: dict,
        cog_hash: str,
        expected_branch_id: str,
        expected_version: int,
    ) -> dict:
        """Update branch-scoped ACC configuration without mutating facts or turn history."""
        with self._transaction(write=True) as db:
            self._check_head(self._head(db, session_id), expected_branch_id, expected_version)
            self._require_idle(db, session_id)
            snap = self._snapshot(db, expected_branch_id, expected_version)
            state = json.loads(snap["state"])
            state["acc"] = acc_config
            db.execute(
                "UPDATE snapshots SET state = ? WHERE branch_id = ? AND version = ?",
                (_json(state), expected_branch_id, expected_version),
            )
            db.execute(
                """INSERT INTO acc_branch_states (branch_id, session_id, profile_version, cognition_hash, runtime_state)
                   VALUES (?, ?, ?, ?, ?)
                   ON CONFLICT(branch_id) DO UPDATE SET
                     profile_version = excluded.profile_version,
                     cognition_hash = excluded.cognition_hash""",
                (
                    expected_branch_id,
                    session_id,
                    int(acc_config.get("profile_version", 1)),
                    cog_hash,
                    _json(state.get("acc_runtime") or {}),
                ),
            )
            return self._session_view(db, session_id)

    def acc_branch_state(self, session_id: str, branch_id: str) -> dict | None:
        with self._transaction() as db:
            row = db.execute(
                "SELECT * FROM acc_branch_states WHERE session_id = ? AND branch_id = ?",
                (session_id, branch_id),
            ).fetchone()
            if row is None:
                return None
            return {
                "branch_id": row["branch_id"],
                "profile_version": row["profile_version"],
                "cognition_hash": row["cognition_hash"],
                "runtime_state": json.loads(row["runtime_state"]),
            }

    def recover(self) -> None:
        """Call once on startup, before accepting requests or scheduling work."""
        with self._transaction(write=True) as db:
            db.execute(
                """UPDATE generations SET status = 'failed', stage = 'failed', error = 'interrupted'
                   WHERE status = 'running'"""
            )
