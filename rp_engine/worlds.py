"""Multi-world & character pack loader + Creator Studio custom world persistence."""

from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from functools import cache
from pathlib import Path
from typing import Any

_BUILTIN_WORLDS = frozenset({"house", "cafe_rain"})
_WORLD_ID_RE = re.compile(r"^[a-zA-Z0-9_-]{2,48}$")
_DEFAULT_DURATIONS = {
    "open": 5,
    "close": 5,
    "move": 15,
    "say": 20,
    "emote": 10,
    "invite": 5,
    "look": 5,
    "wait": 15,
    "take": 5,
    "drop": 5,
    "use": 5,
    "interact": 10,
}


def custom_worlds_dir() -> Path:
    configured = os.environ.get("RP_CUSTOM_WORLDS_DIR", "").strip()
    return Path(configured) if configured else Path(".runtime/custom_worlds")


@cache
def _load_json(path_str: str) -> dict:
    return json.loads(Path(path_str).read_text(encoding="utf-8"))


def _world_paths() -> list[Path]:
    data_dir = Path(__file__).with_name("data")
    paths: list[Path] = [data_dir / "house.json"]
    worlds_dir = data_dir / "worlds"
    if worlds_dir.is_dir():
        paths.extend(sorted(worlds_dir.glob("*.json")))
    extra_dir = os.environ.get("RP_WORLDS_DIR", "").strip()
    if extra_dir:
        extra_path = Path(extra_dir)
        if extra_path.is_dir():
            paths.extend(sorted(extra_path.glob("*.json")))
    custom_dir = custom_worlds_dir()
    if custom_dir.is_dir():
        paths.extend(sorted(custom_dir.glob("*.json")))
    return paths


def _catalog() -> dict[str, dict]:
    worlds: dict[str, dict] = {}
    for path in _world_paths():
        if not path.is_file():
            continue
        raw = _load_json(str(path.resolve()))
        world_id = str(raw.get("id") or path.stem)
        worlds[world_id] = raw
    return worlds


def clear_world_cache() -> None:
    _load_json.cache_clear()


def scenario_doors(world: dict, scenario: str) -> dict[str, str]:
    """Extract door map regardless of V0.1 flat dict or V0.3 labeled scenario dict."""
    entry = world["scenarios"][scenario]
    if isinstance(entry, dict) and isinstance(entry.get("doors"), dict):
        return dict(entry["doors"])
    return dict(entry)


def scenario_label(world: dict, scenario: str) -> str:
    entry = world["scenarios"][scenario]
    if isinstance(entry, dict) and isinstance(entry.get("label"), str):
        return entry["label"]
    labels = world.get("scenario_labels") or {}
    return str(labels.get(scenario, scenario))


def list_worlds() -> list[dict]:
    """Return available world packs and their selectable scenarios for UI/API discovery."""
    result = []
    for world_id, world in _catalog().items():
        result.append(
            {
                "id": world_id,
                "name": world.get("name", world_id),
                "builtin": world_id in _BUILTIN_WORLDS,
                "default_genre": world.get("default_genre", "slice_of_life"),
                "scenarios": [
                    {"id": sid, "label": scenario_label(world, sid)}
                    for sid in world.get("scenarios", {})
                ],
            }
        )
    return result


def load_world(world_id: str = "house") -> dict:
    catalog = _catalog()
    if world_id not in catalog:
        raise ValueError(f"Unknown world: {world_id!r}")
    return catalog[world_id]


def resolve_world_for_scenario(scenario: str, world_id: str | None = None) -> tuple[dict, str]:
    """Resolve a (world_dict, resolved_world_id) pair for SessionCreate validation."""
    catalog = _catalog()
    if world_id is not None:
        if world_id not in catalog:
            raise ValueError(f"Unknown world: {world_id!r}")
        world = catalog[world_id]
        if scenario not in world.get("scenarios", {}):
            raise ValueError(f"Unknown scenario {scenario!r} in world {world_id!r}")
        return world, world_id

    # Prefer default 'house' world first for backward compatibility with V0.1/V0.2 requests.
    ordered = ["house", *(wid for wid in catalog if wid != "house")]
    for wid in ordered:
        if wid in catalog and scenario in catalog[wid].get("scenarios", {}):
            return catalog[wid], wid
    raise ValueError(f"Unknown world scenario: {scenario!r}")


def world_for_state(state: dict) -> dict:
    return load_world(str(state.get("world_id") or "house"))


def _slugify(value: str, fallback: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "_", value.strip()).strip("_").lower()
    if len(cleaned) >= 2 and _WORLD_ID_RE.fullmatch(cleaned):
        return cleaned[:48]
    return fallback


def validate_and_normalize_world(world_data: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(world_data, dict):
        raise TypeError("invalid_world_pack")
    world_id = str(world_data.get("id") or "").strip()
    if not _WORLD_ID_RE.fullmatch(world_id):
        raise ValueError("invalid_world_pack")
    if world_id in _BUILTIN_WORLDS:
        raise PermissionError("builtin_world_protected")

    name = str(world_data.get("name") or "").strip()
    locations = world_data.get("locations")
    actors = world_data.get("actors")
    if (
        not name
        or not isinstance(locations, dict)
        or not locations
        or not isinstance(actors, dict)
        or not actors
    ):
        raise ValueError("invalid_world_pack")

    loc_ids = set(locations.keys())
    norm_locations = {
        str(lid): {"name": str((cfg or {}).get("name") or lid)} for lid, cfg in locations.items()
    }
    raw_doors = world_data.get("doors") or {}
    norm_doors = {
        str(did): {"name": str((cfg or {}).get("name") or did)} for did, cfg in raw_doors.items()
    }
    norm_edges = []
    for edge in world_data.get("edges") or []:
        ends = edge.get("ends") if isinstance(edge, dict) else None
        if not isinstance(ends, list) or len(ends) != 2 or not set(ends) <= loc_ids:
            raise ValueError("invalid_world_pack")
        item: dict[str, Any] = {"ends": [str(ends[0]), str(ends[1])]}
        if edge.get("door_id"):
            did = str(edge["door_id"])
            item["door_id"] = did
            norm_doors.setdefault(did, {"name": did})
        norm_edges.append(item)

    first_loc = next(iter(norm_locations))
    raw_positions = dict(world_data.get("positions") or {})
    norm_positions = {"user": str(raw_positions.get("user") or first_loc)}
    if norm_positions["user"] not in loc_ids:
        raise ValueError("invalid_world_pack")

    norm_actors: dict[str, dict[str, Any]] = {}
    norm_relationships = dict(world_data.get("relationships") or {})
    for npc_id, cfg in actors.items():
        if not isinstance(cfg, dict) or not str(npc_id).strip():
            raise ValueError("invalid_world_pack")
        nid = str(npc_id)
        if nid == "user":
            raise ValueError("invalid_world_pack")
        pos = str(raw_positions.get(nid) or first_loc)
        if pos not in loc_ids:
            raise ValueError("invalid_world_pack")
        norm_positions[nid] = pos
        pronouns = dict(cfg.get("pronouns") or {})
        pronouns.setdefault("user", ["tôi", "bạn"])
        pronouns.setdefault("default", ["tôi", "bạn"])
        personality = dict(cfg.get("personality") or {})
        for trait, default_v in (
            ("autonomy", 0.6),
            ("agreeableness", 0.65),
            ("empathy", 0.65),
            ("curiosity", 0.6),
            ("patience", 0.65),
            ("talkativeness", 0.65),
            ("emotional_regulation", 0.65),
        ):
            personality.setdefault(trait, default_v)
        weights = dict(cfg.get("decision_weights") or {})
        weights.setdefault("goal_alignment", 0.25)
        weights.setdefault("emotional_alignment", 0.25)
        weights.setdefault("social_benefit", 0.30)
        weights.setdefault("cost_avoidance", 0.20)
        norm_actors[nid] = {
            "name": str(cfg.get("name") or nid),
            "age": int(cfg.get("age", 24)),
            "accepts_invites": bool(cfg.get("accepts_invites", True)),
            "initial_status": str(cfg.get("initial_status") or "awake"),
            "initial_activity": str(cfg.get("initial_activity") or "chatting"),
            **(
                {"initial_goals": deepcopy(cfg["initial_goals"])}
                if cfg.get("initial_goals")
                else {}
            ),
            "voice": str(cfg.get("voice") or "Tự nhiên, rõ ràng và giữ đúng tính cách."),
            "pronouns": pronouns,
            "personality": personality,
            "decision_weights": weights,
            "boundaries": [str(b) for b in (cfg.get("boundaries") or [])],
            **(
                {"appraisal_profile": cfg["appraisal_profile"]}
                if cfg.get("appraisal_profile")
                else {}
            ),
        }
        rel = dict(norm_relationships.get(nid) or {})
        rel.setdefault("anger", 0.05)
        rel.setdefault("trust", 0.65)
        rel.setdefault("concern", 0.20)
        rel.setdefault("curiosity", 0.50)
        norm_relationships[nid] = rel

    scenarios = deepcopy(world_data.get("scenarios") or {})
    if not scenarios:
        scen_id = str(world_data.get("scenario_id") or f"{world_id}_default")
        scen_label = str(world_data.get("scenario_label") or f"{name} · Mặc định")
        scenarios = {
            scen_id: {
                "label": scen_label,
                "doors": {did: "closed" for did in norm_doors},
            }
        }

    return {
        "id": world_id,
        "name": name,
        "format": "rp-engine-world-v0.6",
        "default_genre": str(world_data.get("default_genre") or "slice_of_life"),
        "clock_seconds": int(world_data.get("clock_seconds", 64800)),
        "player": dict(world_data.get("player") or {"id": "user", "name": "Bạn"}),
        "locations": norm_locations,
        "edges": norm_edges,
        "doors": norm_doors,
        "scenarios": scenarios,
        "items": deepcopy(world_data.get("items") or {}),
        "positions": norm_positions,
        "actors": norm_actors,
        "relationships": norm_relationships,
        "world_truths": deepcopy(world_data.get("world_truths") or {}),
        "initial_goals": deepcopy(world_data.get("initial_goals") or {}),
        "initial_beliefs": deepcopy(
            world_data.get("initial_beliefs") or {k: [] for k in norm_actors}
        ),
        "fact_catalog": deepcopy(world_data.get("fact_catalog") or {}),
        "initial_facts": deepcopy(world_data.get("initial_facts") or {}),
        "initial_memories": deepcopy(world_data.get("initial_memories") or {}),
        "assets": deepcopy(world_data.get("assets") or {}),
        "durations": {**_DEFAULT_DURATIONS, **(world_data.get("durations") or {})},
        "topics": deepcopy(world_data.get("topics") or {}),
        "schedule": deepcopy(world_data.get("schedule") or []),
        "reactions": deepcopy(world_data.get("reactions") or []),
    }


def save_custom_world(world_data: dict[str, Any]) -> dict[str, Any]:
    normalized = validate_and_normalize_world(world_data)
    target_dir = custom_worlds_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{normalized['id']}.json"
    tmp = target_dir / f".{normalized['id']}.json.tmp"
    tmp.write_text(json.dumps(normalized, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(target)
    clear_world_cache()
    return normalized


def delete_custom_world(world_id: str) -> None:
    if world_id in _BUILTIN_WORLDS:
        raise PermissionError("builtin_world_protected")
    if not _WORLD_ID_RE.fullmatch(world_id):
        raise ValueError("unknown_world")
    target = custom_worlds_dir() / f"{world_id}.json"
    if not target.is_file():
        raise FileNotFoundError("unknown_world")
    target.unlink()
    clear_world_cache()


def export_world_pack(world_id: str) -> dict[str, Any]:
    return deepcopy(load_world(world_id))


def import_world_or_card(raw: dict[str, Any]) -> dict[str, Any]:
    """Import native `rp-engine-world`, `world-v2`, or single `char-v2` JSON pack."""
    if not isinstance(raw, dict):
        raise TypeError("invalid_world_pack")

    # 1. Native world format
    if isinstance(raw.get("locations"), dict) and isinstance(raw.get("actors"), dict):
        return save_custom_world(raw)

    # 2. Group world-v2 format
    rooms_raw = raw.get("rooms") or raw.get("locations")
    chars_raw = raw.get("characters") or raw.get("npcs")
    if isinstance(rooms_raw, (dict, list)) and isinstance(chars_raw, (dict, list)):
        wid = _slugify(
            str(raw.get("world_id") or raw.get("id") or raw.get("title") or "custom_world"),
            "custom_world",
        )
        wname = str(raw.get("world_name") or raw.get("title") or raw.get("name") or wid)
        locs: dict[str, dict] = {}
        if isinstance(rooms_raw, list):
            for idx, r in enumerate(rooms_raw):
                rid = _slugify(str((r or {}).get("id") or f"room_{idx + 1}"), f"room_{idx + 1}")
                locs[rid] = {"name": str((r or {}).get("name") or rid)}
        else:
            locs = {str(k): {"name": str((v or {}).get("name") or k)} for k, v in rooms_raw.items()}
        first_loc = next(iter(locs))
        actors: dict[str, dict] = {}
        positions: dict[str, str] = {"user": first_loc}
        char_items = (
            chars_raw.items()
            if isinstance(chars_raw, dict)
            else [
                (
                    _slugify(
                        str((c or {}).get("id") or (c or {}).get("name") or f"npc_{i}"), f"npc_{i}"
                    ),
                    c,
                )
                for i, c in enumerate(chars_raw, 1)
            ]
        )
        for cid, c in char_items:
            cdict = c if isinstance(c, dict) else {}
            loc = str(cdict.get("location") or first_loc)
            if loc not in locs:
                loc = first_loc
            positions[str(cid)] = loc
            actors[str(cid)] = {
                "name": str(cdict.get("name") or cid),
                "voice": str(cdict.get("voice") or cdict.get("speech_style") or "Tự nhiên."),
                "pronouns": cdict.get("pronouns")
                or {"user": ["tôi", "bạn"], "default": ["tôi", "bạn"]},
                "boundaries": list(cdict.get("boundaries") or []),
                **(
                    {"personality": cdict["personality"]}
                    if isinstance(cdict.get("personality"), dict)
                    else {}
                ),
                **(
                    {"initial_goals": cdict["initial_goals"]}
                    if isinstance(cdict.get("initial_goals"), list)
                    else {}
                ),
            }
        edges = raw.get("edges") or [
            {"ends": [a, b]} for a, b in zip(list(locs)[:-1], list(locs)[1:], strict=False)
        ]
        return save_custom_world(
            {
                "id": wid,
                "name": wname,
                "default_genre": str(
                    raw.get("genre") or raw.get("default_genre") or "slice_of_life"
                ),
                "locations": locs,
                "edges": edges,
                "positions": positions,
                "actors": actors,
            }
        )

    # 3. Single char-v2 card format
    cname = str(raw.get("character_name") or raw.get("name") or "").strip()
    if cname:
        cid = _slugify(str(raw.get("id") or cname), "custom_npc")
        wid = _slugify(f"card_{cid}", "card_world")
        voice = str(
            raw.get("voice")
            or raw.get("speech_style")
            or raw.get("description")
            or "Thân thiện, tự nhiên."
        )
        boundaries = [str(b) for b in (raw.get("boundaries") or [])]
        goal_text = str(raw.get("goal") or "").strip()
        return save_custom_world(
            {
                "id": wid,
                "name": f"Thế giới của {cname}",
                "default_genre": str(raw.get("genre") or "slice_of_life"),
                "scenario_id": f"{wid}_intro",
                "scenario_label": f"Gặp {cname}",
                "locations": {
                    "common_room": {"name": "Phòng sinh hoạt chung"},
                    "quiet_corner": {"name": "Góc yên tĩnh"},
                },
                "edges": [{"ends": ["common_room", "quiet_corner"]}],
                "positions": {"user": "common_room", cid: "common_room"},
                "actors": {
                    cid: {
                        "name": cname,
                        "voice": voice[:240],
                        "pronouns": raw.get("pronouns")
                        or {"user": ["mình", "bạn"], "default": ["mình", "bạn"]},
                        "boundaries": boundaries,
                        **(
                            {"personality": raw["personality"]}
                            if isinstance(raw.get("personality"), dict)
                            else {}
                        ),
                        **(
                            {
                                "initial_goals": [
                                    {"id": f"g_{cid}_1", "text": goal_text, "status": "active"}
                                ]
                            }
                            if goal_text
                            else {}
                        ),
                    }
                },
            }
        )

    raise ValueError("invalid_world_pack")
