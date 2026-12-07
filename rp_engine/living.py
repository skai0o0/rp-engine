"""Discrete-Event Simulation (DES) Activity State Machine, Goal Management & Cooldowns (0 LLM calls)."""

from __future__ import annotations

from collections.abc import Callable
from itertools import pairwise
from typing import Any


def _passage_open(world: dict, state: dict, source: str, destination: str) -> bool:
    for edge in world.get("edges", []):
        left, right = edge["ends"]
        if {source, destination} == {left, right}:
            door_id = edge.get("door_id")
            return state["doors"].get(door_id, "open") == "open" if door_id else True
    return False


def ensure_living_state(world: dict[str, Any], state: dict[str, Any]) -> None:
    """Hydrate structured DES `activity_tasks` & `speaker_cooldowns` if absent."""
    activities = state.setdefault("activities", {})
    tasks = state.setdefault("activity_tasks", {})
    state.setdefault("speaker_cooldowns", {})
    now = int(state.get("clock_seconds", 0))
    for npc_id, actor_cfg in (world.get("actors") or {}).items():
        label = str(activities.get(npc_id) or actor_cfg.get("initial_activity") or "idle")
        activities.setdefault(npc_id, label)
        if npc_id not in tasks or not isinstance(tasks[npc_id], dict):
            tasks[npc_id] = {
                "id": f"act_{npc_id}_init",
                "label": label,
                "status": "running" if label not in ("idle", "sleeping") else "queued",
                "started_at": now,
                "duration_s": 900,
                "accumulated_s": 0,
                "progress": 0.0,
                "priority": 0.5,
                "interruptible": True,
                "queue": [],
            }


def interrupt_actor_activity(
    state: dict[str, Any], npc_id: str, *, reason: str = "addressed"
) -> bool:
    """Pause an interruptible running DES activity when the NPC is engaged directly."""
    task = (state.get("activity_tasks") or {}).get(npc_id)
    if not isinstance(task, dict):
        return False
    if task.get("status") == "running" and bool(task.get("interruptible", True)):
        task["status"] = "paused"
        task["paused_reason"] = reason
        return True
    return False


def resume_paused_activities(state: dict[str, Any], *, exclude_ids: set[str] | None = None) -> None:
    """Resume paused interruptible tasks for actors not actively blocked this turn."""
    excluded = exclude_ids or set()
    for npc_id, task in (state.get("activity_tasks") or {}).items():
        if npc_id in excluded or not isinstance(task, dict):
            continue
        if task.get("status") == "paused":
            task["status"] = "running"
            task.pop("paused_reason", None)


def is_speaker_on_cooldown(state: dict[str, Any], npc_id: str) -> bool:
    """Return True if an unaddressed NPC is within its recent floor cooldown window."""
    until = int((state.get("speaker_cooldowns") or {}).get(npc_id, 0))
    now = int(state.get("clock_seconds", 0))
    return until > now


def set_speaker_cooldown(state: dict[str, Any], npc_id: str, cooldown_seconds: int) -> None:
    if cooldown_seconds <= 0:
        return
    now = int(state.get("clock_seconds", 0))
    state.setdefault("speaker_cooldowns", {})[npc_id] = now + int(cooldown_seconds)


def refresh_attention(world: dict, state: dict) -> None:
    """Reset transient focus from each actor's current task, alertness and fatigue."""
    for npc_id in world["actors"]:
        refresh_actor_attention(state, npc_id)


def refresh_actor_attention(state: dict, npc_id: str) -> None:
    status = state["actor_status"].get(npc_id, "awake")
    task = state["activity_tasks"].get(npc_id) or {}
    active = task.get("status") == "running"
    fatigue = float((state.get("needs", {}).get(npc_id) or {}).get("fatigue", 0.0))
    state.setdefault("attention", {})[npc_id] = {
        "primary_focus": task.get("id") if active else None,
        "alertness": round(0.0 if status == "sleeping" else max(0.2, 0.9 - fatigue * 0.7), 3),
        "distraction": round(float(task.get("priority", 0.5)) * 0.75 if active else 0.0, 3),
        "engagement": 0.0,
    }


def attend_event(
    state: dict, npc_id: str, event_id: str, *, directed: bool, salience: float
) -> bool:
    """Gate encoding after physical access. A weaker cue cannot displace a stronger focus."""
    focus = state["attention"][npc_id]
    engagement = round(min(1.0, salience * (0.55 + 0.45 * focus["alertness"])), 3)
    if not directed and engagement < focus["distraction"]:
        return False
    if directed or engagement >= focus["engagement"]:
        focus.update(primary_focus=event_id, engagement=engagement)
    return True


def advance_narrative(
    world: dict, state: dict, previous_seconds: int, events: list[dict]
) -> dict | None:
    """Release one due, authored opportunity in the current scene without choosing NPC actions."""
    director = state.setdefault("narrative", {"recent_actions": [], "opened": {}})
    now = state["clock_seconds"]
    location = state["positions"][world["player"]["id"]]
    recent = director["recent_actions"]
    recent.extend(
        f"{location}:{event['kind']}" for event in events if event["outcome"] != "not_performed"
    )
    del recent[:-12]
    unresolved = sum(
        question.get("status") == "open"
        for questions in state.get("open_questions", {}).values()
        for question in questions.values()
    )
    conflict = sum(event["outcome"] in {"locked", "resisted", "declined"} for event in events)
    repetition = round(1.0 - len(set(recent)) / max(1, len(recent)), 3) if recent else 0.0
    tension = max((rel.get("anger", 0.0) for rel in state["relationships"].values()), default=0.0)
    director["signals"] = {
        "conflict": conflict,
        "tension": tension,
        "unresolved": unresolved,
        "pacing": max(0, now - director.get("last_opened_at", previous_seconds)),
        "novelty": round(1.0 - repetition, 3),
        "repetition": repetition,
    }
    for opportunity in world.get("narrative_opportunities") or []:
        opportunity_id = opportunity["id"]
        due = int(opportunity["at"])
        if (
            opportunity["location"] != location
            or not due <= now < due + int(opportunity.get("expires_after_s", 900))
            or opportunity_id in director["opened"]
            or now - director.get("last_opened_at", -120) < 120
            or repetition < float(opportunity.get("min_repetition", 0.0))
        ):
            continue
        director["opened"][opportunity_id] = now
        director["last_opened_at"] = now
        return opportunity
    return None


LivingEventObserver = Callable[[str, str, dict], None]


def advance_living_world(
    world: dict,
    state: dict,
    previous_seconds: int,
    *,
    observe: LivingEventObserver | None = None,
) -> None:
    """Advance scheduled world events and DES Activity state machines at turn boundaries (§21)."""
    ensure_living_state(world, state)
    activities_cfg = world.get("activities") or []
    actor_status = state.setdefault("actor_status", {})
    activities = state.setdefault("activities", {})
    tasks = state.setdefault("activity_tasks", {})
    positions = state["positions"]
    now = int(state.get("clock_seconds", 0))
    delta_s = max(0, now - int(previous_seconds))

    # 1. Tick accumulated time & progress on active DES tasks without div-by-zero when duration_s == 0.
    for npc_id, task in tasks.items():
        if not isinstance(task, dict):
            continue
        was_completed = task.get("status") == "completed"
        if task.get("status") == "running" and delta_s > 0:
            task["accumulated_s"] = int(task.get("accumulated_s", 0)) + delta_s
        dur = int(task.get("duration_s", 0))
        if task.get("status") in {"running", "paused"}:
            if dur <= 0:
                task["progress"] = 1.0
                if task.get("status") == "running":
                    task["status"] = "completed"
            else:
                task["progress"] = round(min(1.0, max(0.0, task["accumulated_s"] / dur)), 4)
                if task["accumulated_s"] >= dur and task.get("status") == "running":
                    task["status"] = "completed"
        if task.get("status") == "completed":
            if observe and not was_completed:
                observe("living_activity_completed", npc_id, {})
            queue = task.get("queue") or []
            if queue:
                nxt = queue.pop(0)
                tasks[npc_id] = {
                    "id": str(nxt.get("id") or f"act_{npc_id}_{now}"),
                    "label": str(nxt.get("label") or "idle"),
                    "status": "running",
                    "started_at": now,
                    "duration_s": max(0, int(nxt.get("duration_s", 600))),
                    "accumulated_s": 0,
                    "progress": 1.0 if int(nxt.get("duration_s", 600)) == 0 else 0.0,
                    "priority": float(nxt.get("priority", 0.5)),
                    "interruptible": bool(nxt.get("interruptible", True)),
                    "queue": queue,
                }
                activities[npc_id] = tasks[npc_id]["label"]
                if observe:
                    observe("living_activity_started", npc_id, {})

    # 2. Apply due scheduled world activities/routes.
    for entry in activities_cfg:
        npc_id = entry.get("npc_id")
        if not npc_id or npc_id not in world.get("actors", {}):
            continue
        at = int(entry.get("at", -1))
        if not previous_seconds < at <= now:
            continue
        route = entry.get("route")
        if route and positions.get(npc_id) == route[0]:
            for src, dst in pairwise(route):
                if not _passage_open(world, state, src, dst):
                    break
                positions[npc_id] = dst
                if observe:
                    observe("living_move", npc_id, {"from_location": src, "target_id": dst})
        if "status" in entry:
            changed = actor_status.get(npc_id, "awake") != entry["status"]
            actor_status[npc_id] = entry["status"]
            if observe and changed:
                observe("living_status_changed", npc_id, {})
        if "activity" in entry:
            label = str(entry["activity"])
            activities[npc_id] = label
            dur = max(0, int(entry.get("duration_s", 600)))
            existing_queue = list((tasks.get(npc_id) or {}).get("queue") or [])
            tasks[npc_id] = {
                "id": str(entry.get("id") or f"sched_{npc_id}_{at}"),
                "label": label,
                "status": "completed" if dur == 0 else "running",
                "started_at": at,
                "duration_s": dur,
                "accumulated_s": max(0, now - at),
                "progress": 1.0 if dur == 0 else round(min(1.0, max(0.0, (now - at) / dur)), 4),
                "priority": float(entry.get("priority", 0.6)),
                "interruptible": bool(entry.get("interruptible", True)),
                "queue": existing_queue,
            }
            if observe:
                observe("living_activity_started", npc_id, {})
                if tasks[npc_id]["status"] == "completed":
                    observe("living_activity_completed", npc_id, {})


def update_goals(world: dict, state: dict) -> None:
    """Synchronize NPC goals with committed facts and resolved open questions."""
    goals_map = state.setdefault("goals", {})
    knowledge = state.get("knowledge") or {}
    open_questions = state.get("open_questions") or {}

    for npc_id in world.get("actors", {}):
        npc_goals = goals_map.setdefault(npc_id, [])
        npc_known = knowledge.get(npc_id) or {}
        npc_qs = open_questions.get(npc_id) or {}
        for goal in npc_goals:
            if goal.get("status") != "active":
                continue
            fact_id = goal.get("resolve_on_fact")
            qid = goal.get("resolve_on_question")
            if (fact_id and fact_id in npc_known) or (
                qid and (npc_qs.get(qid) or {}).get("status") == "resolved"
            ):
                goal["status"] = "completed"
