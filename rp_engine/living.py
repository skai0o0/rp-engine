"""Discrete-Event Simulation (DES) Living World Scheduler & Goal Management (0 LLM calls)."""

from __future__ import annotations

from itertools import pairwise


def _passage_open(world: dict, state: dict, source: str, destination: str) -> bool:
    for edge in world.get("edges", []):
        left, right = edge["ends"]
        if {source, destination} == {left, right}:
            door_id = edge.get("door_id")
            return state["doors"].get(door_id, "open") == "open" if door_id else True
    return False


def advance_living_world(world: dict, state: dict, previous_seconds: int) -> None:
    """Apply background discrete-event schedule & activity transitions at turn boundaries."""
    activities_cfg = world.get("activities") or []
    actor_status = state.setdefault("actor_status", {})
    activities = state.setdefault("activities", {})
    positions = state["positions"]
    now = int(state.get("clock_seconds", 0))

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
        if "status" in entry:
            actor_status[npc_id] = entry["status"]
        if "activity" in entry:
            activities[npc_id] = entry["activity"]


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
