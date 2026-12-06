"""Evolve durable character tendencies from committed actions and simulated time."""

from copy import deepcopy

from .lifecycle import SemanticEvent

_HABIT_SECONDS = 180
_TRAIT_SECONDS = 7200
_TRAIT_EPISODES = 20


def ensure_development(world: dict, state: dict) -> None:
    development = state.setdefault("character_development", {})
    for npc_id, actor in world["actors"].items():
        if npc_id in development:
            continue
        development[npc_id] = {
            "identity": {
                key: deepcopy(actor[key])
                for key in ("character_id", "name", "soul", "voice", "boundaries")
                if key in actor
            },
            "traits": deepcopy(actor.get("personality") or {}),
            "habits": {},
            "impulses": {},
            "observations": {},
            "next_trait_at": state["clock_seconds"] + _TRAIT_SECONDS,
        }


def developed_actor(world: dict, state: dict, npc_id: str) -> dict:
    actor = world["actors"][npc_id]
    traits = (state.get("character_development", {}).get(npc_id) or {}).get("traits")
    return {**actor, "personality": {**(actor.get("personality") or {}), **traits}} if traits else actor


def advance_development(world: dict, state: dict, events: tuple[SemanticEvent, ...]) -> None:
    """Only committed NPC actions count as practice. Relationships and beliefs keep their own reducers."""
    ensure_development(world, state)
    now = state["clock_seconds"]
    dialogue = {event.actor_id: event for event in events if event.kind == "npc_say"}
    for npc_id, actor in state["character_development"].items():
        emotions = state.get("emotions", {}).get(npc_id) or {}
        needs = state.get("needs", {}).get(npc_id) or {}
        actor["impulses"] = {
            "withdraw": round(max(emotions.get("anger", 0), needs.get("fatigue", 0)), 3),
            "engage": round(max(emotions.get("curiosity", 0), needs.get("social_need", 0)), 3),
        }
        event = dialogue.get(npc_id)
        if event is None:
            continue
        intent = event.payload["intent"]
        observation = actor["observations"].setdefault(intent, {"since": now, "episodes": 0})
        observation["episodes"] += 1
        episodes = observation["episodes"]
        if episodes >= 3 and now - observation["since"] >= _HABIT_SECONDS:
            actor["habits"][intent] = round(min(0.8, actor["habits"].get(intent, 0.0) + 0.05), 2)
        trait = {"ask": "curiosity", "reassure": "empathy", "listen": "patience"}.get(intent)
        if trait and episodes >= _TRAIT_EPISODES and now >= actor["next_trait_at"]:
            baseline = float((world["actors"][npc_id].get("personality") or {}).get(trait, 0.5))
            prior = float(actor["traits"].get(trait, baseline))
            actor["traits"][trait] = round(min(1.0, baseline + 0.10, prior + 0.01), 3)
            actor["next_trait_at"] = now + _TRAIT_SECONDS
            observation.update(since=now, episodes=0)
