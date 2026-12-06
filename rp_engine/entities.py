"""Validate player-grounded entity proposals and overlay branch-local world data."""

from copy import deepcopy
from hashlib import sha256
from unicodedata import category

from pydantic import ValidationError

from .contracts import EntityProposal
from .decision import check_world_truth_contradiction
from .memory import fold_vi

MAX_ENTITIES = 32
MAX_REQUESTS = 3


class EntityProposalError(ValueError):
    pass


def allows_discovery(world: dict, location: str, entity_type: str) -> bool:
    rules = world.get("extensibility") or {}
    if not isinstance(rules, dict):
        return False
    allowed = rules.get(location)
    return isinstance(allowed, list) and entity_type in allowed


def overlay_entities(world: dict, registry: dict) -> dict:
    if not registry:
        return world
    result = {
        **world,
        "locations": dict(world["locations"]),
        "edges": list(world["edges"]),
        "actors": dict(world["actors"]),
        "items": dict(world.get("items") or {}),
    }
    for entity_id, entity in registry.items():
        name = entity["name"]
        match entity["entity_type"]:
            case "location":
                result["locations"][entity_id] = {"name": name}
                result["edges"].extend(
                    {"ends": [anchor, entity_id]} for anchor in entity["connected_to"]
                )
            case "object":
                result["items"][entity_id] = {"name": name, "location": entity["parent"]}
            case "character":
                result["actors"][entity_id] = {
                    "name": name,
                    "voice": "Nói tự nhiên, ngắn gọn và chỉ dựa trên điều đã chứng kiến.",
                    "pronouns": {"default": ["tôi", "bạn"]},
                    "personality": {"autonomy": 0.7, "talkativeness": 0.4},
                    "accepts_invites": False,
                    "boundaries": [],
                }
    return result


def discovery_request(
    world: dict, state: dict, event_id: str, name: object, entity_type: object, location: str
) -> dict | None:
    if (
        not isinstance(entity_type, str)
        or entity_type not in {"location", "object", "character"}
        or not allows_discovery(world, location, entity_type)
        or not isinstance(name, str)
        or not 1 <= len(name) <= 80
        or not any(char.isalpha() for char in name)
        or any(category(char)[0] not in {"L", "M", "N"} and char not in " -'’" for char in name)
        or len(state.get("entity_registry") or {}) >= MAX_ENTITIES
    ):
        return None
    return {"request_id": event_id, "name": name, "entity_type": entity_type, "parent": location}


def validate_entities(world: dict, state: dict, requests: list[dict], raw: object) -> dict:
    if not isinstance(raw, list) or len(raw) > MAX_REQUESTS:
        raise EntityProposalError("invalid_entity_proposal")
    if not raw:
        return {}
    allowed = {request["request_id"]: request for request in requests}
    occupied = {fold_vi(world["player"][key]) for key in ("id", "name")}
    for section in ("locations", "actors", "items", "doors", "fact_catalog", "world_truths"):
        for entity_id, entity in (world.get(section) or {}).items():
            occupied.add(fold_vi(entity_id))
            if isinstance(entity, dict):
                occupied.update(
                    fold_vi(name)
                    for name in (entity.get("name"), *(entity.get("aliases") or []))
                    if isinstance(name, str)
                )
    occupied.update(
        fold_vi(name) for name in (world.get("reserved_entity_names") or []) if isinstance(name, str)
    )
    additions = {}
    for item in raw:
        try:
            proposal = EntityProposal.model_validate(item)
        except ValidationError as exc:
            raise EntityProposalError("invalid_entity_proposal") from exc
        request = allowed.pop(proposal.request_id, None)
        name = fold_vi(proposal.name)
        if (
            request is None
            or name != fold_vi(request["name"])
            or proposal.entity_type != request["entity_type"]
            or proposal.parent != request["parent"]
            or not allows_discovery(world, proposal.parent, proposal.entity_type)
        ):
            raise EntityProposalError("unapproved_entity_request")
        # Only the player's actual origin is authorized. Extra links could bypass doors or lore.
        links = [proposal.parent] if proposal.entity_type == "location" else []
        if proposal.parent not in world["locations"] or proposal.connected_to != links:
            raise EntityProposalError("invalid_entity_links")
        entity_id = f"entity_{sha256(name.encode('utf-8')).hexdigest()[:16]}"
        if name in occupied or fold_vi(entity_id) in occupied:
            raise EntityProposalError("entity_conflict")
        if check_world_truth_contradiction(world, proposal.name) or any(
            fold_vi(keyword) in name
            for truth in (world.get("world_truths") or {}).values()
            for keyword in truth.get("contradicts_keywords", [])
            if isinstance(keyword, str) and keyword.strip()
        ):
            raise EntityProposalError("entity_lore_conflict")
        occupied.update({name, fold_vi(entity_id)})
        additions[entity_id] = {**deepcopy(request), "connected_to": links}
    if len(state.get("entity_registry") or {}) + len(additions) > MAX_ENTITIES:
        raise EntityProposalError("entity_limit")
    return additions


def apply_entities(state: dict, entities: dict) -> None:
    if not entities:
        return
    state.setdefault("entity_registry", {}).update(entities)
    for entity_id, entity in entities.items():
        if entity["entity_type"] == "character":
            state["positions"][entity_id] = entity["parent"]
            state["relationships"][entity_id] = {
                "anger": 0.0, "trust": 0.5, "concern": 0.15, "curiosity": 0.45
            }
            state["knowledge"][entity_id] = {}
            state["open_questions"][entity_id] = {}
            state["beliefs"][entity_id] = []
            state["actor_status"][entity_id] = "awake"
        elif entity["entity_type"] == "object":
            state["item_locations"][entity_id] = entity["parent"]


def validate_imported_entities(world: dict, state: dict) -> None:
    """Reject fabricated registry entries before importing a branch snapshot."""
    if "entity_registry" not in state:
        return
    registry = state["entity_registry"]
    if not isinstance(registry, dict) or len(registry) > MAX_ENTITIES:
        raise EntityProposalError("invalid_entity_registry")
    accepted: dict = {}
    for entity_id, entity in registry.items():
        if not isinstance(entity, dict):
            raise EntityProposalError("invalid_entity_registry")
        current = overlay_entities(world, accepted)
        base = {"entity_registry": accepted}
        request_id, parent = entity.get("request_id"), entity.get("parent")
        if not isinstance(request_id, str) or not isinstance(parent, str):
            raise EntityProposalError("invalid_entity_registry")
        request = discovery_request(
            current, base, request_id, entity.get("name"), entity.get("entity_type"), parent
        )
        if request is None or validate_entities(current, base, [request], [entity]) != {entity_id: entity}:
            raise EntityProposalError("invalid_entity_registry")
        accepted[entity_id] = entity
    graph = overlay_entities(world, accepted)
    positions = state["positions"]
    if not isinstance(positions, dict) or any(
        not isinstance(location, str) or location not in graph["locations"]
        for location in positions.values()
    ):
        raise EntityProposalError("invalid_entity_location")
    if any(
        entity["entity_type"] == "character" and entity_id not in positions
        for entity_id, entity in accepted.items()
    ):
        raise EntityProposalError("invalid_entity_actor")
