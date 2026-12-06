"""Multi-world & character pack loader + Creator Studio custom world persistence."""

from __future__ import annotations

import json
import os
import re
from copy import deepcopy
from functools import cache
from hashlib import sha256
from pathlib import Path
from typing import Any

import yaml
from pydantic import ConfigDict, Field, TypeAdapter, ValidationError

from .config import load_character_pack
from .contracts import Contract, EntityType, Key, NarrativeOpportunity, PackageVersion
from .entities import overlay_entities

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


class NativeWorldSource(Contract):
    model_config = ConfigDict(extra="allow", strict=True)

    id: str
    name: str
    locations: dict[Key, dict] = Field(min_length=1)
    actors: dict[Key, dict] = Field(min_length=1)
    positions: dict[Key, Key] = Field(default_factory=dict)
    doors: dict[Key, dict] = Field(default_factory=dict)
    edges: list[dict] = Field(default_factory=list)
    scenarios: dict[Key, dict] = Field(default_factory=dict)
    items: dict[Key, dict] = Field(default_factory=dict)
    clock_seconds: int = Field(default=64800, ge=0)


class WorldCompileError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _expand_native_packs(world: dict) -> None:
    configured = os.environ.get("RP_CHARACTER_PACKS_DIR", "").strip()
    bundled = Path(__file__).with_name("data") / "characters"
    roots = [Path(configured), bundled] if configured else [bundled]
    for actor_id, actor in world["actors"].items():
        if "character_pack" not in actor:
            continue
        name = actor["character_pack"]
        if not isinstance(name, str) or not _WORLD_ID_RE.fullmatch(name):
            raise WorldCompileError("invalid_character_pack")
        path = next(
            (
                candidate
                for root in roots
                if (candidate := (root / name).resolve()).parent == root.resolve()
                and candidate.is_dir()
            ),
            None,
        )
        if path is None:
            raise WorldCompileError("character_pack_not_found")
        try:
            merged = load_character_pack(path, complete=True)
        except (OSError, TypeError, ValueError, yaml.YAMLError):
            raise WorldCompileError("invalid_character_pack") from None
        # A world may override profile details for its own setting.
        for key, value in actor.items():
            if key == "character_pack":
                continue
            if isinstance(value, dict) and isinstance(merged.get(key), dict):
                merged[key] = {**merged[key], **value}
            elif value is not None:
                merged[key] = value
        world["actors"][actor_id] = merged


def compile_native_world(source: dict | str, *, source_format: str = "yaml") -> dict:
    """Validate and compile native data without importing third-party formats."""
    if isinstance(source, str):
        try:
            source = json.loads(source) if source_format == "json" else yaml.safe_load(source)
        except (ValueError, yaml.YAMLError):
            raise WorldCompileError("invalid_world_document") from None
    try:
        world = NativeWorldSource.model_validate(source).model_dump()
    except ValidationError:
        raise WorldCompileError("invalid_world_schema") from None
    _expand_native_packs(world)
    try:
        if set(world["positions"]) - ({"user"} | world["actors"].keys()):
            raise ValueError("unknown_position_actor")
        if (world.get("player") or {}).get("id", "user") != "user":
            raise ValueError("invalid_player")
        result = validate_and_normalize_world(world)
        for scenario in result["scenarios"].values():
            door_states = scenario.get("doors", scenario)
            if not isinstance(door_states, dict) or any(
                door not in result["doors"] or status not in {"open", "closed", "locked"}
                for door, status in door_states.items()
            ):
                raise ValueError("invalid_scenario_doors")
        for item in result["items"].values():
            if "location" in item and item["location"] not in result["locations"]:
                raise ValueError("unknown_item_location")
            if "unlocks" in item and item["unlocks"] not in result["doors"]:
                raise ValueError("unknown_item_door")
        if any(type(value) is not int or value < 0 for value in result["durations"].values()):
            raise ValueError("invalid_action_duration")
        # This also rejects cycles and non-JSON scalar types carried in YAML metadata.
        json.dumps(result, allow_nan=False)
    except (AttributeError, RecursionError, TypeError, ValueError):
        raise WorldCompileError("invalid_world_schema") from None
    return result


def custom_worlds_dir() -> Path:
    configured = os.environ.get("RP_CUSTOM_WORLDS_DIR", "").strip()
    return Path(configured) if configured else Path(".runtime/custom_worlds")


def published_worlds_dir() -> Path:
    configured = os.environ.get("RP_PUBLISHED_WORLDS_DIR", "").strip()
    return Path(configured) if configured else Path(".runtime/published_worlds")


@cache
def _load_json(path_str: str) -> dict:
    path = Path(path_str)
    text = path.read_text(encoding="utf-8")
    if path.suffix in {".yaml", ".yml"}:
        return compile_native_world(text)
    raw = json.loads(text)
    actors = raw.get("actors")
    if isinstance(actors, dict) and any(
        isinstance(cfg, dict) and cfg.get("character_pack") for cfg in actors.values()
    ):
        raw = deepcopy(raw)
        for npc_id, cfg in raw["actors"].items():
            if not isinstance(cfg, dict) or not cfg.get("character_pack"):
                continue
            pack = load_character_pack(str(cfg["character_pack"]))
            merged = deepcopy(pack)
            for key, val in cfg.items():
                if isinstance(val, dict) and isinstance(merged.get(key), dict):
                    merged[key] = {**merged[key], **val}
                elif key != "character_pack" and val is not None:
                    merged[key] = val
            merged.setdefault("name", npc_id)
            raw["actors"][npc_id] = merged
    return raw


def _world_paths() -> list[Path]:
    data_dir = Path(__file__).with_name("data")
    paths: list[Path] = [data_dir / "house.json"]
    worlds_dir = data_dir / "worlds"
    if worlds_dir.is_dir():
        paths.extend(
            sorted(
                path for path in worlds_dir.iterdir() if path.suffix in {".json", ".yaml", ".yml"}
            )
        )
    extra_dir = os.environ.get("RP_WORLDS_DIR", "").strip()
    if extra_dir:
        extra_path = Path(extra_dir)
        if extra_path.is_dir():
            paths.extend(
                sorted(
                    path
                    for path in extra_path.iterdir()
                    if path.suffix in {".json", ".yaml", ".yml"}
                )
            )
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
    world = load_world(str(state.get("world_id") or "house"))
    return overlay_entities(world, state.get("entity_registry") or {})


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
    try:
        extensibility = TypeAdapter(dict[Key, list[EntityType]]).validate_python(
            world_data.get("extensibility") or {}, strict=True
        )
        opportunities = TypeAdapter(list[NarrativeOpportunity]).validate_python(
            world_data.get("narrative_opportunities") or [], strict=True
        )
    except ValidationError as exc:
        raise ValueError("invalid_world_pack") from exc
    if (
        not set(extensibility) <= loc_ids
        or len(opportunities) > 64
        or len({item.id for item in opportunities}) != len(opportunities)
        or any(item.location not in loc_ids for item in opportunities)
    ):
        raise ValueError("invalid_world_pack")
    norm_locations = {
        str(lid): {**deepcopy(cfg or {}), "name": str((cfg or {}).get("name") or lid)}
        for lid, cfg in locations.items()
    }
    raw_doors = world_data.get("doors") or {}
    norm_doors = {
        str(did): {**deepcopy(cfg or {}), "name": str((cfg or {}).get("name") or did)}
        for did, cfg in raw_doors.items()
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
            **deepcopy(
                {
                    key: cfg[key]
                    for key in (
                        "character_id",
                        "aliases",
                        "soul",
                        "voice_examples",
                        "skills",
                        "boundary_thresholds",
                        "default_dynamic_state",
                    )
                    if key in cfg
                }
            ),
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
                {"avatar_url": str(cfg["avatar_url"]).strip()}
                if isinstance(cfg.get("avatar_url"), str) and cfg["avatar_url"].strip()
                else {}
            ),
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
        **{
            key: deepcopy(world_data[key])
            for key in (
                "scenario_labels", "initial_activities", "world_lore", "lorebook", "activities",
                "reserved_entity_names",
            )
            if key in world_data
        },
        "extensibility": extensibility,
        "narrative_opportunities": [item.model_dump() for item in opportunities],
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


def save_custom_world(world_data: dict[str, Any], *, compiled: bool = False) -> dict[str, Any]:
    normalized = world_data if compiled else validate_and_normalize_world(world_data)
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


_PRIVATE_PACK_FIELDS = frozenset({
    "session", "session_id", "sessions", "snapshots", "branches", "branch_id", "transcript",
    "entity_registry", "messages", "memory", "memories", "initial_memories", "private_memory",
    "private_memories", "memory_summaries", "acc_runtime", "credentials", "credential",
    "api_key", "api_keys", "token", "access_token", "authorization", "secret", "secrets",
    "debug", "trace", "debug_trace", "last_generation", "active_generation", "package_manifest",
})
_PACKAGE_ID_MAPS = frozenset({
    "locations", "actors", "doors", "positions", "items", "relationships", "scenarios",
    "scenario_labels", "fact_catalog", "world_truths", "topics", "initial_facts",
    "initial_goals", "initial_beliefs", "initial_activities", "extensibility", "portraits",
})


def _static_package_data(value: Any, *, id_map: bool = False) -> Any:
    if isinstance(value, dict):
        return {
            key: _static_package_data(item, id_map=key in _PACKAGE_ID_MAPS and not id_map)
            for key, item in value.items()
            if id_map or key.casefold().replace("-", "_") not in _PRIVATE_PACK_FIELDS
        }
    if isinstance(value, list):
        return [_static_package_data(item) for item in value]
    return value


def export_world_pack(world_id: str, version: str = "1.0.0") -> dict[str, Any]:
    TypeAdapter(PackageVersion).validate_python(version)
    world = _static_package_data(load_world(world_id))
    from .assets import list_assets

    asset_refs = [
        {"id": a["id"], "type": a["type"], "entity_id": a["entity_id"], "uri": a["uri"]}
        for a in list_assets(world_id=world_id)
        if a.get("visibility_policy") in {"character_public_appearance", "scene_public", "public"}
    ]
    world["package_manifest"] = {
        "schema_version": 1,
        "format": "rp-engine-world-package-v1",
        "id": str(world.get("id") or world_id),
        "name": str(world.get("name") or world_id),
        "version": version,
        "tags": [str(world.get("default_genre") or "slice_of_life"), "vi-VN"],
        "plugins_recommended": list(world.get("recommended_plugins") or []),
        "asset_refs": asset_refs,
    }
    encoded = json.dumps(world, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    world["package_manifest"]["content_hash"] = sha256(encoded.encode("utf-8")).hexdigest()
    return world


def _starter_templates() -> list[dict[str, Any]]:
    house = deepcopy(load_world("house"))
    cafe = deepcopy(load_world("cafe_rain"))
    lantern_rpg = {
        "id": "lantern_inn_rpg",
        "name": "Quán trọ Đèn Lồng (RPG)",
        "default_genre": "fantasy",
        "recommended_plugins": [
            "progression",
            "skills",
            "quests",
            "achievements",
            "economy",
            "crafting",
            "factions",
        ],
        "locations": {
            "hall": {"name": "Đại sảnh quán trọ"},
            "courtyard": {"name": "Sân sau giếng cổ"},
            "archive": {"name": "Gác xép bản đồ"},
        },
        "edges": [
            {"ends": ["hall", "courtyard"]},
            {"ends": ["hall", "archive"], "door_id": "archive_door"},
        ],
        "doors": {"archive_door": {"name": "Cửa gác xép"}},
        "scenarios": {
            "evening_arrival": {
                "label": "Đêm trăng ở quán trọ",
                "doors": {"archive_door": "closed"},
            }
        },
        "items": {
            "lantern_oil": {"name": "Bình dầu đèn cổ", "location": "courtyard"},
            "guild_seal": {"name": "Ấn tín hội lữ hành", "location": "archive"},
        },
        "positions": {"user": "hall", "linh_chi": "hall", "bao": "courtyard"},
        "actors": {
            "linh_chi": {
                "name": "Linh Chi",
                "voice": "Nhanh nhẹn, hiểu chuyện lữ hành và luôn giữ sổ ghi chép.",
                "pronouns": {"user": ["muội", "huynh"], "default": ["tôi", "bạn"]},
                "personality": {
                    "autonomy": 0.70,
                    "agreeableness": 0.75,
                    "empathy": 0.80,
                    "curiosity": 0.85,
                    "patience": 0.70,
                    "talkativeness": 0.80,
                    "emotional_regulation": 0.75,
                },
                "boundaries": ["Không cho người lạ vào gác xép nếu chưa tin cậy"],
            },
            "bao": {
                "name": "Bảo",
                "voice": "Ít nói, cẩn trọng và chuyên rèn phụ kiện đồng.",
                "pronouns": {"user": ["tôi", "cậu"], "default": ["tôi", "bạn"]},
                "personality": {
                    "autonomy": 0.85,
                    "agreeableness": 0.45,
                    "empathy": 0.50,
                    "curiosity": 0.40,
                    "patience": 0.90,
                    "talkativeness": 0.35,
                    "emotional_regulation": 0.85,
                },
                "boundaries": ["Không tiết lộ đơn đặt hàng của khách hội"],
            },
        },
        "relationships": {
            "linh_chi": {"anger": 0.05, "trust": 0.70, "concern": 0.25, "curiosity": 0.80},
            "bao": {"anger": 0.10, "trust": 0.55, "concern": 0.15, "curiosity": 0.40},
        },
    }
    return [
        {
            "package_id": "house_slice_of_life",
            "title": "Ngôi nhà chung · Đời thường mẫu",
            "author": "RP Engine Core",
            "description": "Thế giới 3 nhân vật Alice/Bella/Celine chuẩn cân bằng cảm xúc & ACL.",
            "tags": ["slice_of_life", "group-chat"],
            "plugins_recommended": [],
            "world": {
                **house,
                "id": "house_template",
                "name": "Ngôi nhà chung (Bản sao)",
            },
        },
        {
            "package_id": "cafe_mystery",
            "title": "Quán cà phê Mưa · Bí ẩn",
            "author": "RP Engine Core",
            "description": "Bối cảnh tin đồn sang quán và chìa khóa kho bí mật.",
            "tags": ["mystery", "drama"],
            "plugins_recommended": ["quests", "achievements"],
            "world": {
                **cafe,
                "id": "cafe_template",
                "name": "Quán cà phê Mưa (Bản sao)",
            },
        },
        {
            "package_id": "lantern_inn_rpg",
            "title": "Quán trọ Đèn Lồng · Phiêu lưu RPG",
            "author": "RP Engine Core",
            "description": "Mẫu thế giới phiêu lưu tích hợp Quest, Skill Tree, Chế tác & Danh tiếng.",
            "tags": ["fantasy", "rpg", "plugins"],
            "plugins_recommended": lantern_rpg["recommended_plugins"],
            "world": lantern_rpg,
        },
    ]


def publish_world_package(
    world_id: str,
    *,
    author: str = "Tác giả nội bộ",
    description: str = "",
    tags: list[str] | None = None,
    version: str = "1.0.0",
    reviewed_hash: str | None = None,
) -> dict[str, Any]:
    """Publish a sanitized static world package without private session/memory/credential data."""
    if not _WORLD_ID_RE.fullmatch(world_id):
        raise ValueError("unknown_world")
    pkg = export_world_pack(world_id, version)
    manifest = pkg["package_manifest"]
    content_hash = manifest["content_hash"]
    if reviewed_hash is not None and reviewed_hash != content_hash:
        raise FileExistsError("package_review_stale")
    package_id = f"pub_{world_id}" if version == "1.0.0" else f"pub_{world_id}--v{version}"
    entry = {
        "package_id": package_id,
        "version": version,
        "content_hash": content_hash,
        "title": str(pkg.get("name") or world_id),
        "author": str(author or "Tác giả nội bộ").strip()[:80],
        "description": str(description or f"Gói thế giới {pkg.get('name', world_id)}").strip()[
            :280
        ],
        "tags": [str(t).strip() for t in tags if str(t).strip()][:8] if tags else manifest["tags"],
        "plugins_recommended": manifest.get("plugins_recommended") or [],
        "published": True,
        "world": pkg,
    }
    pdir = published_worlds_dir()
    pdir.mkdir(parents=True, exist_ok=True)
    target = pdir / f"{entry['package_id']}.package.json"
    if target.is_file():
        saved = json.loads(target.read_text(encoding="utf-8"))
        if saved != entry:
            raise FileExistsError("package_version_exists")
    else:
        temporary = target.with_suffix(".tmp")
        temporary.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(target)
    return {k: v for k, v in entry.items() if k != "world"}


def list_community_worlds() -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for tpl in _starter_templates():
        w = tpl["world"]
        items.append(
            {
                "package_id": tpl["package_id"],
                "title": tpl["title"],
                "author": tpl["author"],
                "description": tpl["description"],
                "tags": tpl["tags"],
                "plugins_recommended": tpl["plugins_recommended"],
                "published": False,
                "actor_count": len(w.get("actors") or {}),
                "location_count": len(w.get("locations") or {}),
            }
        )
    pdir = published_worlds_dir()
    if pdir.is_dir():
        for file in sorted(pdir.glob("*.package.json")):
            try:
                raw = json.loads(file.read_text(encoding="utf-8"))
                w = raw.get("world") or {}
                items.append(
                    {
                        "package_id": str(raw["package_id"]),
                        "title": str(raw.get("title") or raw["package_id"]),
                        "author": str(raw.get("author") or "Tác giả nội bộ"),
                        "description": str(raw.get("description") or ""),
                        "tags": list(raw.get("tags") or []),
                        "plugins_recommended": list(raw.get("plugins_recommended") or []),
                        "published": True,
                        "version": str(raw.get("version") or "1.0.0"),
                        "content_hash": raw.get("content_hash"),
                        "actor_count": len(w.get("actors") or {}),
                        "location_count": len(w.get("locations") or {}),
                    }
                )
            except (OSError, ValueError, KeyError, TypeError):
                pass
    return items


def install_community_world(package_id: str, *, custom_id: str | None = None) -> dict[str, Any]:
    pkg_world: dict[str, Any] | None = None
    for tpl in _starter_templates():
        if tpl["package_id"] == package_id:
            pkg_world = deepcopy(tpl["world"])
            break
    if pkg_world is None:
        pfile = published_worlds_dir() / f"{package_id}.package.json"
        if pfile.is_file():
            raw = json.loads(pfile.read_text(encoding="utf-8"))
            pkg_world = deepcopy(raw.get("world") or {})
    if pkg_world is None:
        raise ValueError("unknown_world")

    target_id = _slugify(
        str(custom_id or pkg_world.get("id") or package_id),
        f"pkg_{_slugify(package_id, 'world')}",
    )
    if target_id in _BUILTIN_WORLDS:
        target_id = f"{target_id}_custom"
    pkg_world["id"] = target_id
    return save_custom_world(pkg_world)


def _normalize_genre(value: object) -> str:
    from .knowledge import is_valid_genre

    candidate = str(value or "").strip()
    return candidate if is_valid_genre(candidate) else "slice_of_life"


def _extract_v2_actor(
    cid: str,
    card: dict[str, Any],
    *,
    cast_entry: dict[str, Any] | None = None,
    rel_edges: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], str | None]:
    meta = card.get("meta") if isinstance(card.get("meta"), dict) else {}
    core = card.get("core") if isinstance(card.get("core"), dict) else {}
    appearance = card.get("appearance") if isinstance(card.get("appearance"), dict) else {}
    cast = cast_entry if isinstance(cast_entry, dict) else {}

    name = (
        str(
            cast.get("name")
            or meta.get("name")
            or card.get("character_name")
            or card.get("name")
            or cid
        ).strip()
        or cid
    )

    try:
        age = max(1, int(meta.get("age") or card.get("age") or 24))
    except (TypeError, ValueError):
        age = 24

    raw_voice = card.get("voice")
    if isinstance(raw_voice, dict):
        modes = raw_voice.get("modes") if isinstance(raw_voice.get("modes"), dict) else {}
        in_person = modes.get("in_person") if isinstance(modes.get("in_person"), dict) else {}
        parts = [
            str(p).strip()
            for p in (
                raw_voice.get("tone"),
                raw_voice.get("dialect"),
                in_person.get("style"),
                core.get("one_liner"),
            )
            if isinstance(p, str) and p.strip()
        ]
        voice_text = " · ".join(parts) if parts else "Tự nhiên, rõ ràng."
    else:
        voice_text = str(
            raw_voice
            or card.get("speech_style")
            or card.get("description")
            or core.get("one_liner")
            or "Thân thiện, tự nhiên."
        ).strip()

    pronouns: dict[str, list[str]] = {"user": ["tôi", "bạn"], "default": ["tôi", "bạn"]}
    if isinstance(card.get("pronouns"), dict):
        for target_id, pair in card["pronouns"].items():
            if isinstance(pair, list) and len(pair) == 2:
                pronouns[str(target_id)] = [str(pair[0]), str(pair[1])]
    elif isinstance(raw_voice, dict) and isinstance(raw_voice.get("pronoun_defaults"), dict):
        pdefaults = raw_voice["pronoun_defaults"]
        pair_cfg = pdefaults.get("close_peer") or pdefaults.get("acquaintance")
        if isinstance(pair_cfg, dict) and pair_cfg.get("self") and pair_cfg.get("call"):
            pair = [str(pair_cfg["self"]), str(pair_cfg["call"])]
            pronouns = {"user": list(pair), "default": list(pair)}

    if isinstance(rel_edges, dict) and isinstance(rel_edges.get(cid), dict):
        for target_id, edge_cfg in rel_edges[cid].items():
            if not isinstance(edge_cfg, dict):
                continue
            default_edge = (
                edge_cfg.get("default") if isinstance(edge_cfg.get("default"), dict) else edge_cfg
            )
            if (
                isinstance(default_edge, dict)
                and default_edge.get("self")
                and default_edge.get("call")
            ):
                pair = [str(default_edge["self"]), str(default_edge["call"])]
                pronouns[str(target_id)] = list(pair)
                if str(target_id) == "user":
                    pronouns["default"] = list(pair)

    raw_boundaries = (
        core.get("boundaries")
        if isinstance(core.get("boundaries"), list)
        else card.get("boundaries")
    )
    boundaries = [str(b).strip() for b in (raw_boundaries or []) if str(b).strip()]

    actor: dict[str, Any] = {
        "name": name,
        "age": age,
        "voice": voice_text[:240],
        "pronouns": pronouns,
        "boundaries": boundaries,
    }
    if isinstance(card.get("personality"), dict):
        actor["personality"] = card["personality"]
    if isinstance(card.get("initial_goals"), list):
        actor["initial_goals"] = card["initial_goals"]
    else:
        goal_text = str(cast.get("goal") or card.get("goal") or "").strip()
        if goal_text:
            actor["initial_goals"] = [{"id": f"g_{cid}_1", "text": goal_text, "status": "active"}]
    avatar_raw = cast.get("avatar_url") or card.get("avatar_url") or appearance.get("avatar_url")
    if isinstance(avatar_raw, str) and avatar_raw.strip():
        actor["avatar_url"] = avatar_raw.strip()

    start_loc = cast.get("start_location") or card.get("location")
    return actor, str(start_loc).strip() if isinstance(
        start_loc, str
    ) and start_loc.strip() else None


def import_world_or_card(raw: dict[str, Any]) -> dict[str, Any]:
    """Import native `rp-engine-world`, RP Lab `world-v2`, or `char-v2` JSON pack."""
    if not isinstance(raw, dict):
        raise TypeError("invalid_world_pack")

    # 1. Native world format
    if isinstance(raw.get("locations"), dict) and isinstance(raw.get("actors"), dict):
        return save_custom_world(raw)

    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}

    # 2. Group world-v2 format (both RP Lab full schema and simplified rooms/characters schema)
    rooms_raw = raw.get("rooms") or raw.get("locations")
    chars_raw = raw.get("characters") or raw.get("npcs")
    cast_raw = raw.get("cast")
    if isinstance(rooms_raw, (dict, list)) and (
        isinstance(chars_raw, (dict, list)) or isinstance(cast_raw, list)
    ):
        wid = _slugify(
            str(
                raw.get("world_id")
                or raw.get("id")
                or meta.get("id")
                or raw.get("title")
                or meta.get("name")
                or "custom_world"
            ),
            "custom_world",
        )
        wname = str(
            meta.get("name") or raw.get("world_name") or raw.get("title") or raw.get("name") or wid
        )
        locs: dict[str, dict] = {}
        parent_edges: list[dict[str, Any]] = []
        if isinstance(rooms_raw, list):
            for idx, r in enumerate(rooms_raw):
                rdict = r if isinstance(r, dict) else {}
                rid = _slugify(str(rdict.get("id") or f"room_{idx + 1}"), f"room_{idx + 1}")
                locs[rid] = {"name": str(rdict.get("name") or rid)}
        else:
            for k, v in rooms_raw.items():
                vdict = v if isinstance(v, dict) else {}
                locs[str(k)] = {"name": str(vdict.get("name") or k)}
            for k, v in rooms_raw.items():
                vdict = v if isinstance(v, dict) else {}
                parent = vdict.get("parent")
                if isinstance(parent, str) and parent in locs and parent != str(k):
                    parent_edges.append({"ends": [parent, str(k)]})
        if not locs:
            raise ValueError("invalid_world_pack")

        first_loc = next(iter(locs))
        rel_edges = (
            raw["relationships"].get("edges")
            if isinstance(raw.get("relationships"), dict)
            else None
        )
        char_map: dict[str, dict[str, Any]] = {}
        if isinstance(chars_raw, dict):
            char_map = {str(k): (v if isinstance(v, dict) else {}) for k, v in chars_raw.items()}
        elif isinstance(chars_raw, list):
            for i, c in enumerate(chars_raw, 1):
                cdict = c if isinstance(c, dict) else {}
                cmeta = cdict.get("meta") if isinstance(cdict.get("meta"), dict) else {}
                cid = _slugify(
                    str(cdict.get("id") or cmeta.get("name") or cdict.get("name") or f"npc_{i}"),
                    f"npc_{i}",
                )
                char_map[cid] = cdict

        cast_by_id: dict[str, dict[str, Any]] = {}
        if isinstance(cast_raw, list):
            for i, c in enumerate(cast_raw, 1):
                cdict = c if isinstance(c, dict) else {}
                cid = _slugify(
                    str(
                        cdict.get("id")
                        or cdict.get("character_id")
                        or cdict.get("name")
                        or f"npc_{i}"
                    ),
                    f"npc_{i}",
                )
                cast_by_id[cid] = cdict
                if isinstance(cdict.get("character"), dict):
                    char_map.setdefault(cid, cdict["character"])

        actor_ids = list(dict.fromkeys([*cast_by_id.keys(), *char_map.keys()]))
        if not actor_ids:
            raise ValueError("invalid_world_pack")

        actors: dict[str, dict[str, Any]] = {}
        positions: dict[str, str] = {"user": first_loc}
        for cid in actor_ids:
            card = char_map.get(cid, {})
            cast_entry = cast_by_id.get(cid)
            actor, start_loc = _extract_v2_actor(
                cid, card, cast_entry=cast_entry, rel_edges=rel_edges
            )
            loc = start_loc if start_loc in locs else first_loc
            positions[cid] = loc
            actors[cid] = actor

        edges = (
            raw.get("edges")
            or parent_edges
            or [{"ends": [a, b]} for a, b in zip(list(locs)[:-1], list(locs)[1:], strict=False)]
        )

        clock_seconds = 64800
        if isinstance(raw.get("clock"), dict) and isinstance(raw["clock"].get("start"), dict):
            st = raw["clock"]["start"]
            try:
                clock_seconds = (int(st.get("hour", 18)) % 24) * 3600 + (
                    int(st.get("minute", 0)) % 60
                ) * 60
            except (TypeError, ValueError):
                clock_seconds = 64800

        fact_catalog: dict[str, dict[str, Any]] = {}
        initial_facts: dict[str, list[str]] = {}
        if isinstance(raw.get("initial_facts"), list):
            all_witnesses = ["user", *actors.keys()]
            for idx, item in enumerate(raw["initial_facts"], 1):
                if not isinstance(item, dict) or not str(item.get("text") or "").strip():
                    continue
                fid = _slugify(str(item.get("id") or f"fact_{idx}"), f"fact_{idx}")
                fact_catalog[fid] = {
                    "text": str(item["text"]).strip(),
                    "truth_status": "confirmed",
                }
                known_by = item.get("known_by")
                if not isinstance(known_by, list) or "all" in known_by:
                    initial_facts[fid] = list(all_witnesses)
                else:
                    valid_w = [str(w) for w in known_by if str(w) == "user" or str(w) in actors]
                    if valid_w:
                        initial_facts[fid] = valid_w

        return save_custom_world(
            {
                "id": wid,
                "name": wname,
                "default_genre": _normalize_genre(
                    meta.get("genre") or raw.get("genre") or raw.get("default_genre")
                ),
                "clock_seconds": clock_seconds,
                "locations": locs,
                "edges": edges,
                "positions": positions,
                "actors": actors,
                **({"fact_catalog": fact_catalog} if fact_catalog else {}),
                **({"initial_facts": initial_facts} if initial_facts else {}),
            }
        )

    # 3. Single char-v2 card format (both RP Lab `meta` schema and simplified flat card)
    if raw.get("format") == "char-v2" and meta.get("fictional") is False:
        raise ValueError("invalid_world_pack")
    cname = str(raw.get("character_name") or raw.get("name") or meta.get("name") or "").strip()
    if cname:
        cid = _slugify(str(raw.get("id") or cname), "custom_npc")
        wid = _slugify(f"card_{cid}", "card_world")
        actor, _ = _extract_v2_actor(cid, raw)
        return save_custom_world(
            {
                "id": wid,
                "name": f"Thế giới của {actor['name']}",
                "default_genre": _normalize_genre(raw.get("genre") or meta.get("genre")),
                "scenario_id": f"{wid}_intro",
                "scenario_label": f"Gặp {actor['name']}",
                "locations": {
                    "common_room": {"name": "Phòng sinh hoạt chung"},
                    "quiet_corner": {"name": "Góc yên tĩnh"},
                },
                "edges": [{"ends": ["common_room", "quiet_corner"]}],
                "positions": {"user": "common_room", cid: "common_room"},
                "actors": {cid: actor},
            }
        )

    raise ValueError("invalid_world_pack")
