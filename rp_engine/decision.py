"""Local Utility AI, Social Arbiter, Action Resolution, and Provenance Updates (0 LLM calls)."""

from __future__ import annotations

from unicodedata import normalize

from .knowledge import resolve_permission
from .memory import fold_vi


def compute_utility(
    actor_cfg: dict,
    scores: dict | None,
    *,
    directly_addressed: bool,
    open_questions_count: int,
) -> float:
    """Compute Utility AI score from weighted alignment criteria (07-QUANTITATIVE-BANK §35)."""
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
    bonus = (0.06 if directly_addressed else 0.0) + (0.04 if open_questions_count > 0 else 0.0)
    return round(min(1.0, max(0.0, base + bonus)), 4)


def compute_speaker_score(
    actor_cfg: dict,
    utility: float,
    *,
    directly_addressed: bool,
    recent_speak_count: int,
    open_questions_count: int,
) -> float:
    """Compute multi-character Social Arbiter score (07-QUANTITATIVE-BANK §38)."""
    personality = actor_cfg.get("personality") or {}
    talkativeness = float(personality.get("talkativeness", 0.5))
    curiosity = float(personality.get("curiosity", 0.5))
    response_obligation = 1.0 if directly_addressed else 0.15
    topic_relevance = utility
    information_value = min(1.0, 0.35 + (0.35 if open_questions_count > 0 else 0.0))
    fairness = max(0.2, 1.0 - 0.25 * recent_speak_count)

    score = (
        0.25 * utility
        + 0.20 * topic_relevance
        + 0.15 * information_value
        + 0.15 * response_obligation
        + 0.10 * talkativeness
        + 0.10 * curiosity
        + 0.05 * fairness
    )
    return round(min(1.0, max(0.0, score)), 4)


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
    actor_cfg = world["actors"][npc_id]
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
        existing["confidence"] = conf
        existing["truth_status"] = truth_status
        existing["evidence_ids"] = list(evidence_ids)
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
    """Apply clamped emotion updates and unverified belief proposals for free-play turns."""
    if is_preset:
        return {}

    actor_cfg = world["actors"][npc_id]
    regulation = float((actor_cfg.get("personality") or {}).get("emotional_regulation", 0.5))
    attenuation = 1.0 - 0.5 * regulation
    rel = state["relationships"][npc_id]
    applied: dict[str, float] = {}

    for item in candidate.get("emotion_deltas") or []:
        metric = item.get("metric")
        raw_delta = item.get("delta")
        if not isinstance(metric, str) or not isinstance(raw_delta, (int, float)):
            continue
        if metric not in rel:
            continue
        clamped = min(0.20, max(-0.20, float(raw_delta)))
        adjusted = round(clamped * attenuation, 3)
        old_val = float(rel[metric])
        new_val = round(min(1.0, max(0.0, old_val + adjusted)), 2)
        actual_delta = round(new_val - old_val, 2)
        rel[metric] = new_val
        if actual_delta != 0.0:
            applied[metric] = round(applied.get(metric, 0.0) + actual_delta, 2)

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
    max_speakers: int = 3,
    bystander_threshold: float = 0.50,
) -> tuple[list[tuple[str, dict, dict, dict]], list[dict]]:
    """Score candidates via Utility AI & Social Arbiter and enforce agency boundaries."""
    required_prereqs = {
        option["after"]["npc_id"] for _, option, _ in selected if option.get("after")
    }
    scored: list[dict] = []
    for npc_id, option, candidate in selected:
        actor_cfg = world["actors"][npc_id]
        is_preset = bool(option.get("is_preset", True))
        directly_addressed = bool(option.get("directly_addressed", True))
        open_count = sum(
            1
            for q in (state.get("open_questions", {}).get(npc_id) or {}).values()
            if q.get("status") == "open"
        )
        utility = compute_utility(
            actor_cfg,
            candidate.get("scores"),
            directly_addressed=directly_addressed,
            open_questions_count=open_count,
        )
        speaker_score = compute_speaker_score(
            actor_cfg,
            utility,
            directly_addressed=directly_addressed,
            recent_speak_count=_recent_speak_count(state, npc_id),
            open_questions_count=open_count,
        )
        admitted = (
            is_preset
            or directly_addressed
            or npc_id in required_prereqs
            or speaker_score >= bystander_threshold
        )
        scored.append(
            {
                "npc_id": npc_id,
                "option": option,
                "candidate": candidate,
                "is_preset": is_preset,
                "directly_addressed": directly_addressed,
                "utility_score": utility,
                "speaker_score": speaker_score,
                "admitted": admitted,
            }
        )

    # Cap admitted free-play speakers at max_speakers while preserving topological order.
    admitted_count = 0
    for item in scored:
        if item["admitted"] and not item["is_preset"] and item["npc_id"] not in required_prereqs:
            if admitted_count >= max_speakers:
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
            actor_cfg = world["actors"][npc_id]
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
                "utility_score": item["utility_score"],
                "speaker_score": item["speaker_score"],
                "memory_ids": list(actor_memory_ids.get(npc_id, [])),
                "reference_ids": used_refs,
                "applied_emotion_deltas": applied_deltas,
            }
        )

    return ordered_results, trace
