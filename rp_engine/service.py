import asyncio
import hashlib
import json
import logging
import math
import re
from copy import deepcopy
from time import monotonic
from typing import Protocol
from unicodedata import normalize

from pydantic import ValidationError

from .contracts import CognitiveProposal, ExpressionOutput, RetryRequest, TurnRequest
from .memory import apply_memory_decay, normalize_memory, record_turn_memories
from .parser import parse_free_text
from .providers import ModelResult as Result
from .providers import ProviderError
from .store import Store, StoreError
from .world import _world, mock_proposal, plan_turn, project_turn, public_scene

log = logging.getLogger(__name__)


class Backend(Protocol):
    async def cognize(self, context: dict) -> Result: ...
    async def express(self, context: dict) -> Result: ...


class MockBackend:
    """Two deterministic stages; never sends network requests."""

    async def cognize(self, context: dict) -> Result:
        await asyncio.sleep(0.04)
        return Result(mock_proposal(context), {"provider": "mock", "model_id": "mock-cognition"})

    async def express(self, context: dict) -> Result:
        await asyncio.sleep(0.06)
        messages = []
        for step in context["steps"]:
            pronouns = step.get("pronouns") or {}
            self_term = pronouns.get("self_term", "mình")
            other_term = pronouns.get("other_term", "bạn")
            text_by_intent = {
                "acknowledge": f"Ừ, {self_term} nghe rồi.",
                "explain": f"Chuyện là thế này, {other_term} ạ.",
                "ask": f"Có chuyện gì vậy {other_term}? Nói cho {self_term} hiểu với.",
                "respond": f"{self_term.capitalize()} đang nghe đây.",
                "decline": f"Chưa đâu. Cho {self_term} thêm chút thời gian nhé.",
                "reassure": f"Nghe vậy {self_term} yên tâm hơn rồi.",
                "listen": f"Ừ, {self_term} nghe đây.",
            }
            messages.append(
                {
                    "step_id": step["step_id"],
                    "speaker_id": step["speaker_id"],
                    "text": text_by_intent[step["intent"]],
                }
            )
        return Result({"messages": messages}, {"provider": "mock", "model_id": "mock-gemma"})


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
        "route",
        "mode",
        "output_mode",
        "output_format",
        "latency_ms",
        "elapsed_ms",
        "cost",
        "cost_usd",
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
        return bool(plan["expression"].get("steps"))
    return bool(plan)


def public_generation(gen: dict | None) -> dict | None:
    if gen is None:
        return None
    return {
        "id": gen["id"],
        "status": gen["status"],
        "stage": gen["stage"],
        "api_calls": gen["api_calls"],
        "error": gen.get("error"),
        "can_retry": _has_retryable_plan(gen.get("plan"))
        and gen["status"] in {"committed", "failed"},
        "elapsed_ms": (gen.get("metrics") or {}).get("elapsed_ms"),
        "metrics": gen.get("metrics") or {},
    }


def public_session(data: dict) -> dict:
    return {
        "id": data["id"],
        "scenario": data["scenario"],
        "branch_id": data["branch_id"],
        "version": data["version"],
        "scene": public_scene(data["state"]),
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
                "retry_of": item["retry_of"],
            }
            for item in data.get("turn_history") or []
        ],
    }


def public_inspector(data: dict) -> dict:
    state = data["state"]
    world = _world()
    last_gen = data.get("last_generation")
    seconds = int(state.get("clock_seconds", 0)) % 86400
    clock = f"{seconds // 3600:02}:{seconds % 3600 // 60:02}:{seconds % 60:02}"

    memories_raw = state.get("memories") or {}
    characters = []
    for npc_id, cfg in world["actors"].items():
        loc_id = state["positions"][npc_id]
        loc_name = world["locations"][loc_id]["name"]
        npc_mems = sorted(
            (
                normalize_memory(mem_id, raw, world)
                for mem_id, raw in memories_raw.items()
                if npc_id in raw.get("witnesses", [])
            ),
            key=lambda mem: (-mem["turn"], mem["id"]),
        )
        knowledge_list = [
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
        open_qs = [
            {"id": qid, "text": q["text"], "status": q["status"]}
            for qid, q in (state.get("open_questions", {}).get(npc_id) or {}).items()
        ]
        characters.append(
            {
                "id": npc_id,
                "name": cfg["name"],
                "location": loc_name,
                "location_id": loc_id,
                "relationships": deepcopy(state["relationships"][npc_id]),
                "knowledge": knowledge_list,
                "beliefs": deepcopy((state.get("beliefs") or {}).get(npc_id, [])),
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
    if (
        last_gen
        and isinstance(last_gen.get("plan"), dict)
        and isinstance(last_gen["plan"].get("expression"), dict)
    ):
        last_decision = deepcopy(last_gen["plan"]["expression"].get("trace") or [])

    return {
        "branch_id": data["branch_id"],
        "version": data["version"],
        "clock": clock,
        "characters": characters,
        "last_decision": last_decision,
        "last_metrics": deepcopy((last_gen or {}).get("metrics") or {}),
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


def _check_forbidden_outcomes(step: dict, folded_text: str) -> None:
    forbidden = set(step.get("forbidden_outcomes") or [])
    if not forbidden:
        return
    if "forgive_fully" in forbidden and (
        _FORGIVE_RE_1.search(folded_text) or _FORGIVE_RE_2.search(folded_text)
    ):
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


def render_batch(context: dict, written: ExpressionOutput) -> list[dict]:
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
    for step, msg in zip(steps, written.messages, strict=True):
        if msg.step_id != step["step_id"] or msg.speaker_id != step["speaker_id"]:
            raise TurnError("writer_plan_mismatch")
        folded = normalize("NFC", msg.text).casefold()
        _check_forbidden_outcomes(step, folded)
        if _visible_to_player(step):
            # Facts and recipients are fixed in S2. The engine, not prose, renders mandatory disclosure.
            disclosure = step.get("disclosure")
            terms = step.get("disclosure_terms") or []
            covered = bool(terms) and all(
                normalize("NFC", term).casefold() in folded for term in terms
            )
            text = f"{msg.text}\n{disclosure}" if disclosure and not covered else msg.text
            batch.append(_message(msg.speaker_id, step["speaker"], text, "npc"))
    return batch


class TurnService:
    def __init__(self, store: Store, backend: Backend, deadline: float = 65.0):
        self.store = store
        self.backend = backend
        self.deadline = deadline
        self.tasks: dict[asyncio.Task, tuple[str, str]] = {}

    def submit(
        self, session_id: str, req: TurnRequest | RetryRequest, retry_of: str | None = None
    ) -> dict:
        if isinstance(req, TurnRequest):
            if req.raw_text is not None:
                base_state = self.store.snapshot_state(
                    session_id, req.branch_id, req.expected_state_version
                )
                segments = parse_free_text(
                    req.raw_text, _world(), base_state, default_target=req.default_target
                )
            else:
                segments = [
                    segment.model_dump(exclude_none=True)
                    for segment in (req.segments or [])
                    if segment.kind != "thought"
                ]
        else:
            segments = []
        if not segments and retry_of is None:
            raise TurnError("no_public_intent")
        fingerprint = hashlib.sha256(
            json.dumps(
                [req.branch_id, req.expected_state_version, retry_of, segments],
                sort_keys=True,
                ensure_ascii=False,
            ).encode()
        ).hexdigest()
        gen, created = self.store.claim(
            session_id,
            req.client_request_id,
            req.branch_id,
            req.expected_state_version,
            fingerprint,
            retry_of,
        )
        if created:
            task = asyncio.create_task(self._run(session_id, gen["id"], segments, retry_of))
            self.tasks[task] = (session_id, gen["id"])
            task.add_done_callback(lambda done: self.tasks.pop(done, None))
        return gen

    async def close(self) -> None:
        inflight = self.tasks.copy()
        for task in inflight:
            task.cancel()
        if inflight:
            await asyncio.gather(*inflight, return_exceptions=True)
        # A task cancelled before its first instruction cannot handle cancellation itself.
        for session_id, gen_id in inflight.values():
            if self.store.generation(session_id, gen_id)["status"] == "running":
                self.store.fail(session_id, gen_id, "interrupted")

    async def _run(
        self, session_id: str, gen_id: str, segments: list[dict], retry_of: str | None
    ) -> None:
        calls = 0
        mark = monotonic()
        stage = "queued"
        metrics: dict = {}

        def report(next_stage: str) -> None:
            nonlocal stage
            stage = next_stage
            metrics["elapsed_ms"] = int((monotonic() - mark) * 1000)
            self.store.progress(session_id, gen_id, stage=stage, api_calls=calls, metrics=metrics)

        code = "internal_error"
        try:
            async with asyncio.timeout(self.deadline):
                if retry_of is None:
                    base = self.store.base_state(session_id, gen_id)["state"]
                    projected, cognitive_context = project_turn(base, segments)
                    if cognitive_context["actors"]:
                        calls += 1
                        report("cognition")
                        reply = await self.backend.cognize(cognitive_context)
                        metrics["cognition"] = _metrics(reply.metrics)
                        report("decision")
                        proposal = CognitiveProposal.model_validate(reply.payload).model_dump()
                    else:
                        report("decision")
                        proposal = {"candidates": []}
                    new_state, expression = plan_turn(projected, cognitive_context, proposal)
                    plan = {"state": new_state, "expression": expression}
                    self.store.save_plan(session_id, gen_id, plan)
                else:
                    plan = self.store.generation(session_id, gen_id).get("plan")
                    if not plan:
                        raise TurnError("retry_unavailable")

                # No transcript, full world payload, or deterministic disclosure sent to writer.
                expression = plan["expression"]
                writer_context = {
                    "steps": [
                        {
                            k: deepcopy(v)
                            for k, v in step.items()
                            if k not in {"disclosure", "disclosure_terms"}
                        }
                        for step in expression["steps"]
                    ]
                }
                if expression["steps"]:
                    calls += 1
                    report("expression")
                    reply = await self.backend.express(writer_context)
                    metrics["expression"] = _metrics(reply.metrics)
                    report("validation")
                    written = ExpressionOutput.model_validate(reply.payload)
                else:
                    report("validation")
                    written = ExpressionOutput(messages=[])
                batch = render_batch(expression, written)
                committed_state = deepcopy(plan["state"])
                visible_npc_texts = [item["text"] for item in batch if item["kind"] == "npc"]
                visible_idx = 0
                npc_texts: dict[str, str] = {}
                for step, msg in zip(expression["steps"], written.messages, strict=True):
                    if _visible_to_player(step):
                        npc_texts[step["step_id"]] = visible_npc_texts[visible_idx]
                        visible_idx += 1
                    else:
                        npc_texts[step["step_id"]] = msg.text
                base_clock = int(
                    self.store.base_state(session_id, gen_id)["state"].get("clock_seconds", 0)
                )
                elapsed_seconds = max(0, int(committed_state.get("clock_seconds", 0)) - base_clock)
                record_turn_memories(
                    _world(),
                    committed_state,
                    user_entries=expression.get("user_entries") or [],
                    npc_steps=expression["steps"],
                    npc_texts=npc_texts,
                )
                apply_memory_decay(committed_state, elapsed_seconds)
                self.store.finish(session_id, gen_id, committed_state, batch)
                return
        except asyncio.CancelledError:
            code = "interrupted"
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
        try:
            report(stage)
        except Exception as exc:  # noqa: BLE001 - failure must still release the generation claim
            log.error("Could not save final progress %s (%s)", gen_id, type(exc).__name__)
        try:
            self.store.fail(session_id, gen_id, code)
        except Exception as exc:  # noqa: BLE001 - redact exception content at the generation boundary
            log.error("Could not finalize generation %s (%s)", gen_id, type(exc).__name__)
