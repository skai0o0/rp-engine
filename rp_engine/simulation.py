"""Rich Simulation Mechanics: Emotions, PAD, Mood, Needs, Relationship Graph & Belief Propagation (0 LLM calls)."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

from .config import load_engine_config, load_policy
from .memory import _fts_tokens, fold_vi

EMOTION_IDS: tuple[str, ...] = (
    "joy",
    "sadness",
    "anger",
    "fear",
    "anxiety",
    "disgust",
    "surprise",
    "shame",
    "guilt",
    "jealousy",
    "embarrassment",
    "disappointment",
    "frustration",
    "relief",
    "hope",
    "excitement",
    "loneliness",
    "boredom",
    "confusion",
    "concern",
    "affection",
    "satisfaction",
    "stress",
)

NEEDS_IDS: tuple[str, ...] = (
    "hunger",
    "thirst",
    "fatigue",
    "sleep_need",
    "social_need",
    "attention_need",
    "affection_need",
    "privacy_need",
    "safety_need",
    "comfort_need",
    "entertainment_need",
    "achievement_need",
    "autonomy_need",
    "curiosity_need",
    "hygiene_need",
)

SOURCE_RELIABILITY: dict[str, float] = {
    "observed": 0.95,
    "heard_direct": 0.80,
    "trusted_relayed": 0.75,
    "stranger_relayed": 0.45,
    "rumor": 0.25,
    "inferred": 0.35,
}

# Illustrative house NPC-NPC directional trust baseline from docs/07 §11.
_DEFAULT_NPC_TRUST: dict[tuple[str, str], float] = {
    ("alice", "bella"): 0.90,
    ("alice", "celine"): 0.80,
    ("bella", "alice"): 0.85,
    ("bella", "celine"): 0.75,
    ("celine", "alice"): 0.80,
    ("celine", "bella"): 0.85,
}


def compute_pad(emotions: dict[str, float]) -> dict[str, float]:
    """Derive composite PAD state (pleasure[-1..1], arousal[0..1], dominance[-1..1]) from emotions."""
    pos = (
        float(emotions.get("joy", 0.1))
        + float(emotions.get("relief", 0.1))
        + float(emotions.get("hope", 0.1))
        + float(emotions.get("affection", 0.1))
        + float(emotions.get("satisfaction", 0.1))
    ) / 5.0
    neg = (
        float(emotions.get("anger", 0.0))
        + float(emotions.get("sadness", 0.0))
        + float(emotions.get("fear", 0.0))
        + float(emotions.get("disgust", 0.0))
        + float(emotions.get("shame", 0.0))
        + float(emotions.get("guilt", 0.0))
        + float(emotions.get("frustration", 0.0))
        + float(emotions.get("stress", 0.0))
    ) / 8.0
    pleasure = round(max(-1.0, min(1.0, (pos - neg) * 1.4)), 4)

    arousal_raw = (
        float(emotions.get("anger", 0.0))
        + float(emotions.get("fear", 0.0))
        + float(emotions.get("anxiety", 0.0))
        + float(emotions.get("surprise", 0.0))
        + float(emotions.get("excitement", 0.0))
        + float(emotions.get("stress", 0.0))
    ) / 6.0
    arousal = round(max(0.0, min(1.0, arousal_raw * 1.5)), 4)

    dom_raw = (
        float(emotions.get("satisfaction", 0.1))
        + 0.6 * float(emotions.get("anger", 0.0))
        - float(emotions.get("fear", 0.0))
        - float(emotions.get("shame", 0.0))
        - float(emotions.get("guilt", 0.0))
        - 0.7 * float(emotions.get("anxiety", 0.0))
    )
    dominance = round(max(-1.0, min(1.0, dom_raw)), 4)
    return {"pleasure": pleasure, "arousal": arousal, "dominance": dominance}


def _default_edge(trust: float = 0.60, affinity: float = 0.25) -> dict[str, Any]:
    return {
        "trust": round(trust, 2),
        "affinity": round(affinity, 2),
        "respect": 0.55,
        "familiarity": 0.60,
        "attachment": 0.25,
        "intimacy": 0.20,
        "comfort": round(max(0.1, trust * 0.8), 2),
        "admiration": 0.25,
        "romantic_interest": 0.0,
        "rivalry": 0.0,
        "resentment": 0.0,
        "suspicion": 0.0,
        "fear": 0.0,
        "dependency": 0.0,
        "tension": 0.0,
        "perceived_status_gap": 0.0,
        "interaction_count": 0,
    }


def ensure_simulation_state(world: dict[str, Any], state: dict[str, Any]) -> None:
    """Idempotently hydrate rich V1 simulation structures without breaking legacy snapshots."""
    actors = world.get("actors") or {}
    user_id = str((world.get("player") or {}).get("id") or "user")
    cfg = load_engine_config()
    baseline = float((cfg.get("simulation") or {}).get("emotion_baseline", 0.10))

    emotions_map = state.setdefault("emotions", {})
    mood_map = state.setdefault("mood", {})
    needs_map = state.setdefault("needs", {})
    rels = state.get("relationships") or {}
    graph = state.setdefault("relationship_graph", {})
    state.setdefault("speaker_cooldowns", {})
    state.setdefault("plot_threads", [])

    for npc_id, actor_cfg in actors.items():
        rel = rels.get(npc_id) or {}
        dyn = actor_cfg.get("default_dynamic_state") or {}
        if npc_id not in emotions_map or not isinstance(emotions_map[npc_id], dict):
            emo = {eid: baseline for eid in EMOTION_IDS}
            for k in ("anger", "concern", "curiosity"):
                if k in rel:
                    emo[k] = round(float(rel[k]), 3)
            for k, val in dyn.items():
                if k in emo:
                    emo[k] = round(float(val), 3)
            emotions_map[npc_id] = emo
        if npc_id not in mood_map or not isinstance(mood_map[npc_id], dict):
            mood_map[npc_id] = compute_pad(emotions_map[npc_id])
        if npc_id not in needs_map or not isinstance(needs_map[npc_id], dict):
            needs = {nid: 0.15 for nid in NEEDS_IDS}
            if "social_need" in dyn:
                needs["social_need"] = round(float(dyn["social_need"]), 3)
            needs_map[npc_id] = needs

        # Ensure directional edges from this NPC to user and other NPCs.
        user_key = f"{npc_id}->{user_id}"
        if user_key not in graph:
            graph[user_key] = _default_edge(
                trust=round(float(rel.get("trust", 0.5)), 2),
                affinity=0.25 if float(rel.get("anger", 0.0)) < 0.4 else -0.15,
            )
        for other_id in actors:
            if other_id == npc_id:
                continue
            key = f"{npc_id}->{other_id}"
            if key not in graph:
                preset_trust = _DEFAULT_NPC_TRUST.get((npc_id, other_id), 0.70)
                graph[key] = _default_edge(trust=preset_trust, affinity=0.45)

    for edge_id, raw_edge in (world.get("initial_relationship_graph") or {}).items():
        if edge_id not in graph and isinstance(raw_edge, dict):
            graph[edge_id] = {**_default_edge(), **deepcopy(raw_edge)}


def apply_emotion_decay(
    world: dict[str, Any],
    state: dict[str, Any],
    elapsed_seconds: int,
    *,
    half_life_seconds: float | None = None,
    baseline: float | None = None,
) -> None:
    """Apply exact §6.3 exponential half-life decay on `state['emotions']` & drift Mood (0 LLM calls)."""
    ensure_simulation_state(world, state)
    if elapsed_seconds <= 0:
        return
    cfg = load_engine_config().get("simulation") or {}
    h = float(
        half_life_seconds
        if half_life_seconds is not None
        else cfg.get("emotion_half_life_seconds", 1800)
    )
    base = float(baseline if baseline is not None else cfg.get("emotion_baseline", 0.10))
    alpha = float(cfg.get("mood_drift_alpha", 0.10))
    if h <= 0:
        return

    factor = math.pow(2.0, -elapsed_seconds / h)
    emotions_map = state["emotions"]
    mood_map = state["mood"]
    for npc_id, emo in emotions_map.items():
        if not isinstance(emo, dict):
            continue
        for key, e0 in list(emo.items()):
            decayed = base + (float(e0) - base) * factor
            emo[key] = round(max(0.0, min(1.0, decayed)), 4)
        pad = compute_pad(emo)
        prev_mood = mood_map.get(npc_id) or pad
        mood_map[npc_id] = {
            axis: round(
                max(
                    -1.0 if axis != "arousal" else 0.0,
                    min(
                        1.0,
                        float(prev_mood.get(axis, 0.0))
                        + alpha * (pad[axis] - float(prev_mood.get(axis, 0.0))),
                    ),
                ),
                4,
            )
            for axis in ("pleasure", "arousal", "dominance")
        }


def advance_needs(
    state: dict[str, Any],
    elapsed_seconds: int,
    *,
    satisfied_by_actor: dict[str, dict[str, float]] | None = None,
) -> None:
    """Apply exact §7 equation `N' = clamp(N + r*dt - S, 0, 1)` over elapsed simulation hours."""
    needs_map = state.get("needs") or {}
    if not needs_map:
        return
    rates = (load_engine_config().get("simulation") or {}).get("needs_rates_per_hour") or {
        "hunger": 0.08,
        "thirst": 0.12,
        "fatigue": 0.06,
        "sleep_need": 0.05,
        "social_need": 0.04,
        "entertainment_need": 0.03,
    }
    dt_hours = max(0.0, float(elapsed_seconds)) / 3600.0
    sat_map = satisfied_by_actor or {}
    for npc_id, needs in needs_map.items():
        if not isinstance(needs, dict):
            continue
        sat = sat_map.get(npc_id) or {}
        for need_id, val in list(needs.items()):
            rate = float(rates.get(need_id, 0.0))
            relief = float(sat.get(need_id, 0.0))
            updated = float(val) + rate * dt_hours - relief
            needs[need_id] = round(max(0.0, min(1.0, updated)), 4)


def apply_relationship_delta(edge: dict[str, Any], metric: str, raw_delta: float) -> float:
    """Enforce exact §12 asymmetric relationship gain/loss caps from `policies/decision_rules.yaml`."""
    caps = (load_policy("decision_rules").get("relationship_caps") or {}).get(metric)
    if caps:
        min_val = float(caps.get("min", 0.0))
        max_val = float(caps.get("max", 1.0))
        max_gain = float(caps.get("max_gain", 0.05))
        max_loss = float(caps.get("max_loss", 0.15))
    else:
        min_val, max_val, max_gain, max_loss = 0.0, 1.0, 0.05, 0.15

    clamped_delta = min(max_gain, max(-max_loss, float(raw_delta)))
    old_val = float(edge.get(metric, 0.5 if min_val == 0.0 else 0.0))
    new_val = round(max(min_val, min(max_val, old_val + clamped_delta)), 3)
    actual = round(new_val - old_val, 3)
    edge[metric] = new_val
    return actual


def update_belief_confidence(
    current_b: float | None,
    signal_s: float,
    reliability_r: float,
    *,
    alpha: float = 0.50,
) -> float:
    """Apply §30 belief update formula: `B' = B + alpha * r * (s - B)`."""
    base = 0.5 if current_b is None else float(current_b)
    s = max(0.0, min(1.0, float(signal_s)))
    r = max(0.0, min(1.0, float(reliability_r)))
    a = max(0.0, min(1.0, float(alpha)))
    updated = base + a * r * (s - base)
    return round(max(0.0, min(1.0, updated)), 4)


def propagate_npc_beliefs(
    world: dict[str, Any],
    state: dict[str, Any],
    *,
    speaker_id: str,
    audience_ids: list[str],
    step_id: str,
    text: str,
) -> list[dict[str, Any]]:
    """Propagate overheard unverified beliefs between co-located NPCs without corrupting truth/memories."""
    user_id = str((world.get("player") or {}).get("id") or "user")
    speaker_beliefs = (state.get("beliefs") or {}).get(speaker_id) or []
    if not speaker_beliefs:
        return []
    text_tokens = set(_fts_tokens(text)) | set(fold_vi(text).split())
    if len(text_tokens) < 2:
        return []

    graph = state.get("relationship_graph") or {}
    propagated: list[dict[str, Any]] = []
    for listener_id in audience_ids:
        if listener_id in (user_id, speaker_id) or listener_id not in world.get("actors", {}):
            continue
        edge = graph.get(f"{listener_id}->{speaker_id}") or {}
        speaker_trust = float(edge.get("trust", 0.65))
        rel_r = max(0.25, min(0.75, speaker_trust * SOURCE_RELIABILITY["trusted_relayed"]))
        listener_beliefs = state.setdefault("beliefs", {}).setdefault(listener_id, [])

        for belief in speaker_beliefs:
            prop = str(belief.get("proposition") or "").strip()
            if not prop:
                continue
            prop_tokens = set(_fts_tokens(prop)) | set(fold_vi(prop).split())
            if len(text_tokens & prop_tokens) < 2:
                continue
            chain = list(belief.get("source_chain") or [])
            if listener_id in chain:
                continue
            existing = next(
                (b for b in listener_beliefs if b["proposition"].casefold() == prop.casefold()),
                None,
            )
            sig = float(belief.get("confidence", 0.5))
            if existing is not None and step_id in (existing.get("evidence_ids") or []):
                continue
            new_conf = update_belief_confidence(
                existing["confidence"] if existing else None,
                sig,
                rel_r,
                alpha=0.50,
            )
            new_chain = list(dict.fromkeys([*chain, speaker_id]))
            if existing is not None:
                existing["confidence"] = new_conf
                existing["source"] = f"heard:{speaker_id}"
                existing["source_chain"] = new_chain
                existing.setdefault("evidence_ids", []).append(step_id)
                record = existing
            else:
                record = {
                    "id": f"b_t{state.get('turn', 0)}_{listener_id}_{len(listener_beliefs) + 1}",
                    "proposition": prop,
                    "confidence": new_conf,
                    "truth_status": "unverified",
                    "source": f"heard:{speaker_id}",
                    "source_chain": new_chain,
                    "evidence_ids": [step_id],
                    "acquisition_type": "heard",
                }
                listener_beliefs.append(record)
                if len(listener_beliefs) > 16:
                    del listener_beliefs[:-16]
            propagated.append({"listener_id": listener_id, "belief_id": record["id"]})
    return propagated
