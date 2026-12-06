"""Mandatory live-LLM pragmatic verification for multi-NPC group chat & complex prose."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from rp_engine.api import create_app
from rp_engine.memory import fold_vi
from rp_engine.worlds import clear_world_cache, list_worlds

_THOUGHT_LEAK_SNIPPETS = ("đói bụng", "ngại nói")
_SOUTHERN_PRONOUN_RE = re.compile(
    r"\b(?:tui|tụi\s+mình|tụi\s+tui|bà|ông|tao|mày|mình|cậu|nem|thư|ánh)\b",
    re.IGNORECASE,
)


def _wait_terminal(client: TestClient, session_path: str, gen_id: str) -> dict:
    with client.stream("GET", f"{session_path}/generations/{gen_id}/stream") as stream:
        stream.raise_for_status()
        latest = None
        for line in stream.iter_lines():
            if line.startswith("data: "):
                latest = json.loads(line[6:])
    if latest and latest["status"] != "running":
        return latest
    for _ in range(180):
        gen = client.get(f"{session_path}/generations/{gen_id}").raise_for_status().json()
        if gen["status"] != "running":
            return gen
        time.sleep(0.25)
    return gen


def _load_live_env() -> list[str]:
    env_file = Path(".env")
    if env_file.is_file():
        from dotenv import load_dotenv

        load_dotenv(env_file, override=False)
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    return [
        key
        for key in ("OPENROUTER_API_KEY", "GOOGLE_AI_STUDIO_API_KEY")
        if not os.getenv(key, "").strip()
    ]


def _ensure_campus_world(temp_root: Path) -> str:
    clear_world_cache()
    if any(w["id"] == "campus_life_nem" for w in list_worlds()):
        return "existing"
    fixture = Path("tests/fixtures/campus_life_nem.json")
    if not fixture.is_file():
        raise FileNotFoundError(f"Missing fixture: {fixture}")
    custom_dir = temp_root / "custom_worlds"
    custom_dir.mkdir(parents=True, exist_ok=True)
    shutil.copy2(fixture, custom_dir / "campus_life_nem.json")
    os.environ["RP_CUSTOM_WORLDS_DIR"] = str(custom_dir)
    clear_world_cache()
    return "fixture_fallback"


def _contains_thought_leak(text: str) -> list[str]:
    folded = fold_vi(text)
    return [snippet for snippet in _THOUGHT_LEAK_SNIPPETS if fold_vi(snippet) in folded]


def _collect_strings(obj: object) -> list[str]:
    out: list[str] = []
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, list):
        for item in obj:
            out.extend(_collect_strings(item))
    elif isinstance(obj, dict):
        for val in obj.values():
            out.extend(_collect_strings(val))
    return out


def run_verification() -> tuple[bool, dict]:
    missing_keys = _load_live_env()
    if missing_keys:
        return False, {"error": f"Missing live credentials: {', '.join(missing_keys)}"}

    prev_custom_dir = os.environ.get("RP_CUSTOM_WORLDS_DIR")
    failures: list[str] = []
    turns_spec = [
        {
            "turn": 1,
            "raw_text": (
                "*vẫy tay với Thư rồi nhìn sang Ánh* "
                "(Mình hơi đói bụng nhưng ngại nói) "
                "Chào Thư và Ánh, hai bà trưa nay ăn cơm sườn chưa?"
            ),
        },
        {
            "turn": 2,
            "raw_text": (
                "Tối nay mình qua thư viện với Vy được không, "
                "hay để hôm khác cho tiện cả Thư với Ánh?"
            ),
        },
    ]

    with tempfile.TemporaryDirectory(prefix="rp_live_multi_npc_") as tmp:
        tmp_path = Path(tmp)
        world_source = _ensure_campus_world(tmp_path)
        db_path = tmp_path / "verify_live.sqlite3"
        try:
            with TestClient(
                create_app(db_path, mode="live"), base_url="http://localhost"
            ) as client:
                health = client.get("/api/v1/health").raise_for_status().json()
                policies = client.get("/api/v1/config/policies").raise_for_status().json()
                budget = policies["api_budget"]
                if health.get("mode") != "live":
                    failures.append(f"Expected live mode, got {health.get('mode')!r}")
                if (
                    budget.get("max_llm_calls_per_generation") != 2
                    or budget.get("allow_third_llm_call_on_error")
                ):
                    failures.append(f"Unexpected api_budget: {budget}")

                session = (
                    client.post(
                        "/api/v1/sessions",
                        json={"world_id": "campus_life_nem", "scenario": "noon_hangout"},
                    )
                    .raise_for_status()
                    .json()
                )
                session_path = f"/api/v1/sessions/{session['id']}"
                seen_speakers: set[str] = set()
                turn_reports: list[dict] = []

                for item in turns_spec:
                    prev_msg_count = len(session["messages"])
                    t0 = time.monotonic()
                    created = (
                        client.post(
                            f"{session_path}/turns",
                            json={
                                "client_request_id": uuid.uuid4().hex,
                                "branch_id": session["branch_id"],
                                "expected_state_version": session["version"],
                                "raw_text": item["raw_text"],
                            },
                        )
                        .raise_for_status()
                        .json()
                    )
                    gen = _wait_terminal(client, session_path, created["id"])
                    elapsed_ms = round((time.monotonic() - t0) * 1000, 1)

                    session = client.get(session_path).raise_for_status().json()
                    new_messages = session["messages"][prev_msg_count:]
                    npc_messages = [m for m in new_messages if m.get("kind") == "npc"]
                    events_resp = (
                        client.get(f"{session_path}/events", params={"scope": "debug", "limit": 50})
                        .raise_for_status()
                        .json()
                    )
                    inspector = (
                        client.get(f"{session_path}/inspector", params={"scope": "debug"})
                        .raise_for_status()
                        .json()
                    )

                    status = gen.get("status")
                    api_calls = gen.get("api_calls")
                    if status != "committed":
                        failures.append(
                            f"Turn {item['turn']} status={status!r} error={gen.get('error')!r}"
                        )
                    if not isinstance(api_calls, int) or api_calls > 2:
                        failures.append(f"Turn {item['turn']} api_calls={api_calls} (> 2)")

                    leaks_found: list[str] = []
                    for msg in new_messages:
                        hits = _contains_thought_leak(str(msg.get("text", "")))
                        if hits:
                            leaks_found.extend(f"message:{msg.get('speaker_id')}:{h}" for h in hits)
                    for ev in events_resp.get("events", []):
                        for s in _collect_strings(ev):
                            hits = _contains_thought_leak(s)
                            if hits:
                                leaks_found.extend(f"event:{ev.get('id')}:{h}" for h in hits)
                    for ch in inspector.get("characters", []):
                        for mem in ch.get("recent_memories", []):
                            hits = _contains_thought_leak(str(mem.get("content", "")))
                            if hits:
                                leaks_found.extend(
                                    f"memory:{ch.get('id')}:{mem.get('id')}:{h}" for h in hits
                                )
                    if leaks_found:
                        failures.append(
                            f"Turn {item['turn']} thought leak detected: {sorted(set(leaks_found))}"
                        )

                    bad_literal = [
                        m.get("speaker_id")
                        for m in npc_messages
                        if "người chơi" in str(m.get("text", "")).lower()
                    ]
                    if bad_literal:
                        failures.append(
                            f"Turn {item['turn']} literal 'người chơi' in {bad_literal}"
                        )

                    out_of_room = [
                        m.get("speaker_id")
                        for m in npc_messages
                        if m.get("speaker_id") == "truc_vy"
                    ]
                    if out_of_room:
                        failures.append(f"Turn {item['turn']} cross-room ACL leak: truc_vy spoke")

                    pronoun_hits: dict[str, list[str]] = {}
                    for m in npc_messages:
                        spk = str(m.get("speaker_id"))
                        seen_speakers.add(spk)
                        txt = str(m.get("text", ""))
                        matches = sorted({w.lower() for w in _SOUTHERN_PRONOUN_RE.findall(txt)})
                        pronoun_hits[spk] = matches
                        if not matches:
                            failures.append(
                                f"Turn {item['turn']} speaker {spk} lacked natural VN pronouns"
                            )

                    metrics = gen.get("metrics") or {}
                    stage_summary = {}
                    for st in ("cognition", "expression"):
                        if isinstance(metrics.get(st), dict):
                            m_st = metrics[st]
                            stage_summary[st] = {
                                k: m_st.get(k)
                                for k in (
                                    "provider",
                                    "model",
                                    "prompt_version",
                                    "latency_ms",
                                    "input_tokens",
                                    "output_tokens",
                                )
                                if k in m_st
                            }

                    turn_reports.append(
                        {
                            "turn": item["turn"],
                            "input": item["raw_text"],
                            "status": status,
                            "error": gen.get("error"),
                            "api_calls": api_calls,
                            "elapsed_ms": elapsed_ms,
                            "stage_metrics": stage_summary,
                            "speakers": [m.get("speaker_id") for m in npc_messages],
                            "dialogue": [
                                {"speaker_id": m.get("speaker_id"), "text": m.get("text")}
                                for m in npc_messages
                            ],
                            "pronoun_hits": pronoun_hits,
                            "thought_leaks": sorted(set(leaks_found)),
                            "knowledge_refs": (
                                (inspector.get("last_knowledge") or {}).get("retrieved_reference_ids")
                                or []
                            ),
                            "arbiter_decisions": [
                                {
                                    "npc_id": d.get("npc_id"),
                                    "selected": d.get("selected"),
                                    "address_level": d.get("address_level"),
                                    "speaker_score": d.get("speaker_score"),
                                    "target_id": d.get("target_id"),
                                    "intent": d.get("intent"),
                                }
                                for d in (inspector.get("last_decision") or [])
                            ],
                        }
                    )

                missing_actors = sorted({"minh_thu", "ngoc_anh"} - seen_speakers)
                if missing_actors:
                    failures.append(
                        f"Expected both minh_thu and ngoc_anh to participate; missing: {missing_actors}"
                    )

                report = {
                    "ok": not failures,
                    "world_source": world_source,
                    "mode": health.get("mode"),
                    "budget": budget,
                    "participating_speakers": sorted(seen_speakers),
                    "turns": turn_reports,
                    "failures": failures,
                }
                return not failures, report
        finally:
            if prev_custom_dir is None:
                os.environ.pop("RP_CUSTOM_WORLDS_DIR", None)
            else:
                os.environ["RP_CUSTOM_WORLDS_DIR"] = prev_custom_dir
            clear_world_cache()


def main() -> int:
    ok, report = run_verification()
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
