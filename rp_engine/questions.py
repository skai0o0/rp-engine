"""ACL-Safe 34-Template Question Bank Registry & Local Pre-Retrieval Query Builder (0 LLM calls)."""

from __future__ import annotations

from typing import Any

from .memory import retrieve_memories

QUESTION_BANK: dict[str, dict[str, str]] = {
    "LOC01": {"template": "X đang ở đâu?", "resolver": "world_state"},
    "LOC02": {"template": "Có ai tại X?", "resolver": "spatial_index"},
    "LOC03": {"template": "X có thể đến Y?", "resolver": "pathfinding"},
    "LOC04": {"template": "Khoảng cách X–Y?", "resolver": "spatial_graph"},
    "OBJ01": {"template": "X đang cầm gì?", "resolver": "inventory"},
    "OBJ02": {"template": "Vật phẩm X ở đâu?", "resolver": "object_state"},
    "OBJ03": {"template": "X có thể dùng Y?", "resolver": "action_registry"},
    "PER01": {"template": "X có nhìn thấy Y?", "resolver": "visual_resolver"},
    "PER02": {"template": "X có nghe thấy Y?", "resolver": "audio_resolver"},
    "PER03": {"template": "X có chú ý đến Y?", "resolver": "attention"},
    "SOC01": {"template": "X và Y có quan hệ gì?", "resolver": "social_graph"},
    "SOC02": {"template": "X xưng hô với Y thế nào?", "resolver": "address_matrix"},
    "SOC03": {"template": "X tin Y đến mức nào?", "resolver": "relationship_state"},
    "SOC04": {"template": "Hai người có mâu thuẫn gì?", "resolver": "conflict_store"},
    "SOC05": {"template": "X có cam kết nào với Y?", "resolver": "commitment_store"},
    "EMO01": {"template": "X cảm thấy gì?", "resolver": "emotion_state"},
    "EMO02": {"template": "Điều gì gây cảm xúc?", "resolver": "event_provenance"},
    "NEED01": {"template": "X thiếu nhu cầu nào?", "resolver": "needs_state"},
    "ACT01": {"template": "X đang làm gì?", "resolver": "activity_state"},
    "ACT02": {"template": "Hoạt động còn bao lâu?", "resolver": "scheduler"},
    "GOAL01": {"template": "X muốn đạt gì?", "resolver": "goal_state"},
    "MEM01": {"template": "X trải qua chuyện gì liên quan Y?", "resolver": "memory_rag"},
    "MEM02": {"template": "X gặp Y khi nào?", "resolver": "event_store"},
    "KNOW01": {"template": "X biết gì về Y?", "resolver": "knowledge_store"},
    "KNOW02": {"template": "X biết từ đâu?", "resolver": "provenance"},
    "BEL01": {"template": "X tin điều gì về Y?", "resolver": "belief_state"},
    "BEL02": {"template": "Có bằng chứng phản bác?", "resolver": "evidence_store"},
    "QST01": {"template": "X còn thắc mắc gì?", "resolver": "question_store"},
    "TIME01": {"template": "Hiện tại là lúc nào?", "resolver": "world_clock"},
    "TIME02": {"template": "Sự kiện X xảy ra bao lâu rồi?", "resolver": "event_store"},
    "AUTH01": {"template": "Actor có quyền thực hiện X?", "resolver": "policy_engine"},
    "CONV01": {"template": "Ai nói chuyện với ai?", "resolver": "conversation_state"},
    "CONV02": {"template": "Ai chờ câu trả lời?", "resolver": "pending_questions"},
    "NAR01": {"template": "Tình tiết nào chưa giải quyết?", "resolver": "plot_store"},
}


def question_priority(
    importance: float,
    curiosity: float,
    urgency: float,
    goal_relevance: float,
    uncertainty: float,
) -> float:
    """Compute Question Store priority (§31): `0.25I + 0.25C + 0.20U + 0.15G + 0.15V`."""
    score = (
        0.25 * float(importance)
        + 0.25 * float(curiosity)
        + 0.20 * float(urgency)
        + 0.15 * float(goal_relevance)
        + 0.15 * float(uncertainty)
    )
    return round(max(0.0, min(1.0, score)), 4)


def _visible_to(state: dict[str, Any], perspective_actor_id: str, target_id: str) -> bool:
    pos = state.get("positions") or {}
    return target_id == perspective_actor_id or (
        perspective_actor_id in pos and pos.get(target_id) == pos.get(perspective_actor_id)
    )


def resolve_question(
    template_id: str,
    world: dict[str, Any],
    state: dict[str, Any],
    perspective_actor_id: str,
    params: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Resolve a Question Bank template strictly from `perspective_actor_id`'s ACL viewpoint."""
    if template_id not in QUESTION_BANK:
        raise ValueError(f"Unknown question template: {template_id!r}")
    p = params or {}
    target_id = str(p.get("target_id") or perspective_actor_id)
    actor_id = str(p.get("actor_id") or perspective_actor_id)
    pos = state.get("positions") or {}
    my_loc = pos.get(perspective_actor_id, "")

    def out(status: str, value: Any) -> dict[str, Any]:
        return {
            "template_id": template_id,
            "perspective": perspective_actor_id,
            "status": status,
            "value": value,
        }

    if template_id == "LOC01":
        if _visible_to(state, perspective_actor_id, target_id):
            return out("known", pos.get(target_id))
        return out("unknown", None)

    if template_id == "LOC02":
        loc_id = str(p.get("location_id") or my_loc)
        if loc_id != my_loc:
            return out("unknown", None)
        present = [aid for aid, aloc in pos.items() if aloc == loc_id]
        return out("known", present)

    if template_id == "LOC03":
        src = str(p.get("source") or my_loc)
        dst = str(p.get("destination") or "")
        for edge in world.get("edges") or []:
            ends = edge.get("ends") or []
            if set(ends) == {src, dst}:
                door = edge.get("door_id")
                is_open = (state.get("doors") or {}).get(door, "open") == "open" if door else True
                return out("known", is_open)
        return out("unknown", None)

    if template_id == "LOC04":
        src = str(p.get("source") or my_loc)
        dst = str(p.get("destination") or "")
        if src == dst:
            return out("known", 0)
        for edge in world.get("edges") or []:
            if set(edge.get("ends") or []) == {src, dst}:
                return out("known", 1)
        return out("unknown", None)

    if template_id == "OBJ01":
        if not _visible_to(state, perspective_actor_id, target_id):
            return out("unknown", None)
        return out("known", list((state.get("inventory") or {}).get(target_id, [])))

    if template_id == "OBJ02":
        item_id = str(p.get("item_id") or "")
        item_loc = (state.get("item_locations") or {}).get(item_id)
        if item_loc == my_loc:
            return out("known", item_loc)
        return out("unknown", None)

    if template_id == "OBJ03":
        item_id = str(p.get("item_id") or "")
        held = item_id in (state.get("inventory") or {}).get(actor_id, [])
        return (
            out("known", held)
            if _visible_to(state, perspective_actor_id, actor_id)
            else out("unknown", None)
        )

    if template_id == "PER01":
        return out("known", _visible_to(state, actor_id, target_id))

    if template_id == "PER02":
        if actor_id != perspective_actor_id and not _visible_to(
            state, perspective_actor_id, actor_id
        ):
            return out("unknown", None)
        return out("known", _visible_to(state, actor_id, target_id))

    if template_id == "PER03":
        if not _visible_to(state, perspective_actor_id, actor_id):
            return out("unknown", None)
        status = (state.get("actor_status") or {}).get(actor_id, "awake")
        return out("known", status != "sleeping" and _visible_to(state, actor_id, target_id))

    if template_id in {"SOC01", "SOC03", "SOC04"}:
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        edge = (state.get("relationship_graph") or {}).get(f"{actor_id}->{target_id}")
        if not edge and target_id == (world.get("player") or {}).get("id"):
            edge = (state.get("relationships") or {}).get(actor_id)
        return out("known", edge) if edge else out("unknown", None)

    if template_id == "SOC02":
        if actor_id not in (world.get("actors") or {}):
            return out("unknown", None)
        pronouns = world["actors"][actor_id].get("pronouns") or {}
        return out("known", pronouns.get(target_id, pronouns.get("default", ["tôi", "bạn"])))

    if template_id == "SOC05":
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        return out("known", list((state.get("goals") or {}).get(actor_id, [])))

    if template_id == "EMO01":
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        return out("known", dict((state.get("emotions") or {}).get(actor_id, {})))

    if template_id == "EMO02":
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        return out(
            "known",
            [
                m["content"]
                for m in retrieve_memories(
                    world, state, actor_id, str(p.get("query") or ""), limit=3
                )
            ],
        )

    if template_id == "NEED01":
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        needs = (state.get("needs") or {}).get(actor_id) or {}
        deficit = {k: v for k, v in needs.items() if float(v) >= 0.5}
        return out("known", deficit)

    if template_id in {"ACT01", "ACT02"}:
        if not _visible_to(state, perspective_actor_id, actor_id):
            return out("unknown", None)
        task = (state.get("activity_tasks") or {}).get(actor_id)
        if template_id == "ACT01":
            return out("known", (state.get("activities") or {}).get(actor_id, ""))
        if isinstance(task, dict):
            rem = max(0, int(task.get("duration_s", 0)) - int(task.get("accumulated_s", 0)))
            return out("known", rem)
        return out("unknown", None)

    if template_id == "GOAL01":
        if actor_id != perspective_actor_id:
            return out("unknown", None)
        return out("known", list((state.get("goals") or {}).get(actor_id, [])))

    if template_id in {"MEM01", "MEM02"}:
        q = str(p.get("query") or target_id)
        mems = retrieve_memories(world, state, perspective_actor_id, q, limit=5)
        return out("known" if mems else "unknown", mems)

    if template_id in {"KNOW01", "KNOW02"}:
        known = (state.get("knowledge") or {}).get(perspective_actor_id) or {}
        return out("known" if known else "unknown", dict(known))

    if template_id in {"BEL01", "BEL02"}:
        beliefs = (state.get("beliefs") or {}).get(perspective_actor_id) or []
        return out("known" if beliefs else "unknown", list(beliefs))

    if template_id == "QST01":
        qs = [
            q
            for q in ((state.get("open_questions") or {}).get(perspective_actor_id) or {}).values()
            if q.get("status") == "open"
        ]
        return out("known", qs)

    if template_id == "TIME01":
        sec = int(state.get("clock_seconds", 0)) % 86400
        return out("known", f"{sec // 3600:02}:{sec % 3600 // 60:02}:{sec % 60:02}")

    if template_id == "TIME02":
        mem_id = str(p.get("memory_id") or "")
        mem = (state.get("memories") or {}).get(mem_id)
        if mem and perspective_actor_id in (mem.get("witnesses") or []):
            return out("known", int(state.get("turn", 0)) - int(mem.get("turn", 0)))
        return out("unknown", None)

    if template_id == "AUTH01":
        return out("known", perspective_actor_id == actor_id)

    if template_id in {"CONV01", "CONV02"}:
        logs = [
            row
            for row in (state.get("recent_log") or [])
            if perspective_actor_id in (row.get("witnesses") or [])
        ]
        return out("known", logs[-4:])

    # NAR01
    open_qs = [
        q
        for q in ((state.get("open_questions") or {}).get(perspective_actor_id) or {}).values()
        if q.get("status") == "open"
    ]
    return out("known" if open_qs else "unknown", open_qs)


def build_pre_retrieval_queries(
    world: dict[str, Any],
    state: dict[str, Any],
    npc_id: str,
    evidence: list[dict[str, Any]],
) -> list[str]:
    """Generate enriched ACL-scoped pre-retrieval queries from Question Bank & NPC state."""
    queries: list[str] = []
    ev_texts = [str(ev.get("text", "")).strip() for ev in evidence if ev.get("text")]
    if ev_texts:
        queries.append(" ".join(ev_texts))

    qs = resolve_question("QST01", world, state, npc_id)["value"] or []
    for item in qs[:2]:
        if isinstance(item, dict) and item.get("text"):
            queries.append(str(item["text"]))

    goals = resolve_question("GOAL01", world, state, npc_id)["value"] or []
    for g in goals[:1]:
        if isinstance(g, dict) and g.get("status") == "active" and g.get("text"):
            queries.append(str(g["text"]))

    return [q for q in dict.fromkeys(queries) if q]
