import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from rp_engine.store import Store, StoreError


@pytest.fixture
def store_session(tmp_path):
    path = tmp_path / "engine.db"
    store = Store(path)
    return path, store, store.create_session("demo", {"room": {"name": "Sân", "turn": 0}})


def assert_error(exc, code, status_code=409):
    assert exc.value.code == code
    assert exc.value.status_code == status_code


def test_claim_idempotency_survives_head_change(store_session):
    _, store, session = store_session
    sid, branch, version = session["id"], session["branch_id"], session["version"]
    first, created = store.claim(sid, "request", branch, version, "fingerprint")
    assert created
    assert first["status"] == "running"
    assert first["stage"] == "queued"
    assert store.claim(sid, "request", branch, version, "fingerprint") == (first, False)
    assert store.session(sid)["active_generation"] == first

    done = store.finish(sid, first["id"], {"turn": 1}, [{"text": "First"}])
    assert done["status"] == done["stage"] == "committed"
    assert store.claim(sid, "request", branch, version, "fingerprint") == (done, False)
    with pytest.raises(StoreError) as exc:
        store.claim(sid, "request", branch, version, "different fingerprint")
    assert_error(exc, "idempotency_conflict")
    with pytest.raises(StoreError) as exc:
        store.claim(sid, "new request", branch, version, "new fingerprint")
    assert_error(exc, "stale_version")
    head = store.session(sid)
    assert head["version"] == version + 1
    assert head["messages"] == [{"text": "First"}]
    assert head["active_generation"] is None


@pytest.mark.parametrize("same_request", [True, False])
def test_racing_claims_only_create_one_generation(store_session, same_request):
    path, store, session = store_session
    sid, branch, version = session["id"], session["branch_id"], session["version"]
    stores = (store, Store(path))
    barrier = Barrier(2)

    def run(index):
        request = "same" if same_request else f"request-{index}"
        barrier.wait(timeout=5)
        try:
            return stores[index].claim(sid, request, branch, version, request)
        except StoreError as exc:
            return exc

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(run, range(2)))
    winners = [result[0] for result in results if isinstance(result, tuple) and result[1]]
    assert len(winners) == 1
    if same_request:
        assert (winners[0], False) in results
    else:
        loser = next(result for result in results if isinstance(result, StoreError))
        assert (loser.code, loser.status_code) == ("generation_in_progress", 409)
    assert store.session(sid)["active_generation"] == winners[0]


def test_failure_keeps_s2_and_committed_session_unchanged(store_session):
    _, store, session = store_session
    sid, branch, version = session["id"], session["branch_id"], session["version"]
    attempt, _ = store.claim(sid, "request", branch, version, "fingerprint")
    gid = attempt["id"]
    base = store.base_state(sid, gid)
    base["state"]["room"]["turn"] = 10
    base["messages"].append({"text": "fake"})
    projected = {"next": base["state"], "steps": ["respond"]}
    store.save_plan(sid, gid, projected)
    store.save_plan(sid, gid, {"steps": ["respond"], "next": base["state"]})
    with pytest.raises(StoreError) as exc:
        store.save_plan(sid, gid, {"steps": ["something different"]})
    assert_error(exc, "plan_conflict")
    store.progress(sid, gid, stage="expression", api_calls=2, metrics={"elapsed_ms": 9})
    store.progress(sid, gid, stage="validation", api_calls=2)

    current = store.session(sid)
    for key in ("state", "messages", "version", "branch_id", "branches"):
        assert current[key] == session[key]
    assert current["active_generation"]["stage"] == "validation"
    assert store.base_state(sid, gid) == {"state": session["state"], "messages": []}

    failed = store.fail(sid, gid, "invalid_expression")
    assert failed["status"] == failed["stage"] == "failed"
    assert failed["api_calls"] == 2
    assert failed["metrics"] == {"elapsed_ms": 9}
    assert failed["plan"] == projected
    assert store.fail(sid, gid, "second failure") == failed
    assert store.generation(sid, gid) == failed
    current = store.session(sid)
    for key in ("state", "messages", "version", "branch_id", "branches"):
        assert current[key] == session[key]
    assert current["active_generation"] is None
    with pytest.raises(StoreError) as exc:
        store.finish(sid, gid, {}, [])
    assert_error(exc, "generation_not_running")


def test_restart_recovery_retains_retryable_plan(store_session):
    path, store, session = store_session
    sid, branch, version = session["id"], session["branch_id"], session["version"]
    attempt, _ = store.claim(sid, "first", branch, version, "fp1")
    gid = attempt["id"]
    plan = {"state": {"turn": 1}, "steps": [{"intent": "wait"}]}
    store.save_plan(sid, gid, plan)
    store.progress(sid, gid, stage="expression", api_calls=2)

    reopened = Store(path)
    reopened.recover()
    reopened.recover()
    failed = reopened.generation(sid, gid)
    assert failed["status"] == failed["stage"] == "failed"
    assert failed["error"] == "interrupted"
    assert failed["plan"] == plan
    assert failed["api_calls"] == 2
    assert reopened.session(sid)["active_generation"] is None
    assert reopened.session(sid)["branch_id"] == branch
    replay, created = reopened.claim(sid, "first", branch, version, "fp1")
    assert not created and replay == failed

    retry, created = reopened.claim(sid, "retry", branch, version, "fp2", retry_of=gid)
    assert created
    assert retry["plan"] == plan
    assert retry["api_calls"] == 0
    assert reopened.base_state(sid, retry["id"]) == {"state": session["state"], "messages": []}
    assert reopened.session(sid)["branches"] == session["branches"]
    reopened.progress(sid, retry["id"], stage="expression", api_calls=1)
    done = reopened.finish(sid, retry["id"], plan["state"], [{"text": "Recovered"}])
    assert done["retry_of"] == gid
    assert done["api_calls"] == 1
    assert done["branch_id"] != branch
    assert reopened.session(sid)["branch_id"] == done["branch_id"]
    assert reopened.session(sid)["messages"] == [{"text": "Recovered"}]


def test_retry_uses_historical_snapshot_and_only_success_creates_branch(store_session):
    _, store, session = store_session
    sid, root = session["id"], session["branch_id"]

    def turn(index, *, save_plan=False):
        claim, _ = store.claim(sid, str(index), root, index - 1, f"fp{index}")
        if save_plan:
            store.save_plan(sid, claim["id"], {"steps": [{"intent": "wait"}]})
        return store.finish(sid, claim["id"], {"turn": index}, [{"text": f"root {index}"}])

    turn(1)
    source = turn(2, save_plan=True)
    turn(3)
    source_id = source["id"]
    main_head = store.session(sid)
    base = {"state": {"turn": 1}, "messages": [{"text": "root 1"}]}
    assert store.base_state(sid, source_id) == base

    with pytest.raises(StoreError) as exc:
        store.claim(sid, "stale-retry", root, 2, "stale", retry_of=source_id)
    assert_error(exc, "stale_version")
    retry, _ = store.claim(sid, "failed-retry", root, 3, "failed", retry_of=source_id)
    assert retry["expected_version"] == 3
    assert retry["base_version"] == 1
    assert store.base_state(sid, retry["id"]) == base
    with pytest.raises(StoreError) as exc:
        store.switch(sid, root, root, 3)
    assert_error(exc, "generation_in_progress")
    store.fail(sid, retry["id"], "invalid_expression")
    failed_head = store.session(sid)
    for key in ("state", "messages", "version", "branch_id", "branches"):
        assert failed_head[key] == main_head[key]

    retry2, _ = store.claim(sid, "successful-retry", root, 3, "success", retry_of=retry["id"])
    fork_state = {"turn": 2, "branch_only": True}
    done = store.finish(sid, retry2["id"], fork_state, [{"text": "fork 2"}])
    fork = store.session(sid)
    child = done["branch_id"]
    assert child != root and child == fork["branch_id"]
    assert fork["version"] == 2
    assert fork["state"] == fork_state
    assert fork["messages"] == base["messages"] + [{"text": "fork 2"}]
    assert {row["id"]: row["version"] for row in fork["branches"]} == {root: 3, child: 2}
    assert store.claim(sid, "successful-retry", root, 3, "success", retry_of=retry["id"]) == (
        done,
        False,
    )

    sibling, _ = store.claim(sid, "sibling", child, 2, "sibling", retry_of=source_id)
    assert sibling["expected_branch_id"] == child
    assert sibling["base_branch_id"] == root
    assert store.base_state(sid, sibling["id"]) == base
    store.fail(sid, sibling["id"], "invalid_expression")
    with pytest.raises(StoreError) as exc:
        store.switch(sid, root, root, 2)
    assert_error(exc, "stale_version")
    switched = store.switch(sid, root, child, 2)
    for key in ("state", "messages", "version", "branch_id"):
        assert switched[key] == main_head[key]
    assert store.generation(sid, source_id) == source
    switched = store.switch(sid, child, root, 3)
    for key in ("state", "messages", "version", "branch_id"):
        assert switched[key] == fork[key]


def test_retry_commit_rolls_back_branch_switch_and_messages_together(store_session):
    path, store, session = store_session
    sid, root, version = session["id"], session["branch_id"], session["version"]
    attempt, _ = store.claim(sid, "first", root, version, "fp")
    store.save_plan(sid, attempt["id"], {"steps": ["respond"]})
    store.fail(sid, attempt["id"], "invalid_expression")
    retry, _ = store.claim(sid, "retry", root, version, "fp2", retry_of=attempt["id"])
    before = store.session(sid)
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        db.execute("""
            CREATE TRIGGER fail_retry_commit BEFORE UPDATE ON generations
            WHEN NEW.status = 'committed'
            BEGIN SELECT RAISE(ABORT, 'injected commit failure'); END
        """)
    with pytest.raises(sqlite3.IntegrityError, match="injected commit failure"):
        store.finish(sid, retry["id"], {"turn": 1}, [{"text": "not published"}])
    assert store.session(sid) == before
    with closing(sqlite3.connect(path)) as db, db:
        assert db.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 1
        assert db.execute("PRAGMA foreign_key_check").fetchall() == []
        db.execute("DROP TRIGGER fail_retry_commit")
    done = store.finish(sid, retry["id"], {"turn": 1}, [{"text": "published"}])
    assert store.session(sid)["branch_id"] == done["branch_id"]
    assert store.session(sid)["messages"] == [{"text": "published"}]


def test_resources_and_idempotency_are_scoped_per_session(store_session):
    _, store, session = store_session
    sid, branch, version = session["id"], session["branch_id"], session["version"]
    other = store.create_session("other", {})
    other_id = other["id"]
    first, _ = store.claim(sid, "same", branch, version, "fp")
    second, created = store.claim(other_id, "same", other["branch_id"], other["version"], "fp")
    assert created and first["id"] != second["id"]
    store.fail(sid, first["id"], "no_plan_saved")
    with pytest.raises(StoreError) as exc:
        store.claim(sid, "no-plan", branch, version, "fp2", retry_of=first["id"])
    assert_error(exc, "retry_unavailable")
    with pytest.raises(StoreError) as exc:
        store.generation(sid, second["id"])
    assert_error(exc, "generation_not_found", 404)
    with pytest.raises(StoreError) as exc:
        store.switch(sid, other["branch_id"], branch, version)
    assert_error(exc, "branch_not_found", 404)
    with pytest.raises(StoreError) as exc:
        store.session("unknown")
    assert_error(exc, "session_not_found", 404)


def test_last_generation_uses_latest_terminal_attempt_on_active_branch(store_session):
    path, store, session = store_session
    sid, root, version = session["id"], session["branch_id"], session["version"]
    assert session["last_generation"] is None
    first, _ = store.claim(sid, "first", root, version, "fp1")
    store.save_plan(sid, first["id"], {"steps": ["respond"]})
    first_failed = store.fail(sid, first["id"], "invalid_expression")
    assert store.session(sid)["last_generation"] == first_failed
    second, _ = store.claim(sid, "second", root, version, "fp2", retry_of=first["id"])
    running = store.session(sid)
    assert running["active_generation"] == second
    assert running["last_generation"] == first_failed
    second_failed = store.fail(sid, second["id"], "invalid_expression")

    retry, _ = store.claim(sid, "retry", root, version, "fp3", retry_of=second["id"])
    done = store.finish(sid, retry["id"], {"turn": 1}, [])
    child = done["branch_id"]
    assert Store(path).session(sid)["last_generation"] == done
    assert store.switch(sid, root, child, version + 1)["last_generation"] == second_failed
    assert store.switch(sid, child, root, version)["last_generation"] == done
