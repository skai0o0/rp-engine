import asyncio
import hashlib
import json
import logging
import math
import re
from collections.abc import Callable
from copy import deepcopy
from time import monotonic
from typing import Protocol
from unicodedata import normalize

from pydantic import ValidationError

from .acc import DEFAULT_ACC_LIMITS, cognition_acc_hash, compile_acc_stage, default_acc_config
from .action_queue import ActionQueueConfig, run_action_queue
from .budget import apply_cognition_budget, apply_expression_budget, compress_old_memories
from .config import load_engine_config, policy_versions_summary
from .contracts import (
    CognitiveProposal,
    EditTurnRequest,
    ExpressionOutput,
    RetryRequest,
    TurnRequest,
)
from .decision_provider import DecisionProvider
from .development import advance_development
from .knowledge import get_knowledge_status
from .lifecycle import APIBudgetGuard, EventBus, HookName, HookNotice, HookObservers, SemanticEvent
from .memory import (
    apply_memory_decay,
    embedding_status,
    normalize_memory,
    record_turn_memories,
    reinforce_memories,
)
from .parser import parse_free_text
from .plugins import advance_gameplay_plugins
from .providers import HostedProvider, ProviderError
from .providers import ModelResult as Result
from .simulation import (
    advance_needs,
    apply_emotion_decay,
    ensure_simulation_state,
    propagate_npc_beliefs,
)
from .store import Store, StoreError
from .world import (
    can_reuse_reply_audiences,
    inventory_view,
    mock_proposal,
    plan_turn,
    project_turn,
    public_scene,
    room_items_view,
    validate_cognition,
)
from .worlds import world_for_state

log = logging.getLogger(__name__)


class Backend(Protocol):
    async def cognize(self, context: dict) -> Result: ...
    async def express(self, context: dict) -> Result: ...


class MockBackend:
    """Two deterministic stages; never sends network requests."""

    model_ids: tuple[str, str] | None = None

    def __init__(self, model_ids: tuple[str, str] | None = None):
        self.model_ids = model_ids

    def pin_prompts(self, saved: dict[str, str] | None) -> tuple["MockBackend", dict[str, str]]:
        versions = {"cognition": "mock-v1", "expression": "mock-v1"}
        if saved and saved != versions:
            raise ProviderError("prompt_version_unavailable")
        return self, versions

    async def cognize(self, context: dict) -> Result:
        await asyncio.sleep(0.04)
        metrics = {"provider": "mock", "model_id": "mock-cognition"}
        if self.model_ids is not None:
            metrics.update(model=self.model_ids[0], mode="mock")
        return Result(mock_proposal(context), metrics)

    async def express(self, context: dict) -> Result:
        await asyncio.sleep(0.06)
        messages = []
        for step in context["steps"]:
            pronouns = step.get("pronouns") or {}
            self_term = pronouns.get("self_term", "mình")
            other_term = pronouns.get("other_term", "bạn")
            forbidden = set(step.get("forbidden_outcomes") or [])
            if "accept_physical_contact" in forbidden:
                text = f"Đừng lại gần như vậy, {other_term}. {self_term.capitalize()} không thoải mái đâu."
            else:
                text_by_intent = {
                    "acknowledge": f"Ừ, {self_term} nghe rồi.",
                    "explain": f"Chuyện là thế này, {other_term} ạ.",
                    "ask": f"Có chuyện gì vậy {other_term}? Nói cho {self_term} hiểu với.",
                    "respond": f"{self_term.capitalize()} đang nghe đây.",
                    "decline": f"Chưa đâu. Cho {self_term} thêm chút thời gian nhé.",
                    "reassure": f"Nghe vậy {self_term} yên tâm hơn rồi.",
                    "listen": f"Ừ, {self_term} nghe đây.",
                }
                text = text_by_intent[step["intent"]]
            messages.append(
                {
                    "step_id": step["step_id"],
                    "speaker_id": step["speaker_id"],
                    "text": text,
                }
            )
        metrics = {"provider": "mock", "model_id": "mock-gemma"}
        if self.model_ids is not None:
            metrics.update(model=self.model_ids[1], mode="mock")
        return Result({"messages": messages}, metrics)


class TurnError(Exception):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def _metrics(data: dict) -> dict:
    # Never persist full provider responses, input, or hidden reasoning.
    keys = {
        "provider",
        "model",
        "model_id",
        "resolved_model",
        "finish_reason",
        "route",
        "mode",
        "output_mode",
        "output_format",
        "latency_ms",
        "elapsed_ms",
        "cost",
        "cost_usd",
        "prompt_version",
    }
    token_keys = {
        "input_tokens",
        "output_tokens",
        "total_tokens",
        "reasoning_tokens",
        "cached_input_tokens",
        "tool_use_tokens",
    }
    clean = {
        key: value
        for key, value in data.items()
        if key in keys
        and (
            value is None
            or type(value) is int
            or (type(value) is float and math.isfinite(value))
            or (isinstance(value, str) and len(value) <= 150)
        )
    }
    clean.update(
        {
            key: value
            for key, value in data.items()
            if key in token_keys and type(value) is int and value >= 0
        }
    )
    usage = data.get("usage")
    if isinstance(usage, dict):
        clean["usage"] = {
            key: value
            for key, value in usage.items()
            if key in token_keys and type(value) is int and value >= 0
        }
    return clean


def _has_retryable_plan(plan: object) -> bool:
    if isinstance(plan, dict) and isinstance(plan.get("expression"), dict):
        expression = plan["expression"]
        return bool(expression.get("steps") or expression.get("micro_turns"))
    return bool(plan)


def public_generation(gen: dict | None) -> dict | None:
    if gen is None:
        return None
    terminal = gen["status"] in {"committed", "failed"}
    metrics = dict(gen.get("metrics") or {})
    if decision := metrics.get("decision_provider"):
        metrics["decision_provider"] = {k: v for k, v in decision.items() if k != "batches"}
    return {
        "id": gen["id"],
        "status": gen["status"],
        "stage": gen["stage"],
        "api_calls": gen["api_calls"],
        "error": gen.get("error"),
        "can_retry": terminal and _has_retryable_plan(gen.get("plan")),
        "can_full_retry": terminal and gen.get("input_segments") is not None,
        "elapsed_ms": metrics.get("elapsed_ms"),
        "metrics": metrics,
    }


def public_session(data: dict) -> dict:
    state = data["state"]
    world = world_for_state(state)
    acc_cfg = state.get("acc") or default_acc_config()
    return {
        "id": data["id"],
        "scenario": data["scenario"],
        "title": data.get("title", ""),
        "world_id": state.get("world_id", "house"),
        "genre": state.get("genre", "slice_of_life"),
        "acc": {
            "enabled": bool(acc_cfg.get("enabled", False)),
            "mode": acc_cfg.get("mode", "automatic"),
            "profile_version": int(acc_cfg.get("profile_version", 1)),
            "entry_count": len(acc_cfg.get("entries") or []),
        },
        "branch_id": data["branch_id"],
        "version": data["version"],
        "scene": public_scene(state),
        "inventory": inventory_view(world, state),
        "room_items": room_items_view(world, state),
        "messages": data["messages"],
        "branches": data["branches"],
        "active_generation": public_generation(data.get("active_generation")),
        "last_generation": public_generation(data.get("last_generation")),
        "turn_history": [
            {
                "id": item["id"],
                "version": item["version"],
                "api_calls": item["api_calls"],
                "can_retry": _has_retryable_plan(item.get("plan")),
                "can_full_retry": bool(item.get("can_full_retry")),
                "retry_of": item["retry_of"],
            }
            for item in data.get("turn_history") or []
        ],
    }


def _inspector_attempt(generation: dict | None) -> dict:
    if generation is None:
        return {}
    view = {
        "last_attempt": {
            key: generation[key]
            for key in ("id", "status", "stage", "api_calls", "retry_of", "retry_mode", "error")
            if generation.get(key) is not None
        }
    }
    plan = generation.get("plan")
    expression = plan.get("expression") if isinstance(plan, dict) else None
    if not isinstance(expression, dict):
        return view
    queue = expression.get("action_queue")
    if isinstance(queue, dict):
        view["last_queue"] = {
            **{key: queue[key] for key in ("stop_reason", "expansions", "pending") if key in queue},
            "micro_turns": [
                {
                    **{
                        key: row[key]
                        for key in (
                            "id", "actor_id", "kind", "target_id", "location", "world_clock", "witnesses"
                        )
                        if key in row
                    },
                    "payload": {
                        key: row[key] for key in ("caused_by", "outcome") if key in row
                    },
                }
                for row in expression.get("micro_turns") or []
            ],
            "skipped": [
                {key: row[key] for key in ("actor_id", "goal_id", "source_id", "reason") if key in row}
                for row in queue.get("skipped") or []
            ],
        }
    return view


def public_inspector(data: dict, *, scope: str = "debug") -> dict:
    state = data["state"]
    world = world_for_state(state)
    last_gen = data.get("last_generation")
    seconds = int(state.get("clock_seconds", 0)) % 86400
    clock = f"{seconds // 3600:02}:{seconds % 3600 // 60:02}:{seconds % 60:02}"

    memories_raw = state.get("memories") or {}
    actor_status = state.get("actor_status") or {}
    activities = state.get("activities") or {}
    goals_map = state.get("goals") or {}
    user_id = world["player"]["id"]
    user_loc = state["positions"][user_id]

    characters = []
    for npc_id, cfg in world["actors"].items():
        loc_id = state["positions"][npc_id]
        in_scene = loc_id == user_loc
        if scope == "player" and not in_scene:
            characters.append(
                {
                    "id": npc_id,
                    "name": cfg["name"],
                    "location": "Không rõ",
                    "location_id": "unknown",
                    "status": "unknown",
                    "activity": "",
                    "goals": [],
                    "relationships": {},
                    "knowledge": [],
                    "beliefs": [],
                    "open_questions": [],
                    "memory_count": 0,
                    "recent_memories": [],
                }
            )
            continue
        loc_name = world["locations"][loc_id]["name"]
        npc_mems = sorted(
            (
                normalize_memory(mem_id, raw, world)
                for mem_id, raw in memories_raw.items()
                if npc_id in raw.get("witnesses", [])
                and (scope != "player" or user_id in raw.get("witnesses", []))
            ),
            key=lambda mem: (-mem["turn"], mem["id"]),
        )
        knowledge_list = (
            []
            if scope == "player"
            else [
                {
                    "id": fact_id,
                    "text": world["fact_catalog"].get(fact_id, {}).get("text", fact_id),
                    "truth_status": world["fact_catalog"]
                    .get(fact_id, {})
                    .get("truth_status", "confirmed"),
                    "acquisition": rec.get("acquisition", "unknown"),
                }
                for fact_id, rec in (state.get("knowledge", {}).get(npc_id) or {}).items()
            ]
        )
        open_qs = (
            []
            if scope == "player"
            else [
                {"id": qid, "text": q["text"], "status": q["status"]}
                for qid, q in (state.get("open_questions", {}).get(npc_id) or {}).items()
            ]
        )
        characters.append(
            {
                "id": npc_id,
                "name": cfg["name"],
                "location": loc_name,
                "location_id": loc_id,
                "status": actor_status.get(npc_id, "awake"),
                "activity": activities.get(npc_id, ""),
                "goals": deepcopy(goals_map.get(npc_id, [])) if scope != "player" else [],
                "relationships": deepcopy(state["relationships"][npc_id])
                if scope != "player"
                else {},
                "emotions": deepcopy((state.get("emotions") or {}).get(npc_id, {}))
                if scope != "player"
                else {},
                "mood": deepcopy((state.get("mood") or {}).get(npc_id, {}))
                if scope != "player"
                else {},
                "needs": deepcopy((state.get("needs") or {}).get(npc_id, {}))
                if scope != "player"
                else {},
                "activity_task": deepcopy((state.get("activity_tasks") or {}).get(npc_id))
                if scope != "player"
                else None,
                "relationship_edges": {
                    k: deepcopy(v)
                    for k, v in (state.get("relationship_graph") or {}).items()
                    if k.startswith(f"{npc_id}->")
                }
                if scope != "player"
                else {},
                "knowledge": knowledge_list,
                "beliefs": deepcopy((state.get("beliefs") or {}).get(npc_id, []))
                if scope != "player"
                else [],
                "open_questions": open_qs,
                "memory_count": len(npc_mems),
                "recent_memories": [
                    {
                        "id": mem["id"],
                        "turn": mem["turn"],
                        "content": mem["content"],
                        "recall_strength": mem["recall_strength"],
                    }
                    for mem in npc_mems[:5]
                ],
            }
        )

    last_decision = []
    last_knowledge = {}
    if (
        scope == "debug"
        and last_gen
        and isinstance(last_gen.get("plan"), dict)
        and isinstance(last_gen["plan"].get("expression"), dict)
    ):
        last_decision = deepcopy(last_gen["plan"]["expression"].get("trace") or [])
        last_knowledge = deepcopy(last_gen["plan"]["expression"].get("knowledge") or {})

    return {
        "world_id": state.get("world_id", "house"),
        "genre": state.get("genre", "slice_of_life"),
        "scope": scope,
        "acc": deepcopy(state.get("acc") or default_acc_config())
        if scope != "player"
        else default_acc_config(),
        "acc_runtime": deepcopy(state.get("acc_runtime") or {"counters": {}})
        if scope == "debug"
        else {"counters": {}},
        "last_acc": deepcopy((last_gen or {}).get("metrics", {}).get("acc") or {})
        if scope == "debug"
        else {},
        "knowledge_status": get_knowledge_status(),
        "last_knowledge": last_knowledge,
        "config_versions": policy_versions_summary() if scope == "debug" else {},
        "embedding": embedding_status() if scope == "debug" else {},
        "branch_id": data["branch_id"],
        "version": data["version"],
        "clock": clock,
        "inventory": inventory_view(world, state),
        "room_items": room_items_view(world, state),
        "memory_summaries": len(state.get("memory_summaries") or []),
        "characters": characters,
        "last_decision": last_decision,
        "last_metrics": deepcopy((last_gen or {}).get("metrics") or {}) if scope == "debug" else {},
        **(_inspector_attempt(last_gen) if scope == "debug" else {}),
    }


def _message(speaker_id: str, speaker: str, text: str, kind: str) -> dict:
    return {"speaker_id": speaker_id, "speaker": speaker, "text": text, "kind": kind}


def _visible_to_player(item: dict) -> bool:
    audience = item.get("audience_ids", item.get("audience"))
    return audience is None or "user" in audience


_FORGIVE_RE_1 = re.compile(
    r"(?<!chưa )(?<!không )(?<!chẳng )(?<!đừng )(?<!khó )(?<!chưa thể )(?<!không thể )"
    r"\b(?:tôi|chị|mình|tớ|em)\s+(?:đã\s+)?(?:tha thứ|bỏ qua)\s+"
    r"(?:hết|hoàn toàn|tất cả|cho\s+(?:cậu|em|anh|bạn)\s+rồi)\b"
)
_FORGIVE_RE_2 = re.compile(
    r"(?<!chưa )(?<!không phải )(?<!chẳng )"
    r"\b(?:hết giận rồi|không còn giận(?:\s+(?:cậu|anh|em|bạn))?\s*(?:nữa)?)\b"
)
_ACCEPT_INVITE_RE = re.compile(
    r"(?<!không )(?<!chưa )\b(?:được rồi|ừ|vâng|ok)\b.{0,30}"
    r"\b(?:tôi|chị|em|mình)\s+(?:sẽ\s+)?(?:vào|đi|ra|sang)\s+(?:ngay|luôn|đây)\b"
)
_DECLINE_INVITE_RE = re.compile(
    r"\b(?:tôi|tớ|em|chị|mình)\s+(?:từ chối|không\s+(?:vào|đi|sang|ra)\s+đâu)\b"
)
_HOSPITAL_RE = re.compile(r"\b(?:nhập viện|bệnh viện|cấp cứu)\b")
_ACCEPT_CONTACT_RE = re.compile(
    r"(?<!không )(?<!chưa )(?<!đừng )(?<!thôi )"
    r"\b(?:để\s+(?:cậu|anh|em|bạn)\s+(?:nắm|ôm|kéo)|nắm\s+lấy\s+tay\s+(?:cậu|anh|em|bạn)|xích\s+lại\s+gần|kéo\s+lại\s+gần|ôm\s+lấy)\b"
)
_VULGAR_PRONOUN_RE = re.compile(r"\b(?:tao|mày|mầy)\b")


def _check_forbidden_outcomes(step: dict, folded_text: str) -> None:
    forbidden = set(step.get("forbidden_outcomes") or [])
    if not forbidden:
        return
    if "forgive_fully" in forbidden and (
        _FORGIVE_RE_1.search(folded_text) or _FORGIVE_RE_2.search(folded_text)
    ):
        raise TurnError("intent_reversal")
    if (
        "accept_physical_contact" in forbidden
        or "override_refusal" in forbidden
        or "treat_emotion_as_consent" in forbidden
    ) and _ACCEPT_CONTACT_RE.search(folded_text):
        raise TurnError("intent_reversal")
    if (
        "accept_invitation" in forbidden
        and step.get("intent") == "decline"
        and _ACCEPT_INVITE_RE.search(folded_text)
    ):
        raise TurnError("intent_reversal")
    if (
        "decline_invitation" in forbidden
        and step.get("intent") == "acknowledge"
        and _DECLINE_INVITE_RE.search(folded_text)
    ):
        raise TurnError("intent_reversal")
    if "reveal_other_facts" in forbidden:
        permitted_fact_ids = {fact["id"] for fact in step.get("facts", [])}
        if "mother_hospitalized" not in permitted_fact_ids and _HOSPITAL_RE.search(folded_text):
            raise TurnError("intent_reversal")


def _check_pronoun_consistency(step: dict, folded_text: str) -> None:
    if "người chơi" in folded_text:
        raise TurnError("pronoun_mismatch")
    pronouns = step.get("pronouns") or {}
    self_term = str(pronouns.get("self_term") or "").casefold()
    other_term = str(pronouns.get("other_term") or "").casefold()
    if {"tao", "mày", "mầy"}.isdisjoint({self_term, other_term}) and _VULGAR_PRONOUN_RE.search(
        folded_text
    ):
        raise TurnError("pronoun_mismatch")


def _check_unpermitted_fact_leaks(
    step: dict, folded_text: str, world: dict | None, state: dict | None
) -> None:
    if not world or not state:
        return
    permitted_fact_ids = {fact["id"] for fact in step.get("facts", [])}
    speaker_id = step.get("speaker_id")
    if "_known_fact_ids" in step:
        if not permitted_fact_ids.issubset(step["_known_fact_ids"]):
            raise TurnError("writer_plan_mismatch")
    else:
        permitted_fact_ids.update((state.get("knowledge") or {}).get(speaker_id, {}))
    forbidden = set(step.get("forbidden_outcomes") or [])
    for fact_id, fact_cfg in (world.get("fact_catalog") or {}).items():
        if fact_id in permitted_fact_ids:
            continue
        keywords = list(fact_cfg.get("leak_keywords") or [])
        if fact_id == "mother_hospitalized" and _HOSPITAL_RE.search(folded_text):
            raise TurnError(
                "intent_reversal" if "reveal_other_facts" in forbidden else "unpermitted_fact_leak"
            )
        for kw in keywords:
            kw_folded = normalize("NFC", str(kw)).casefold().strip()
            if kw_folded and kw_folded in folded_text:
                raise TurnError(
                    "intent_reversal"
                    if "reveal_other_facts" in forbidden
                    else "unpermitted_fact_leak"
                )


def _check_private_thought_leak(private_thoughts: list[str] | None, folded_text: str) -> None:
    for thought in private_thoughts or []:
        t_folded = normalize("NFC", str(thought)).casefold().strip()
        if len(t_folded) >= 8 and t_folded in folded_text:
            raise TurnError("private_thought_leak")


def render_batch(
    context: dict,
    written: ExpressionOutput,
    *,
    world: dict | None = None,
    state: dict | None = None,
    private_thoughts: list[str] | None = None,
) -> list[dict]:
    steps = context["steps"]
    if len(steps) != len(written.messages):
        raise TurnError("writer_plan_mismatch")
    batch = [
        _message(
            row["speaker_id"],
            row["speaker"],
            row["text"],
            row.get("kind") or ("user" if row["speaker_id"] == "user" else "system"),
        )
        for row in context.get("transcript", [])
        if _visible_to_player(row)
    ]
    thoughts = list(
        private_thoughts if private_thoughts is not None else context.get("_private_thoughts") or []
    )
    queue_rows = context.get("micro_turns") or []
    queued_speech = {row["step_id"] for row in queue_rows if row.get("step_id")}
    queue_messages = {}
    for step, msg in zip(steps, written.messages, strict=True):
        if msg.step_id != step["step_id"] or msg.speaker_id != step["speaker_id"]:
            raise TurnError("writer_plan_mismatch")
        folded = normalize("NFC", msg.text).casefold()
        _check_forbidden_outcomes(step, folded)
        _check_pronoun_consistency(step, folded)
        _check_unpermitted_fact_leaks(step, folded, world, state)
        _check_private_thought_leak(thoughts, folded)
        if _visible_to_player(step):
            # Facts and recipients are fixed in S2. The engine, not prose, renders mandatory disclosure.
            disclosure = step.get("disclosure")
            terms = step.get("disclosure_terms") or []
            covered = bool(terms) and all(
                normalize("NFC", term).casefold() in folded for term in terms
            )
            text = f"{msg.text}\n{disclosure}" if disclosure and not covered else msg.text
            message = _message(msg.speaker_id, step["speaker"], text, "npc")
            if msg.step_id in queued_speech:
                queue_messages[msg.step_id] = message
            else:
                batch.append(message)
    player_id = (world or {}).get("player", {}).get("id", "user")
    for row in queue_rows:
        if player_id not in row["witnesses"]:
            continue
        if row.get("step_id"):
            if message := queue_messages.get(row["step_id"]):
                batch.append({**message, "event_id": row["id"]})
        else:
            message = _message(row["actor_id"], row["speaker"], row["text"], "action")
            batch.append({**message, "event_id": row["id"]})
    return batch


class TurnService:
    def __init__(
        self,
        store: Store,
        backend: Backend,
        deadline: float = 65.0,
        *,
        backend_for_turn: Callable[[], Backend] | None = None,
        hooks: HookObservers | None = None,
        action_queue: ActionQueueConfig | None = None,
        decision_provider: DecisionProvider | None = None,
    ):
        self.store = store
        self.backend = backend
        self.backend_for_turn = backend_for_turn
        self.deadline = deadline
        self.hooks = {name: tuple(observers) for name, observers in (hooks or {}).items()}
        self.action_queue = action_queue
        self.decision_provider = decision_provider
        self.tasks: dict[asyncio.Task, tuple[str, str]] = {}
        self._cancelled_gens: set[str] = set()
        self._private_thoughts: dict[str, list[str]] = {}

    def submit(
        self,
        session_id: str,
        req: TurnRequest | RetryRequest | EditTurnRequest,
        retry_of: str | None = None,
        *,
        edit_of: str | None = None,
    ) -> dict:
        effective_retry_of = edit_of if edit_of is not None else retry_of
        if edit_of is not None:
            retry_mode = "full"
            recompile_acc = bool(getattr(req, "recompile_acc", False))
        else:
            retry_mode = (
                getattr(req, "mode", "expression") if retry_of is not None else "expression"
            )
            recompile_acc = (
                bool(getattr(req, "recompile_acc", False)) if retry_of is not None else False
            )

        exclude_action_ids = list(getattr(req, "exclude_action_ids", []) or [])
        decision_seed = getattr(req, "decision_seed", None)
        decision_temperature = getattr(req, "decision_temperature", None)
        ephemeral_thoughts: list[str] = []
        if edit_of is not None or isinstance(req, TurnRequest):
            if req.raw_text is not None:
                if edit_of is not None:
                    self.store.generation(session_id, edit_of)
                    base_state = self.store.base_state(session_id, edit_of)["state"]
                else:
                    base_state = self.store.snapshot_state(
                        session_id, req.branch_id, req.expected_state_version
                    )
                parsed = parse_free_text(
                    req.raw_text,
                    world_for_state(base_state),
                    base_state,
                    default_target=req.default_target,
                    private_thoughts=ephemeral_thoughts,
                )
            else:
                parsed = [segment.model_dump(exclude_none=True) for segment in (req.segments or [])]
            segments = []
            for seg in parsed:
                if seg.get("kind") != "thought" and seg.get("modality") != "thought":
                    segments.append(seg)
                elif isinstance(seg.get("text"), str) and (txt := seg["text"].strip()):
                    ephemeral_thoughts.append(txt)
        else:
            segments = []
        if not segments and (effective_retry_of is None or edit_of is not None):
            raise TurnError("no_public_intent")
        fingerprint = hashlib.sha256(
            json.dumps(
                [
                    req.branch_id,
                    req.expected_state_version,
                    effective_retry_of,
                    retry_mode,
                    recompile_acc,
                    edit_of is not None,
                    exclude_action_ids,
                    decision_seed,
                    decision_temperature,
                    segments,
                ],
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        # Hold one adapter across both stages, even if settings change mid-generation.
        backend = self.backend_for_turn() if self.backend_for_turn is not None else self.backend
        gen, created = self.store.claim(
            session_id,
            req.client_request_id,
            req.branch_id,
            req.expected_state_version,
            fingerprint,
            effective_retry_of,
            input_segments=segments
            if (effective_retry_of is None or edit_of is not None)
            else None,
            retry_mode=retry_mode,
        )
        if created:
            if ephemeral_thoughts:
                self._private_thoughts[gen["id"]] = ephemeral_thoughts
            task = asyncio.create_task(
                self._run(
                    backend,
                    session_id,
                    gen["id"],
                    segments,
                    effective_retry_of,
                    retry_mode,
                    recompile_acc,
                    is_edit=edit_of is not None,
                    exclude_action_ids=exclude_action_ids,
                    decision_seed=decision_seed,
                    decision_temperature=decision_temperature,
                )
            )
            self.tasks[task] = (session_id, gen["id"])
            task.add_done_callback(lambda done: self.tasks.pop(done, None))
        return gen

    async def cancel(self, session_id: str, gen_id: str) -> dict:
        gen = self.store.generation(session_id, gen_id)
        if gen["status"] != "running":
            raise StoreError("generation_not_running", 409, "Generation is not running.")
        self._cancelled_gens.add(gen_id)
        try:
            matching = [task for task, pair in self.tasks.items() if pair == (session_id, gen_id)]
            for task in matching:
                task.cancel()
            if matching:
                await asyncio.gather(*matching, return_exceptions=True)
            if self.store.generation(session_id, gen_id)["status"] == "running":
                return self.store.fail(session_id, gen_id, "cancelled")
            return self.store.generation(session_id, gen_id)
        finally:
            self._cancelled_gens.discard(gen_id)
            self._private_thoughts.pop(gen_id, None)

    async def close(self) -> None:
        inflight = self.tasks.copy()
        for task in inflight:
            task.cancel()
        if inflight:
            await asyncio.gather(*inflight, return_exceptions=True)
        # A task cancelled before its first instruction cannot handle cancellation itself.
        for session_id, gen_id in inflight.values():
            self._private_thoughts.pop(gen_id, None)
            if self.store.generation(session_id, gen_id)["status"] == "running":
                self.store.fail(session_id, gen_id, "interrupted")

    async def _run(
        self,
        backend: Backend,
        session_id: str,
        gen_id: str,
        segments: list[dict],
        retry_of: str | None,
        retry_mode: str = "expression",
        recompile_acc: bool = False,
        *,
        is_edit: bool = False,
        exclude_action_ids: list[str] | None = None,
        decision_seed: int | None = None,
        decision_temperature: float | None = None,
    ) -> None:
        guard = APIBudgetGuard(load_engine_config()["api_budget"]["max_llm_calls_per_generation"])
        mark = monotonic()
        stage = "queued"
        lifecycle = {"stages": [], "hooks": []}
        metrics: dict = {"lifecycle": lifecycle}
        budget_metrics: dict = {}
        phase = "TURN_START"
        active_decision_provider = self.decision_provider

        def report(next_stage: str) -> None:
            nonlocal stage
            stage = next_stage
            metrics["elapsed_ms"] = int((monotonic() - mark) * 1000)
            if budget_metrics:
                metrics["budget"] = dict(budget_metrics)
            self.store.progress(
                session_id, gen_id, stage=stage, api_calls=guard.calls, metrics=metrics
            )

        def advance(next_phase: str, next_stage: str | None = None) -> None:
            nonlocal phase
            phase = next_phase
            lifecycle["stages"].append(phase)
            report(next_stage or stage)

        async def apply_queue(
            state: dict, expression: dict, config: ActionQueueConfig | None, use_provider: bool
        ) -> None:
            if config is None:
                return
            if use_provider and active_decision_provider is None:
                raise TurnError("decision_provider_unavailable")
            await run_action_queue(
                state,
                expression,
                config,
                active_decision_provider if use_provider else None,
                metrics.setdefault("decision_provider", {}),
                lambda: report("decision"),
            )

        def hook(name: HookName, action: dict | None = None) -> None:
            metadata = action or {}
            notice = HookNotice(
                session_id,
                gen_id,
                phase,
                metadata.get("id"),
                metadata.get("kind"),
                metadata.get("outcome"),
            )
            lifecycle["hooks"].append(
                {
                    "name": name,
                    "stage": phase,
                    **(
                        {"action_id": notice.action_id, "kind": notice.action_kind}
                        if notice.action_id
                        else {}
                    ),
                    **({"outcome": notice.outcome} if notice.outcome else {}),
                }
            )
            for observer in self.hooks.get(name, ()):
                observer(notice)

        code = "internal_error"
        try:
            async with asyncio.timeout(self.deadline):
                ephemeral_thoughts = self._private_thoughts.pop(gen_id, [])
                snapshot = self.store.base_checkpoint(session_id, gen_id)
                base = snapshot["state"]
                source = self.store.generation(session_id, retry_of) if retry_of else {}
                if isinstance(backend, (HostedProvider, MockBackend)):
                    saved_versions = (
                        None
                        if is_edit
                        else (
                            (source.get("plan") or {}).get("prompt_versions")
                            or (source.get("metrics") or {}).get("prompt_versions")
                        )
                    )
                    backend, versions = backend.pin_prompts(saved_versions)
                    metrics["prompt_versions"] = versions
                    metrics["prompt_version_source"] = (
                        "checkpoint"
                        if saved_versions
                        else "legacy_current"
                        if retry_of and not is_edit
                        else "profile"
                    )
                if active_decision_provider is None:
                    active_decision_provider = getattr(backend, "decision_provider", None)
                advance("TURN_START")
                session_snap = self.store.session(session_id)
                active_branch_id = session_snap["branch_id"]
                active_acc = session_snap["state"].get("acc")
                if retry_of is None or retry_mode == "full":
                    advance("INPUT_RECEIVED")
                    effective_segments = segments
                    if retry_of is not None:
                        saved = self.store.generation(session_id, gen_id)
                        effective_segments = saved.get("input_segments")
                        if not effective_segments:
                            raise TurnError("retry_unavailable")
                    advance("CONTEXT_BUILD")
                    retrieval = metrics["memory_retrieval"] = []
                    memory_ranker = self.store.memory_index.for_snapshot(
                        snapshot["branch_id"],
                        snapshot["version"],
                        base,
                        world_for_state(base),
                        trace=retrieval,
                    )
                    if retry_of is not None and recompile_acc and active_acc is not None:
                        base["acc"] = deepcopy(active_acc)
                    projected, cognitive_context = project_turn(
                        base,
                        effective_segments,
                        branch_id=active_branch_id,
                        memory_ranker=memory_ranker,
                        action_observer=hook,
                        living_events=bool(self.action_queue and self.action_queue.generalized),
                    )
                    if cognitive_context["actors"] or cognitive_context.get("entity_requests"):
                        advance("BEFORE_COGNITION")
                        budgeted_cog, cog_budget = apply_cognition_budget(cognitive_context)
                        budget_metrics.update(cog_budget)
                        hook("before_cognition")
                        guard.reserve()
                        advance("COGNITION", "cognition")
                        reply = await backend.cognize(budgeted_cog)
                        metrics["cognition"] = _metrics(reply.metrics)
                        advance("AFTER_COGNITION", "decision")
                        hook("after_cognition")
                        proposal = CognitiveProposal.model_validate(reply.payload).model_dump()
                    else:
                        advance("AFTER_COGNITION", "decision")
                        proposal = {"candidates": []}
                    validate_cognition(projected, proposal)
                    self.store.save_cognition_checkpoint(
                        session_id,
                        gen_id,
                        {
                            "projected": projected,
                            "proposal": proposal,
                            "acc_cognition_hash": cognition_acc_hash(base.get("acc") or {}),
                            "prompt_versions": metrics.get("prompt_versions"),
                            **(
                                {
                                    "action_queue_config": self.action_queue.model_dump(mode="json"),
                                    "action_queue_uses_provider": active_decision_provider is not None,
                                }
                                if self.action_queue is not None else {}
                            ),
                        },
                    )
                    advance("SIMULATION", "decision")
                    new_state, expression = plan_turn(
                        projected, cognitive_context, proposal, memory_ranker=memory_ranker,
                        defer_dialogue=bool(self.action_queue and self.action_queue.generalized),
                    )
                    await apply_queue(
                        new_state, expression, self.action_queue, active_decision_provider is not None
                    )
                    plan = {
                        "state": new_state,
                        "expression": expression,
                        "proposal": proposal,
                        "acc_cognition_hash": cognition_acc_hash(base.get("acc") or {}),
                        "prompt_versions": metrics.get("prompt_versions"),
                    }
                    self.store.save_plan(session_id, gen_id, plan)
                elif retry_mode == "decision":
                    saved = self.store.generation(session_id, gen_id)
                    old_plan = source.get("plan") or {}
                    checkpoint = self.store.cognition_checkpoint(session_id, gen_id)
                    queue_config = (checkpoint or {}).get("action_queue_config")
                    retry_queue = (
                        ActionQueueConfig.model_validate_json(json.dumps(queue_config))
                        if queue_config else None
                    )
                    effective_segments = saved.get("input_segments")
                    if checkpoint is None and (
                        not effective_segments or "proposal" not in old_plan
                    ):
                        raise TurnError("retry_unavailable")
                    retrieval = metrics["memory_retrieval"] = []
                    memory_ranker = self.store.memory_index.for_snapshot(
                        snapshot["branch_id"],
                        snapshot["version"],
                        base,
                        world_for_state(base),
                        trace=retrieval,
                    )
                    old_hash = (checkpoint or old_plan).get("acc_cognition_hash", "")
                    if recompile_acc:
                        current_acc = active_acc or default_acc_config()
                        if cognition_acc_hash(current_acc) != old_hash:
                            raise TurnError("acc_cognition_invalidated")
                        base["acc"] = deepcopy(current_acc)
                    elif (
                        isinstance(old_plan.get("state"), dict)
                        and old_plan["state"].get("acc") is not None
                    ):
                        base["acc"] = deepcopy(old_plan["state"]["acc"])
                    if checkpoint is not None:
                        projected = checkpoint["projected"]
                        if recompile_acc:
                            projected["acc"] = deepcopy(base["acc"])
                        proposal = checkpoint["proposal"]
                        cognitive_context = {}
                    else:
                        advance("CONTEXT_BUILD")
                        projected, cognitive_context = project_turn(
                            base,
                            effective_segments,
                            branch_id=active_branch_id,
                            memory_ranker=memory_ranker,
                            action_observer=hook,
                        )
                        proposal = old_plan["proposal"]
                    advance("SIMULATION", "decision")
                    excludes = list(exclude_action_ids or [])
                    if not excludes:
                        excludes = [
                            f"{st['speaker_id']}:{st['intent']}"
                            for st in (old_plan.get("expression") or {}).get("steps") or []
                        ]
                    eff_seed = (
                        decision_seed
                        if decision_seed is not None
                        else int(hashlib.sha256(gen_id.encode()).hexdigest()[:8], 16)
                    )
                    new_state, expression = plan_turn(
                        projected,
                        cognitive_context,
                        proposal,
                        exclude_action_ids=excludes,
                        decision_seed=eff_seed,
                        decision_temperature=decision_temperature,
                        memory_ranker=memory_ranker,
                        defer_dialogue=bool(retry_queue and retry_queue.generalized),
                    )
                    if retry_queue is not None:
                        await apply_queue(
                            new_state,
                            expression,
                            retry_queue,
                            bool(checkpoint.get("action_queue_uses_provider")),
                        )
                    if expression.get("decision_meta"):
                        metrics["decision"] = expression["decision_meta"]
                    plan = {
                        "state": new_state,
                        "expression": expression,
                        "proposal": proposal,
                        "acc_cognition_hash": old_hash,
                        "prompt_versions": metrics.get("prompt_versions"),
                    }
                    self.store.save_plan(session_id, gen_id, plan)
                else:
                    plan = self.store.generation(session_id, gen_id).get("plan")
                    if not plan or not can_reuse_reply_audiences(
                        base, plan["state"], plan["expression"]
                    ):
                        # Decision/full retries rebuild the plan from their original checkpoint.
                        raise TurnError("retry_unavailable")

                advance("BEFORE_EXPRESSION")
                # Only settled, scoped steps go to the writer.
                expression = plan["expression"]
                if "action_queue" in expression and "decision_provider" not in metrics:
                    metrics["decision_provider"] = {
                        "requests": 0, "sequential_rounds": 0, "causal_round_depth": 0,
                        "elapsed_ms": 0.0, "batches": [], "reused_plan": True, "fallback_used": False,
                    }
                if kn := expression.get("knowledge"):
                    metrics["knowledge"] = {
                        k: v
                        for k, v in kn.items()
                        if k
                        in {
                            "knowledge_version",
                            "policy_version",
                            "genre",
                            "retrieved_reference_ids",
                            "reference_tokens_est",
                        }
                    }
                acc_for_expression = plan["state"].get("acc") or default_acc_config()
                if retry_of is not None and retry_mode == "expression" and recompile_acc:
                    active_acc = (
                        self.store.session(session_id)["state"].get("acc") or default_acc_config()
                    )
                    if cognition_acc_hash(active_acc) != plan.get("acc_cognition_hash", ""):
                        raise TurnError("acc_cognition_invalidated")
                    acc_for_expression = active_acc

                raw_writer_context = {
                    "steps": [
                        {
                            k: deepcopy(v)
                            for k, v in step.items()
                            if k not in {"disclosure", "disclosure_terms", "acc_context", "_known_fact_ids"}
                        }
                        for step in expression["steps"]
                    ]
                }
                if expression.get("micro_turns"):
                    writer_event_fields = {
                        "id", "actor_id", "kind", "target_id", "caused_by", "outcome",
                        "witnesses", "world_clock", "location", "text", "step_id",
                    }
                    raw_writer_context["ordered_micro_turns"] = [
                        {key: value for key, value in row.items() if key in writer_event_fields}
                        for row in expression["micro_turns"]
                        if "user" in row["witnesses"]
                    ]
                compiled_exp = None
                if (
                    acc_for_expression.get("enabled")
                    and raw_writer_context["steps"]
                    and not expression.get("micro_turns")
                ):
                    step_state = plan["state"]
                    step_world = world_for_state(step_state)
                    max_scan = int(
                        (acc_for_expression.get("limits") or {}).get(
                            "max_scan_events", DEFAULT_ACC_LIMITS["max_scan_events"]
                        )
                    )
                    auth_exp: dict[str, dict] = {}
                    for st in expression["steps"]:
                        sid_actor = st["speaker_id"]
                        text_bits = []
                        if heard := st.get("heard_speech"):
                            text_bits.append(str(heard.get("text", "")))
                        text_bits.extend(str(mem) for mem in (st.get("memories") or [])[:max_scan])
                        entities = (
                            {sid_actor}
                            | set((step_state.get("knowledge") or {}).get(sid_actor, {}).keys())
                            | {str(f.get("id", "")) for f in (st.get("facts") or [])}
                        )
                        auth_exp[sid_actor] = {
                            "text": " ".join(text_bits),
                            "entities": entities,
                            "location": step_state["positions"].get(sid_actor, ""),
                            "speaker_id": sid_actor,
                            "action": st.get("intent"),
                        }
                    compiled_exp = compile_acc_stage(
                        step_world,
                        step_state,
                        stage="expression",
                        authorized_by_actor=auth_exp,
                        branch_id=active_branch_id,
                        acc_override=acc_for_expression,
                    )
                    for st in raw_writer_context["steps"]:
                        if acc_items := compiled_exp["per_actor"].get(st["speaker_id"]):
                            st["acc_context"] = acc_items

                acc_cog_meta = expression.get("acc_cognition") or {}
                if acc_cog_meta.get("enabled") or (compiled_exp and compiled_exp.get("enabled")):
                    cog_ids = list(acc_cog_meta.get("active_entry_ids") or [])
                    exp_ids = list((compiled_exp or {}).get("active_entry_ids") or [])
                    metrics["acc"] = {
                        "enabled": True,
                        "mode": str(
                            (compiled_exp or acc_cog_meta).get(
                                "mode", acc_for_expression.get("mode")
                            )
                        ),
                        "profile_version": int(acc_for_expression.get("profile_version", 1)),
                        "cognition_hash": str(plan.get("acc_cognition_hash") or ""),
                        "cognition_tokens_est": int(acc_cog_meta.get("tokens_est", 0)),
                        "expression_tokens_est": int((compiled_exp or {}).get("tokens_est", 0)),
                        "active_entry_ids": list(dict.fromkeys([*cog_ids, *exp_ids])),
                        "context_hash": str((compiled_exp or {}).get("context_hash") or ""),
                        "cognition_trace": deepcopy(acc_cog_meta.get("trace") or {}),
                        "expression_trace": deepcopy((compiled_exp or {}).get("trace") or {}),
                    }

                writer_context, exp_budget = apply_expression_budget(raw_writer_context)
                if expression["steps"]:
                    budget_metrics["expression_tokens_est"] = exp_budget["expression_tokens_est"]
                    budget_metrics["trimmed_layers"] = (
                        budget_metrics.get("trimmed_layers", 0) + exp_budget["trimmed_layers"]
                    )
                    hook("before_expression")
                    guard.reserve()
                    advance("EXPRESSION", "expression")
                    reply = await backend.express(writer_context)
                    metrics["expression"] = _metrics(reply.metrics)
                    advance("AFTER_EXPRESSION", "validation")
                    hook("after_expression")
                    written = ExpressionOutput.model_validate(reply.payload)
                else:
                    advance("AFTER_EXPRESSION", "validation")
                    written = ExpressionOutput(messages=[])
                batch = render_batch(
                    expression,
                    written,
                    world=world_for_state(plan["state"]),
                    state=plan["state"],
                    private_thoughts=ephemeral_thoughts,
                )
                committed_state = deepcopy(plan["state"])
                if retry_of is not None and recompile_acc:
                    committed_state["acc"] = deepcopy(acc_for_expression)
                cog_updates = acc_cog_meta.get("updated_counters")
                exp_updates = (compiled_exp or {}).get("updated_counters")
                if cog_updates is None and acc_cog_meta.get("next_counters"):
                    cog_updates = acc_cog_meta["next_counters"]
                if exp_updates is None and compiled_exp and compiled_exp.get("next_counters"):
                    exp_updates = compiled_exp["next_counters"]
                if cog_updates or exp_updates:
                    counters = committed_state.setdefault("acc_runtime", {}).setdefault(
                        "counters", {}
                    )
                    for updates in (cog_updates or {}, exp_updates or {}):
                        for eid, cdata in updates.items():
                            counters[eid] = deepcopy(cdata)
                visible_npc_texts = [item["text"] for item in batch if item["kind"] == "npc"]
                visible_idx = 0
                npc_texts: dict[str, str] = {}
                for step, msg in zip(expression["steps"], written.messages, strict=True):
                    if _visible_to_player(step):
                        npc_texts[step["step_id"]] = visible_npc_texts[visible_idx]
                        visible_idx += 1
                    else:
                        npc_texts[step["step_id"]] = msg.text
                base_clock = int(base.get("clock_seconds", 0))
                end_clock = int(committed_state.get("clock_seconds", 0))
                elapsed_seconds = end_clock - base_clock
                world = world_for_state(committed_state)
                ensure_simulation_state(world, committed_state)
                commit_events = list(expression.get("commit_events") or [])
                queue_event_ids = {row["id"] for row in expression.get("micro_turns") or []}
                for step in expression["steps"]:
                    if step["step_id"] in queue_event_ids:
                        continue
                    speaker_id = step["speaker_id"]
                    commit_events.append(
                        {
                            "id": step["step_id"],
                            "turn": committed_state["turn"],
                            "world_clock": end_clock,
                            "actor_id": speaker_id,
                            "kind": "npc_say",
                            "location": committed_state["positions"].get(speaker_id, ""),
                            "payload": {
                                "channel": "speech",
                                "modality": "performed",
                                "intent": step.get("intent"),
                                "target_id": (step.get("pronouns") or {}).get("target_id", "user"),
                            },
                            "witnesses": list(
                                dict.fromkeys([speaker_id, *(step.get("audience_ids") or [])])
                            ),
                        }
                    )

                def reduce_npc_speech(event: SemanticEvent) -> None:
                    if event.id in queue_event_ids:
                        return
                    if text_spoken := npc_texts.get(event.id):
                        propagate_npc_beliefs(
                            world,
                            committed_state,
                            speaker_id=event.actor_id,
                            audience_ids=event.witnesses,
                            step_id=event.id,
                            text=text_spoken,
                        )

                advance("STATE_COMMIT")
                hook("before_commit")
                if committed_state["turn"] != base["turn"] + 1 or elapsed_seconds < 0:
                    raise TurnError("invalid_state_delta")
                held_items = [
                    item
                    for items in committed_state.get("inventory", {}).values()
                    for item in items
                ]
                if len(held_items) != len(set(held_items)) or set(held_items).intersection(
                    committed_state.get("item_locations", {})
                ):
                    raise TurnError("invalid_state_delta")
                bus = EventBus(
                    commit_events,
                    turn=committed_state["turn"],
                    base_clock=base_clock,
                    end_clock=end_clock,
                )
                bus.dispatch({"npc_say": reduce_npc_speech})
                recalled_ids = [
                    mid
                    for mids in (expression.get("memory_ids") or {}).values()
                    for mid in mids
                    if isinstance(mid, str) and not mid.startswith("mem_sum_")
                ]
                reinforce_memories(committed_state, recalled_ids)
                record_turn_memories(
                    world,
                    committed_state,
                    user_entries=expression.get("user_entries") or [],
                    npc_steps=expression["steps"],
                    npc_texts=npc_texts,
                )
                apply_emotion_decay(world, committed_state, elapsed_seconds)
                advance_needs(committed_state, elapsed_seconds)
                advance_development(world, committed_state, bus.events)
                apply_memory_decay(committed_state, elapsed_seconds)
                compress_old_memories(committed_state)
                advance_gameplay_plugins(
                    world, committed_state, [event.model_dump() for event in bus.events]
                )
                self.store.finish(
                    session_id,
                    gen_id,
                    committed_state,
                    batch,
                    events=bus.events,
                    base_version=snapshot["version"],
                )
                try:
                    hook("after_commit")
                except Exception as exc:  # noqa: BLE001 - observers cannot undo S3
                    log.error("After-commit hook failed for %s (%s)", gen_id, type(exc).__name__)
                lifecycle["stages"].append("TURN_END")
                metrics["elapsed_ms"] = int((monotonic() - mark) * 1000)
                try:
                    self.store.complete_lifecycle(session_id, gen_id, metrics)
                except Exception as exc:  # noqa: BLE001 - S3 is already durable
                    log.error("Could not save final lifecycle %s (%s)", gen_id, type(exc).__name__)
                return
        except asyncio.CancelledError:
            code = "cancelled" if gen_id in self._cancelled_gens else "interrupted"
        except TimeoutError:
            code = "timeout"
        except ValidationError:
            code = "invalid_cognition" if stage == "decision" else "invalid_expression"
        except ProviderError as exc:
            code = exc.code
            metrics[stage] = _metrics(getattr(exc, "metrics", None) or {})
        except (TurnError, StoreError) as exc:
            code = exc.code
        except ValueError as exc:
            code = getattr(
                exc, "code", "invalid_proposal" if stage == "decision" else "invalid_intent"
            )
        except Exception as exc:  # noqa: BLE001 - redact exception content at the generation boundary
            # Avoid logging exception messages that may contain provider payloads.
            log.error("Generation %s stopped at %s (%s)", gen_id, stage, type(exc).__name__)
        finally:
            self._private_thoughts.pop(gen_id, None)
        try:
            advance("TURN_END")
        except Exception as exc:  # noqa: BLE001 - failure must still release the generation claim
            log.error("Could not save final progress %s (%s)", gen_id, type(exc).__name__)
        try:
            self.store.fail(session_id, gen_id, code)
        except Exception as exc:  # noqa: BLE001 - redact exception content at the generation boundary
            log.error("Could not finalize generation %s (%s)", gen_id, type(exc).__name__)
