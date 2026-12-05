"""Multi-world & character pack loader (built-in data packs + optional RP_WORLDS_DIR)."""

from __future__ import annotations

import json
import os
from functools import cache
from pathlib import Path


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
