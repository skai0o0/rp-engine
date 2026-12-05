"""Level 9 Presentation Service, 3-Tier Visibility Resolver & Suggested Actions (0 LLM calls)."""

from __future__ import annotations

import re
from copy import deepcopy
from typing import Any, Literal
from urllib.parse import urlparse

from .assets import resolve_cinematic_stage, resolve_time_of_day
from .decision import relationship_mood
from .memory import normalize_memory
from .plugins import gameplay_read_model
from .world import inventory_view, public_scene, room_items_view
from .worlds import world_for_state

_TITLE_CLEAN_RE = re.compile(r"\s+")


def sanitize_asset_url(url: str | None) -> str | None:
    """Allow only safe relative `/...` or `https://` image URLs; return None otherwise."""
    if not isinstance(url, str):
        return None
    cleaned = url.strip()
    if not cleaned or len(cleaned) > 512 or any(ch in cleaned for ch in ("\r", "\n", "\t", "\\")):
        return None
    if cleaned.startswith("/") and not cleaned.startswith("//"):
        return cleaned
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() == "https" and parsed.netloc:
        return cleaned
    return None


def qualitative_relationship_label(rel: dict[str, Any]) -> str:
    """Map hidden numeric emotions into an observational Vietnamese relationship label."""
    anger = float(rel.get("anger", 0.0))
    trust = float(rel.get("trust", 0.5))
    concern = float(rel.get("concern", 0.0))
    curiosity = float(rel.get("curiosity", 0.0))
    if anger >= 0.45:
        return "Đang căng thẳng"
    if trust >= 0.70 and anger <= 0.15:
        return "Thân thiện"
    if concern >= 0.45:
        return "Quan tâm lo lắng"
    if trust < 0.45 or anger >= 0.25:
        return "Dè chừng"
    if curiosity >= 0.65:
        return "Tò mò cởi mở"
    return "Trung lập"


def build_suggested_actions(world: dict[str, Any], state: dict[str, Any]) -> list[dict[str, Any]]:
    """Generate deterministic 0-LLM-call suggested actions from current room state & affordances."""
    actions: list[dict[str, Any]] = []
    scene = public_scene(state)
    items = room_items_view(world, state)
    held = inventory_view(world, state)

    for item in items[:2]:
        actions.append(
            {
                "id": f"take:{item['id']}",
                "label": f"Nhặt {item['name']}",
                "segment": {"kind": "take", "target": item["id"]},
            }
        )

    for exit_info in scene["exits"]:
        dest = exit_info["id"]
        label = exit_info["label"]
        door_id = exit_info.get("door_id")
        door_state = exit_info.get("door_state")
        if door_id and door_state in {"closed", "locked"}:
            has_key = any(
                (world.get("items") or {}).get(inv["id"], {}).get("unlocks") == door_id
                for inv in held
            )
            action_verb = "Mở khóa & mở" if door_state == "locked" and has_key else "Mở"
            actions.append(
                {
                    "id": f"open:{door_id}",
                    "label": f"{action_verb} {label}",
                    "segment": {"kind": "open", "target": door_id},
                }
            )
        else:
            actions.append(
                {
                    "id": f"move:{dest}",
                    "label": f"Sang {label}",
                    "segment": {"kind": "move", "target": dest},
                }
            )

    for actor in scene["nearby"][:2]:
        actions.append(
            {
                "id": f"say:{actor['id']}",
                "label": f"Hỏi {actor['name']}",
                "segment": {
                    "kind": "say",
                    "target": actor["id"],
                    "text": f"{actor['name']} ơi, tình hình sao rồi?",
                },
            }
        )

    actions.append(
        {"id": "look:scene", "label": "Quan sát xung quanh", "segment": {"kind": "look"}}
    )
    return actions[:8]


def _world_map_view(
    world: dict[str, Any],
    state: dict[str, Any],
    *,
    scope: Literal["player", "author", "debug"],
) -> dict[str, Any]:
    user_id = world["player"]["id"]
    user_loc = state["positions"][user_id]
    adjacent_locs = {user_loc}
    for edge in world.get("edges") or []:
        left, right = edge["ends"]
        if user_loc in (left, right):
            adjacent_locs.update((left, right))
    discovered_locs = adjacent_locs | {
        str(loc)
        for loc in (state.get("discovered_locations") or [])
        if str(loc) in (world.get("locations") or {})
    }
    visible_edges: list[dict[str, Any]] = []

    for edge in world.get("edges") or []:
        left, right = edge["ends"]
        if scope == "player" and not (
            user_loc in (left, right) or (left in discovered_locs and right in discovered_locs)
        ):
            continue
        door_id = edge.get("door_id")
        visible_edges.append(
            {
                "from": left,
                "to": right,
                "door_id": door_id,
                "door_name": (world.get("doors") or {}).get(door_id, {}).get("name")
                if door_id
                else None,
                "door_state": (state.get("doors") or {}).get(door_id, "open")
                if door_id
                else "open",
            }
        )

    nodes = []
    for loc_id, cfg in (world.get("locations") or {}).items():
        if scope == "player" and loc_id not in discovered_locs:
            continue
        present_ids = [
            npc_id
            for npc_id in world.get("actors") or {}
            if state["positions"].get(npc_id) == loc_id
            and (scope != "player" or loc_id == user_loc)
        ]
        nodes.append(
            {
                "id": loc_id,
                "name": cfg.get("name", loc_id),
                "current": loc_id == user_loc,
                "discovered": loc_id in discovered_locs,
                "occupants": [
                    {"id": nid, "name": world["actors"][nid]["name"]} for nid in present_ids
                ],
            }
        )
    return {"current_location_id": user_loc, "nodes": nodes, "edges": visible_edges}


def build_presentation_view(
    data: dict[str, Any], *, scope: Literal["player", "author", "debug"] = "player"
) -> dict[str, Any]:
    """Build ACL-enforced 3-tier presentation read model (`player`, `author`, `debug`)."""
    state = data["state"]
    world = world_for_state(state)
    scene = public_scene(state)
    user_id = world["player"]["id"]
    user_loc = state["positions"][user_id]
    assets = world.get("assets") or {}
    actor_status = state.get("actor_status") or {}
    activities = state.get("activities") or {}
    goals_map = state.get("goals") or {}
    memories_raw = state.get("memories") or {}

    characters = []
    rel_edges = []
    quests = []

    for npc_id, cfg in (world.get("actors") or {}).items():
        loc_id = state["positions"].get(npc_id, "")
        in_scene = loc_id == user_loc
        rel = (state.get("relationships") or {}).get(npc_id, {})
        qual_label = qualitative_relationship_label(rel)
        raw_url = (assets.get("portraits") or {}).get(npc_id) or cfg.get("avatar_url")
        avatar = {
            "url": sanitize_asset_url(raw_url),
            "fallback": "initials",
            "initial": cfg["name"].strip()[:1].upper() or "?",
        }

        if scope == "player":
            entry: dict[str, Any] = {
                "id": npc_id,
                "name": cfg["name"],
                "presence": "in_scene" if in_scene else "away",
                "location": cfg_loc_name(world, loc_id) if in_scene else None,
                "location_id": loc_id if in_scene else None,
                "status": actor_status.get(npc_id, "awake") if in_scene else "unknown",
                "activity": activities.get(npc_id, "") if in_scene else None,
                "relationship_label": qual_label if in_scene else "Chưa rõ gần đây",
                "avatar": avatar,
            }
        else:
            entry = {
                "id": npc_id,
                "name": cfg["name"],
                "presence": "in_scene" if in_scene else "away",
                "location": cfg_loc_name(world, loc_id),
                "location_id": loc_id,
                "status": actor_status.get(npc_id, "awake"),
                "activity": activities.get(npc_id, ""),
                "relationship_label": qual_label,
                "relationship_mood": relationship_mood(rel),
                "relationships": deepcopy(rel),
                "goals": deepcopy(goals_map.get(npc_id, [])),
                "avatar": avatar,
            }
        characters.append(entry)

        if scope != "player" or in_scene:
            rel_edges.append(
                {
                    "source": user_id,
                    "target": npc_id,
                    "target_name": cfg["name"],
                    "label": qual_label,
                    **({"metrics": deepcopy(rel)} if scope != "player" else {}),
                }
            )

        for goal in goals_map.get(npc_id, []):
            if scope == "player" and not in_scene:
                continue
            quests.append(
                {
                    "id": goal["id"],
                    "owner_id": npc_id,
                    "owner_name": cfg["name"],
                    "text": goal["text"],
                    "status": goal.get("status", "active"),
                    **({"priority": goal.get("priority", 0.5)} if scope != "player" else {}),
                }
            )

    memories = []
    for mem_id, raw in memories_raw.items():
        witnesses = raw.get("witnesses") or []
        if scope == "player" and user_id not in witnesses:
            continue
        norm = normalize_memory(mem_id, raw, world)
        memories.append(
            {
                "id": norm["id"],
                "turn": norm["turn"],
                "content": norm["content"],
                "recall_strength": norm["recall_strength"],
            }
        )
    memories.sort(key=lambda m: (-int(m["turn"]), str(m["id"])))

    last_gen = data.get("last_generation")
    debug_block = None
    if scope == "debug" and last_gen:
        plan = last_gen.get("plan") if isinstance(last_gen.get("plan"), dict) else {}
        expr = plan.get("expression") if isinstance(plan.get("expression"), dict) else {}
        debug_block = {
            "last_decision": deepcopy(expr.get("trace") or []),
            "last_knowledge": deepcopy(expr.get("knowledge") or {}),
            "last_metrics": deepcopy(last_gen.get("metrics") or {}),
        }

    turn_num = int(state.get("turn", 0))
    return {
        "session_id": data["id"],
        "title": str(data.get("title") or "").strip(),
        "scope": scope,
        "world_id": state.get("world_id", "house"),
        "world_name": world.get("name", state.get("world_id", "house")),
        "scenario": data["scenario"],
        "genre": state.get("genre", "slice_of_life"),
        "branch_id": data["branch_id"],
        "version": data["version"],
        "chapter": {
            "number": max(1, (turn_num // 3) + 1),
            "title": world.get("name", state.get("world_id", "house")),
            "location": scene["location"],
            "clock": scene["clock"],
        },
        "scene": scene,
        "world_map": _world_map_view(world, state, scope=scope),
        "characters": characters,
        "relationships_graph": {
            "nodes": [
                {"id": user_id, "name": world["player"]["name"]},
                *[{"id": e["target"], "name": e["target_name"]} for e in rel_edges],
            ],
            "edges": rel_edges,
        },
        "quests": quests,
        "memories": memories[:20],
        "inventory": inventory_view(world, state),
        "room_items": room_items_view(world, state),
        "suggested_actions": build_suggested_actions(world, state),
        "cinematic": resolve_cinematic_stage(world, state, data.get("messages") or [], scope=scope),
        "plugins": gameplay_read_model(world, state),
        "debug": debug_block,
    }


def build_replay_frames(
    world: dict[str, Any],
    state: dict[str, Any],
    messages: list[dict[str, Any]],
    events: list[dict[str, Any]],
    *,
    scope: Literal["player", "author", "debug"] = "player",
) -> dict[str, Any]:
    """Read-only Cinematic Replay frames synthesized strictly from committed events & messages."""
    user_id = str((world.get("player") or {}).get("id") or "user")
    visible_events = [
        ev for ev in events if scope != "player" or user_id in (ev.get("witnesses") or [])
    ]
    events_by_turn: dict[int, list[dict[str, Any]]] = {}
    for ev in visible_events:
        events_by_turn.setdefault(int(ev.get("turn", 0)), []).append(ev)

    frames: list[dict[str, Any]] = []
    for idx, msg in enumerate(messages, 1):
        speaker_id = str(msg.get("speaker_id") or "")
        turn_hint = 0
        for ev in visible_events:
            if ev.get("actor_id") == speaker_id:
                turn_hint = int(ev.get("turn", 0))
        loc = str(state["positions"].get(user_id, ""))
        if turn_hint and turn_hint in events_by_turn and events_by_turn[turn_hint]:
            loc = str(events_by_turn[turn_hint][0].get("location") or loc)
        clock_sec = (
            int(events_by_turn[turn_hint][0].get("world_clock", state.get("clock_seconds", 68400)))
            if turn_hint and events_by_turn.get(turn_hint)
            else int(state.get("clock_seconds", 68400))
        )
        period, lighting = resolve_time_of_day(clock_sec)
        frames.append(
            {
                "frame": idx,
                "speaker_id": speaker_id,
                "speaker": str(msg.get("speaker") or speaker_id),
                "kind": str(msg.get("kind") or "npc"),
                "text": str(msg.get("text") or ""),
                "location": cfg_loc_name(world, loc),
                "time_of_day": period,
                "lighting": lighting,
            }
        )
    return {
        "session_title": str(state.get("world_id") or world.get("name") or ""),
        "scope": scope,
        "frames": frames,
        "readonly": True,
    }


def cfg_loc_name(world: dict[str, Any], loc_id: str) -> str:
    return str((world.get("locations") or {}).get(loc_id, {}).get("name", loc_id))
