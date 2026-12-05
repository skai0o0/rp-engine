"""Context Budget Manager (L0-L4) and Long-Context Memory Compression (0 LLM calls)."""

from __future__ import annotations

import json
from copy import deepcopy


def approx_tokens(obj: object) -> int:
    """Estimate token footprint for UTF-8 JSON payloads sent to hosted models."""
    encoded = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    return max(1, (len(encoded.encode("utf-8")) + 2) // 3)


def apply_cognition_budget(
    context: dict,
    max_tokens: int = 8000,
    *,
    max_reference_tokens: int = 1200,
) -> tuple[dict, dict]:
    """Enforce L0-L4, Level 7 & optional ACC budgets without dropping L0 scene/options/evidence."""
    trimmed = deepcopy(context)
    layers_trimmed = 0

    ref = trimmed.get("reference_knowledge")
    if isinstance(ref, dict):
        ref_changed = False
        while approx_tokens(ref) > max_reference_tokens and ref.get("contrastive_pairs"):
            ref["contrastive_pairs"].pop()
            ref_changed = True
        while approx_tokens(ref) > max_reference_tokens and ref.get("records"):
            ref["records"].pop()
            ref_changed = True
        if ref_changed:
            layers_trimmed += 1

    est = approx_tokens(trimmed)
    actors = trimmed.get("actors") or []

    if est > max_tokens:
        acc_changed = False
        while est > max_tokens and any(actor.get("acc_context") for actor in actors):
            for actor in actors:
                if actor.get("acc_context"):
                    actor["acc_context"].pop()
                    if not actor["acc_context"]:
                        del actor["acc_context"]
                    acc_changed = True
            est = approx_tokens(trimmed)
        if acc_changed:
            layers_trimmed += 1

    if est > max_tokens and isinstance(ref, dict):
        ref_trimmed = False
        while est > max_tokens and ref.get("contrastive_pairs"):
            ref["contrastive_pairs"].pop()
            ref_trimmed = True
            est = approx_tokens(trimmed)
        while est > max_tokens and ref.get("records"):
            ref["records"].pop()
            ref_trimmed = True
            est = approx_tokens(trimmed)
        if ref_trimmed:
            layers_trimmed += 1

    for mem_cap, belief_cap, q_cap in ((3, 6, 4), (2, 3, 2), (1, 1, 1), (0, 0, 0)):
        if est <= max_tokens:
            break
        changed = False
        for actor in actors:
            if len(actor.get("memories") or []) > mem_cap:
                actor["memories"] = actor["memories"][:mem_cap]
                changed = True
            if len(actor.get("beliefs") or []) > belief_cap:
                actor["beliefs"] = actor["beliefs"][-belief_cap:] if belief_cap else []
                changed = True
            if len(actor.get("open_questions") or []) > q_cap:
                actor["open_questions"] = actor["open_questions"][:q_cap]
                changed = True
            if mem_cap == 0 and actor.get("goals"):
                actor["goals"] = []
                changed = True
        if changed:
            layers_trimmed += 1
            est = approx_tokens(trimmed)

    ref_est = approx_tokens(ref) if isinstance(ref, dict) else 0
    acc_est = sum(approx_tokens(a["acc_context"]) for a in actors if a.get("acc_context"))
    return trimmed, {
        "cognition_tokens_est": est,
        "reference_tokens_est": ref_est,
        "acc_cognition_tokens_est": acc_est,
        "trimmed_layers": layers_trimmed,
    }


def apply_expression_budget(context: dict, max_tokens: int = 4000) -> tuple[dict, dict]:
    """Enforce L0-L4 & optional ACC budget on Expression without dropping required steps."""
    trimmed = deepcopy(context)
    est = approx_tokens(trimmed)
    layers_trimmed = 0
    steps = trimmed.get("steps") or []

    if est > max_tokens and any(step.get("acc_context") for step in steps):
        acc_changed = False
        while est > max_tokens and any(step.get("acc_context") for step in steps):
            for step in steps:
                if step.get("acc_context"):
                    step["acc_context"].pop()
                    if not step["acc_context"]:
                        del step["acc_context"]
                    acc_changed = True
            est = approx_tokens(trimmed)
        if acc_changed:
            layers_trimmed += 1

    for dial_cap, mem_cap in ((2, 2), (1, 1), (0, 1), (0, 0)):
        if est <= max_tokens:
            break
        changed = False
        for step in steps:
            if len(step.get("recent_dialogue") or []) > dial_cap:
                step["recent_dialogue"] = step["recent_dialogue"][-dial_cap:] if dial_cap else []
                changed = True
            if len(step.get("memories") or []) > mem_cap:
                step["memories"] = step["memories"][:mem_cap]
                changed = True
        if changed:
            layers_trimmed += 1
            est = approx_tokens(trimmed)

    acc_est = sum(approx_tokens(st["acc_context"]) for st in steps if st.get("acc_context"))
    return trimmed, {
        "expression_tokens_est": est,
        "acc_expression_tokens_est": acc_est,
        "trimmed_layers": layers_trimmed,
    }


def compress_old_memories(
    state: dict,
    *,
    max_active: int = 40,
    max_summaries: int = 12,
) -> int:
    """Fold excess episodic memories into ACL-preserving historical summaries."""
    memories = state.get("memories") or {}
    episodic = [
        (mem_id, raw)
        for mem_id, raw in memories.items()
        if int(raw.get("turn", 0)) > 0 and "fact_id" not in raw
    ]
    if len(episodic) <= max_active:
        return 0

    episodic.sort(key=lambda item: (int(item[1].get("turn", 0)), item[0]))
    excess = len(episodic) - max_active
    to_archive = episodic[:excess]

    turns = [int(raw.get("turn", 0)) for _, raw in to_archive]
    witness_set: list[str] = []
    snippets: list[str] = []
    questions: list[str] = []
    max_imp = 0.6
    max_int = 0.4
    for mem_id, raw in to_archive:
        for w in raw.get("witnesses") or []:
            if w not in witness_set:
                witness_set.append(w)
        content = str(raw.get("content", "")).strip()
        if content:
            snippets.append(content[:120])
        for q in raw.get("retrieval_questions") or []:
            if q not in questions:
                questions.append(q)
        max_imp = max(max_imp, float(raw.get("importance", 0.5)))
        max_int = max(max_int, float(raw.get("emotional_intensity", 0.35)))
        del memories[mem_id]

    t0, t1 = min(turns), max(turns)
    joined = " | ".join(snippets)
    if len(joined) > 600:
        joined = joined[:599] + "…"
    summaries = state.setdefault("memory_summaries", [])
    summaries.append(
        {
            "id": f"mem_sum_t{t0}_{t1}_{len(summaries) + 1}",
            "turn": t0,
            "turn_end": t1,
            "content": f"[Tóm tắt L{t0}-L{t1}] {joined}",
            "witnesses": witness_set,
            "retrieval_questions": questions[:8],
            "importance": max_imp,
            "emotional_intensity": max_int,
            "recall_strength": 0.9,
        }
    )

    while len(summaries) > max_summaries:
        # Merge the two newest-to-oldest-adjacent or second+third summaries, keeping the earliest anchor digest searchable.
        a = summaries[0]
        b = summaries.pop(1)
        merged_w = list(dict.fromkeys([*(a.get("witnesses") or []), *(b.get("witnesses") or [])]))
        merged_q = list(
            dict.fromkeys(
                [*(a.get("retrieval_questions") or []), *(b.get("retrieval_questions") or [])]
            )
        )[:8]
        merged_content = f"{a['content']} || {b['content']}"
        if len(merged_content) > 700:
            merged_content = merged_content[:699] + "…"
        a["turn_end"] = max(int(a.get("turn_end", a["turn"])), int(b.get("turn_end", b["turn"])))
        a["witnesses"] = merged_w
        a["retrieval_questions"] = merged_q
        a["content"] = merged_content

    return len(to_archive)
