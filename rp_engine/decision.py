"""Local Utility AI, Social Arbiter, Action Resolution, and Provenance Updates (0 LLM calls)."""

from __future__ import annotations

import math
import random
from unicodedata import normalize

from .config import load_policy
from .development import developed_actor
from .knowledge import resolve_permission
from .living import is_speaker_on_cooldown
from .memory import fold_vi
from .simulation import (
    SOURCE_RELIABILITY,
    apply_relationship_delta,
    compute_pad,
    ensure_simulation_state,
    update_belief_confidence,
)

_EMOTION_METRICS = frozenset(
    {
        "anger",
        "concern",
        "curiosity",
        "joy",
        "sadness",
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
        "affection",
        "satisfaction",
        "stress",
    }
)
_RELATIONSHIP_METRICS = frozenset(
    {
        "trust",
        "affinity",
        "respect",
        "familiarity",
        "attachment",
        "romantic_interest",
        "resentment",
        "tension",
    }
)


def compute_utility(
    actor_cfg: dict,
    scores: dict | None,
    *,
    directly_addressed: bool = True,
    address_level: str | None = None,
    open_questions_count: int,
    fatigue: float = 0.0,
    anger: float = 0.0,
    cooperative: bool = False,
) -> float:
    """Compute Utility AI score from weighted alignment criteria & policy soft penalties (07-QUANTITATIVE-BANK §35)."""
    weights = actor_cfg.get("decision_weights") or {}
    w_goal = float(weights.get("goal_alignment", 0.25))
    w_emo = float(weights.get("emotional_alignment", 0.25))
    w_soc = float(weights.get("social_benefit", 0.30))
    w_cost = float(weights.get("cost_avoidance", 0.20))
    total_w = max(1e-6, w_goal + w_emo + w_soc + w_cost)

    values = scores or {}
    goal = float(values.get("goal_alignment", 0.5))
    emo = float(values.get("emotional_alignment", 0.5))
    soc = float(values.get("social_benefit", 0.5))
    cost_avoidance = 1.0 - float(values.get("personal_cost", 0.5))

    base = (w_goal * goal + w_emo * emo + w_soc * soc + w_cost * cost_avoidance) / total_w
    level = address_level or ("direct" if directly_addressed else "overheard")
    address_bonus = {"direct": 0.06, "group_broadcast": 0.03, "overheard": 0.0}.get(level, 0.0)
    bonus = address_bonus + (0.04 if open_questions_count > 0 else 0.0)
    penalty = 0.0
    if level == "overheard":
        penalties = (load_policy("decision_rules").get("utility_ai") or {}).get(
            "soft_constraint_penalties"
        ) or {}
        if fatigue >= float(penalties.get("low_energy_threshold", 0.75)):
            penalty += float(penalties.get("low_energy_action_penalty", -0.18)) * 0.5
        if cooperative and anger >= float(penalties.get("high_annoyance_threshold", 0.70)):
            penalty += float(penalties.get("cooperative_action_penalty", -0.22)) * 0.5
    return round(min(1.0, max(0.0, base + bonus + penalty)), 4)


def compute_speaker_score(
    actor_cfg: dict,
    utility: float,
    *,
    directly_addressed: bool = True,
    address_level: str | None = None,
    recent_speak_count: int,
    open_questions_count: int,
    on_cooldown: bool = False,
    turns_since_spoke: int | None = None,
    pending_addressed: bool = False,
    is_last_speaker: bool = False,
) -> float:
    """Compute multi-character Social Arbiter score & cooldown fairness (07-QUANTITATIVE-BANK §38)."""
    personality = actor_cfg.get("personality") or {}
    talkativeness = float(personality.get("talkativeness", 0.5))
    curiosity = float(personality.get("curiosity", 0.5))
    level = address_level or ("direct" if directly_addressed else "overheard")
    response_obligation = {"direct": 1.0, "group_broadcast": 0.65, "overheard": 0.15}.get(
        level, 0.15
    )
    if pending_addressed:
        response_obligation = max(response_obligation, 0.85)
    topic_relevance = utility
    information_value = min(1.0, 0.35 + (0.35 if open_questions_count > 0 else 0.0))
    fairness = max(0.2, 1.0 - 0.25 * recent_speak_count)
    if turns_since_spoke is not None and turns_since_spoke >= 2:
        fairness = min(1.0, fairness + 0.15)

    score = (
        0.25 * utility
        + 0.20 * topic_relevance
        + 0.15 * information_value
        + 0.15 * response_obligation
        + 0.10 * talkativeness
        + 0.10 * curiosity
        + 0.05 * fairness
    )
    arbiter_cfg = load_policy("decision_rules").get("social_arbiter") or {}
    if is_last_speaker and level != "direct":
        decay_pen = float(arbiter_cfg.get("recent_speaker_decay_penalty", 0.15))
        score -= round(0.5 * decay_pen, 4)
    if on_cooldown and level != "direct":
        cd_pen = float(arbiter_cfg.get("cooldown_penalty", 0.15))
        score -= cd_pen
    return round(min(1.0, max(0.0, score)), 4)


def sample_candidate_softmax(
    scored_options: list[dict],
    *,
    temperature: float = 0.05,
    max_gap: float = 0.15,
    seed: int | None = None,
    exclude_action_ids: set[str] | None = None,
) -> tuple[dict, dict]:
    """Select an option via numerically stable softmax within `max_gap` (docs/07 §36-37)."""
    if not scored_options:
        raise ValueError("scored_options must not be empty")
    excludes = set(exclude_action_ids or ())
    non_excluded = [opt for opt in scored_options if str(opt.get("action_id")) not in excludes]
    pool = non_excluded if non_excluded else list(scored_options)

    sorted_pool = sorted(pool, key=lambda o: (-float(o["utility"]), str(o.get("action_id", ""))))
    max_u = float(sorted_pool[0]["utility"])
    window = [
        opt for opt in sorted_pool if (max_u - float(opt["utility"])) <= max(0.0, float(max_gap))
    ]
    if not window:
        window = [sorted_pool[0]]

    temp = float(temperature)
    if temp <= 0.0 or len(window) == 1:
        chosen = window[0]
        probs = {str(opt.get("action_id")): (1.0 if opt is chosen else 0.0) for opt in window}
        return chosen, {
            "mode": "argmax",
            "temperature": temp,
            "seed": seed,
            "probabilities": probs,
            "excluded": sorted(excludes),
        }

    exps = [
        math.exp(max(-60.0, min(0.0, (float(opt["utility"]) - max_u) / temp))) for opt in window
    ]
    total = sum(exps) or 1.0
    weights = [val / total for val in exps]
    rng = random.Random(seed)
    roll = rng.random()
    acc = 0.0
    chosen = window[-1]
    for opt, weight in zip(window, weights, strict=True):
        acc += weight
        if roll <= acc:
            chosen = opt
            break
    probs = {
        str(opt.get("action_id")): round(weight, 6)
        for opt, weight in zip(window, weights, strict=True)
    }
    return chosen, {
        "mode": "softmax",
        "temperature": temp,
        "seed": seed,
        "probabilities": probs,
        "excluded": sorted(excludes),
    }


def relationship_mood(rel: dict) -> str:
    """Build a concise Vietnamese summary of the NPC's current mood toward the player."""
    parts = []
    if "anger" in rel:
        parts.append(f"tức giận {rel['anger']:.2f}")
    if "trust" in rel:
        parts.append(f"tin cậy {rel['trust']:.2f}")
    if "concern" in rel:
        parts.append(f"lo lắng {rel['concern']:.2f}")
    if "curiosity" in rel:
        parts.append(f"tò mò {rel['curiosity']:.2f}")
    return ", ".join(parts) if parts else "trung lập"


def resolve_physical_agency(
    world: dict,
    state: dict,
    npc_id: str,
    action_text: str,
    *,
    evidence: list[dict] | None = None,
) -> dict:
    """Resolve physical contact / agency actions via Level 7 BoundaryResolver."""
    actor_cfg = developed_actor(world, state, npc_id)
    genre_id = str(state.get("genre") or world.get("default_genre", "slice_of_life"))
    effective_evidence = list(evidence or [{"text": action_text}])
    perm = resolve_permission(
        actor_cfg,
        state,
        npc_id,
        "physical_contact",
        evidence=effective_evidence,
        genre_id=genre_id,
    )
    if perm["status"] == "denied":
        return {
            "accepted": False,
            "outcome": "resisted",
            "resolution_action": "pull_away",
            "permission_status": "denied",
            "resistance": perm["resistance"],
            "forbidden_outcomes": list(perm["forbidden_outcomes"]),
            "action_text": action_text,
        }
    if perm["status"] == "granted":
        return {
            "accepted": True,
            "outcome": "accepted",
            "resolution_action": "accept",
            "permission_status": "granted",
            "resistance": perm["resistance"],
            "forbidden_outcomes": list(perm["forbidden_outcomes"]),
            "action_text": action_text,
        }
    return {
        "accepted": False,
        "outcome": "unconfirmed",
        "resolution_action": "do_not_confirm",
        "permission_status": "unknown",
        "resistance": perm["resistance"],
        "forbidden_outcomes": list(
            dict.fromkeys(
                [
                    *perm["forbidden_outcomes"],
                    "accept_physical_contact",
                    "treat_emotion_as_consent",
                ]
            )
        ),
        "action_text": action_text,
    }


def check_world_truth_contradiction(world: dict, proposition: str) -> str | None:
    """Return matching world_truths ID if a claim/belief contradicts an established world truth."""
    folded = normalize("NFC", proposition).casefold()
    for truth_id, cfg in (world.get("world_truths") or {}).items():
        for kw in cfg.get("contradicts_keywords") or []:
            if normalize("NFC", kw).casefold() in folded:
                return truth_id
    return None


def record_belief_with_provenance(
    world: dict,
    state: dict,
    npc_id: str,
    proposition: str,
    *,
    source: str,
    source_chain: list[str],
    confidence: float,
    evidence_ids: list[str],
) -> dict:
    """Record or update an NPC belief with source provenance without mutating world truths."""
    cleaned = proposition.strip()
    conf = round(min(1.0, max(0.0, float(confidence))), 2)
    conflict_truth = check_world_truth_contradiction(world, cleaned)

    # Only mark verified_false if this NPC already possesses confirmed contradictory facts/memories;
    # otherwise remain 'unverified' with world_truth_conflict noted for world-level audit.
    npc_known_facts = set((state.get("knowledge") or {}).get(npc_id, {}).keys())
    has_witnessed_truth = False
    if conflict_truth is not None:
        truth_cfg = (world.get("world_truths") or {}).get(conflict_truth) or {}
        linked_facts = set(truth_cfg.get("linked_facts") or [])
        if linked_facts & npc_known_facts:
            has_witnessed_truth = True
        else:
            for mem in (state.get("memories") or {}).values():
                if npc_id in mem.get("witnesses", []) and mem.get("fact_id") in linked_facts:
                    has_witnessed_truth = True
                    break
    truth_status = (
        "verified_false" if (conflict_truth is not None and has_witnessed_truth) else "unverified"
    )

    beliefs_map = state.setdefault("beliefs", {})
    npc_beliefs = beliefs_map.setdefault(npc_id, [])
    existing = next(
        (b for b in npc_beliefs if b["proposition"].casefold() == cleaned.casefold()),
        None,
    )
    if existing is not None:
        existing_ev = set(existing.get("evidence_ids") or [])
        new_ev = [eid for eid in evidence_ids if eid not in existing_ev]
        if new_ev:
            rel_r = (
                SOURCE_RELIABILITY["heard_direct"]
                if source.startswith("heard")
                else SOURCE_RELIABILITY["observed"]
            )
            existing["confidence"] = round(
                update_belief_confidence(existing.get("confidence"), conf, rel_r, alpha=0.50),
                2,
            )
        else:
            existing["confidence"] = conf
        existing["truth_status"] = truth_status
        existing["evidence_ids"] = list(
            dict.fromkeys([*(existing.get("evidence_ids") or []), *evidence_ids])
        )
        existing["source"] = source
        existing_chain = list(existing.get("source_chain") or [])
        for entry in source_chain:
            if entry not in existing_chain:
                existing_chain.append(entry)
        existing["source_chain"] = existing_chain
        if conflict_truth is not None:
            existing["contradicts_world_truth"] = conflict_truth
        record = existing
    else:
        record = {
            "id": f"b_t{state['turn']}_{len(npc_beliefs) + 1}",
            "proposition": cleaned,
            "confidence": conf,
            "truth_status": truth_status,
            "source": source,
            "source_chain": list(source_chain),
            "evidence_ids": list(evidence_ids),
        }
        if conflict_truth is not None:
            record["contradicts_world_truth"] = conflict_truth
        npc_beliefs.append(record)

    if len(npc_beliefs) > 16:
        del npc_beliefs[:-16]
    return record


def apply_dynamic_updates(
    world: dict,
    state: dict,
    npc_id: str,
    candidate: dict,
    *,
    is_preset: bool,
) -> dict[str, float]:
    """Apply clamped emotion/relationship updates (§12 caps) and unverified beliefs for free-play turns."""
    if is_preset:
        return {}

    ensure_simulation_state(world, state)
    actor_cfg = world["actors"][npc_id]
    regulation = float((actor_cfg.get("personality") or {}).get("emotional_regulation", 0.5))
    attenuation = 1.0 - 0.5 * regulation
    rel = state["relationships"][npc_id]
    emo = state.setdefault("emotions", {}).setdefault(npc_id, {})
    user_id = str((world.get("player") or {}).get("id") or "user")
    edge = state.setdefault("relationship_graph", {}).setdefault(f"{npc_id}->{user_id}", {})
    applied: dict[str, float] = {}
    emo_changed = False

    for item in candidate.get("emotion_deltas") or []:
        metric = item.get("metric")
        raw_delta = item.get("delta")
        if not isinstance(metric, str) or not isinstance(raw_delta, (int, float)):
            continue
        if metric in _RELATIONSHIP_METRICS:
            actual_rel = apply_relationship_delta(edge, metric, float(raw_delta))
            if metric in rel:
                rel[metric] = round(float(edge[metric]), 2)
            if actual_rel != 0.0:
                applied[metric] = round(applied.get(metric, 0.0) + actual_rel, 3)
            continue
        if metric not in _EMOTION_METRICS:
            continue
        if metric not in rel and metric not in emo:
            continue
        clamped = min(0.20, max(-0.20, float(raw_delta)))
        adjusted = round(clamped * attenuation, 3)
        old_val = float(rel[metric] if metric in rel else emo[metric])
        new_val = round(min(1.0, max(0.0, old_val + adjusted)), 2)
        actual_delta = round(new_val - old_val, 2)
        if metric in rel:
            rel[metric] = new_val
        emo[metric] = new_val
        emo_changed = True
        if actual_delta != 0.0:
            applied[metric] = round(applied.get(metric, 0.0) + actual_delta, 2)

    if emo_changed:
        state.setdefault("mood", {})[npc_id] = compute_pad(emo)

    evidence_ids = list(candidate.get("evidence_ids") or [])
    for item in candidate.get("belief_proposals") or []:
        proposition = str(item.get("proposition", "")).strip()
        if not proposition:
            continue
        record_belief_with_provenance(
            world,
            state,
            npc_id,
            proposition,
            source=f"t{state['turn']}",
            source_chain=[world["player"]["id"]],
            confidence=float(item.get("confidence", 0.5)),
            evidence_ids=evidence_ids,
        )

    questions = state.setdefault("open_questions", {}).setdefault(npc_id, {})
    existing_texts = {q["text"].casefold() for q in questions.values()}
    for idx, qtext in enumerate(candidate.get("new_questions") or [], 1):
        cleaned = str(qtext).strip()
        if not cleaned or cleaned.casefold() in existing_texts or len(questions) >= 12:
            continue
        questions[f"q_t{state['turn']}_{idx}"] = {"text": cleaned, "status": "open"}
        existing_texts.add(cleaned.casefold())

    return applied


def _recent_speak_count(state: dict, npc_id: str) -> int:
    return sum(
        1 for entry in (state.get("recent_log") or [])[-8:] if entry.get("speaker_id") == npc_id
    )


def arbitrate_speakers(
    world: dict,
    state: dict,
    selected: list[tuple[str, dict, dict]],
    *,
    actor_memory_ids: dict[str, list[str]],
    actor_reference_ids: dict[str, list[str]] | None = None,
    max_speakers: int | None = None,
    bystander_threshold: float | None = None,
) -> tuple[list[tuple[str, dict, dict, dict]], list[dict]]:
    """Score candidates via Utility AI & Social Arbiter and enforce agency boundaries."""
    arbiter_cfg = load_policy("decision_rules").get("social_arbiter") or {}
    eff_max_speakers = int(
        max_speakers if max_speakers is not None else arbiter_cfg.get("max_speakers", 3)
    )
    eff_threshold = float(
        bystander_threshold
        if bystander_threshold is not None
        else arbiter_cfg.get("bystander_threshold", 0.43)
    )
    conversation = (state or {}).get("conversation") or {}
    pending_ids = set(conversation.get("pending_addressed_ids") or [])
    turns_since_map = conversation.get("turns_since_spoke") or {}
    last_speaker_id = conversation.get("last_speaker_id")

    required_prereqs = {
        option["after"]["npc_id"] for _, option, _ in selected if option.get("after")
    }
    scored: list[dict] = []
    for npc_id, option, candidate in selected:
        actor_cfg = developed_actor(world, state, npc_id)
        is_preset = bool(option.get("is_preset", True))
        directly_addressed = bool(option.get("directly_addressed", True))
        address_level = option.get("address_level") or (
            "direct" if directly_addressed else "overheard"
        )
        open_count = sum(
            1
            for q in (state.get("open_questions", {}).get(npc_id) or {}).values()
            if q.get("status") == "open"
        )
        npc_needs = (state.get("needs") or {}).get(npc_id) or {}
        npc_emo = (state.get("emotions") or {}).get(npc_id) or {}
        rel_anger = float((state.get("relationships") or {}).get(npc_id, {}).get("anger", 0.0))
        utility = compute_utility(
            actor_cfg,
            candidate.get("scores"),
            directly_addressed=directly_addressed,
            address_level=address_level,
            open_questions_count=open_count,
            fatigue=float(npc_needs.get("fatigue", 0.0)),
            anger=max(rel_anger, float(npc_emo.get("anger", 0.0))),
            cooperative=option.get("intent") in {"reassure", "acknowledge"},
        )
        raw_turns_since = turns_since_map.get(npc_id)
        turns_since = int(raw_turns_since) if raw_turns_since is not None else None
        speaker_score = compute_speaker_score(
            actor_cfg,
            utility,
            directly_addressed=directly_addressed,
            address_level=address_level,
            recent_speak_count=_recent_speak_count(state, npc_id),
            open_questions_count=open_count,
            on_cooldown=is_speaker_on_cooldown(state, npc_id),
            turns_since_spoke=turns_since,
            pending_addressed=npc_id in pending_ids,
            is_last_speaker=last_speaker_id == npc_id,
        )
        if not is_preset and address_level != "direct":
            development = (state.get("character_development") or {}).get(npc_id) or {}
            intent = option["intent"]
            habit = (development.get("habits") or {}).get(intent, 0.0)
            impulse = development.get("impulses") or {}
            attention = (state.get("attention") or {}).get(npc_id) or {}
            trait = {"reassure": "empathy", "listen": "patience"}.get(intent)
            baseline = (world["actors"][npc_id].get("personality") or {}).get(trait, 0.5)
            developed = (development.get("traits") or {}).get(trait, baseline)
            adjustment = (
                0.04 * habit
                + 0.05 * (developed - baseline)
                + 0.02 * (impulse.get("engage", 0.0) - impulse.get("withdraw", 0.0))
                + 0.02 * (attention.get("engagement", 0.0) - attention.get("distraction", 0.0))
            )
            speaker_score = round(max(0.0, min(1.0, speaker_score + adjustment)), 4)
        admitted = (
            is_preset
            or (address_level == "direct")
            or (npc_id in required_prereqs)
            or (speaker_score >= eff_threshold)
        )
        scored.append(
            {
                "npc_id": npc_id,
                "option": option,
                "candidate": candidate,
                "is_preset": is_preset,
                "directly_addressed": directly_addressed,
                "address_level": address_level,
                "utility_score": utility,
                "speaker_score": speaker_score,
                "admitted": admitted,
            }
        )

    # Cap admitted free-play speakers at eff_max_speakers while preserving topological order.
    admitted_count = 0
    for item in scored:
        if item["admitted"] and not item["is_preset"] and item["npc_id"] not in required_prereqs:
            if admitted_count >= eff_max_speakers:
                item["admitted"] = False
            else:
                admitted_count += 1
        elif item["admitted"]:
            admitted_count += 1

    ordered_results: list[tuple[str, dict, dict, dict]] = []
    trace: list[dict] = []
    user_id = world["player"]["id"]
    user_loc = state["positions"][user_id]
    present_npcs = {
        actor_id
        for actor_id, loc in state["positions"].items()
        if actor_id != user_id and loc == user_loc
    }
    for item in scored:
        npc_id = item["npc_id"]
        option = item["option"]
        candidate = item["candidate"]
        applied_deltas: dict[str, float] = {}
        extra_forbidden: list[str] = []

        if item["admitted"]:
            applied_deltas = apply_dynamic_updates(
                world, state, npc_id, candidate, is_preset=item["is_preset"]
            )
            actor_rel = state.get("relationships", {}).get(npc_id) or {}
            actor_cfg = developed_actor(world, state, npc_id)
            actor_autonomy = float((actor_cfg.get("personality") or {}).get("autonomy", 0.5))
            boundaries_folded = " ".join(
                fold_vi(str(b)) for b in (actor_cfg.get("boundaries") or [])
            )
            if ("tha thu" in boundaries_folded or actor_autonomy >= 0.70) and float(
                actor_rel.get("anger", 0.0)
            ) >= 0.45:
                extra_forbidden.append("forgive_fully")
            ordered_results.append(
                (
                    npc_id,
                    option,
                    candidate,
                    {
                        "extra_forbidden": extra_forbidden,
                        "applied_deltas": applied_deltas,
                        "is_preset": item["is_preset"],
                    },
                )
            )

        if item["is_preset"]:
            resolved_target = option.get("address", user_id)
        else:
            raw_target = candidate.get("target_id", user_id)
            resolved_target = (
                raw_target
                if raw_target == user_id or (raw_target in present_npcs and raw_target != npc_id)
                else user_id
            )

        allowed_refs = list((actor_reference_ids or {}).get(npc_id, []))
        cand_refs = [
            rid for rid in (candidate.get("reference_ids") or []) if rid in set(allowed_refs)
        ]
        used_refs = cand_refs or allowed_refs
        trace.append(
            {
                "npc_id": npc_id,
                "intent": option["intent"],
                "target_id": resolved_target,
                "selected": item["admitted"],
                "is_preset": item["is_preset"],
                "directly_addressed": item["directly_addressed"],
                "address_level": item["address_level"],
                "utility_score": item["utility_score"],
                "speaker_score": item["speaker_score"],
                "evidence_ids": list(candidate.get("evidence_ids") or []),
                "memory_ids": list(actor_memory_ids.get(npc_id, [])),
                "reference_ids": used_refs,
                "applied_emotion_deltas": applied_deltas,
            }
        )

    return ordered_results, trace
