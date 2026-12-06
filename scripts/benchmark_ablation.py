"""Mock ablation collaborators. No API or runtime configuration enables these baselines."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
from contextlib import ExitStack
from copy import deepcopy
from time import monotonic
from unittest.mock import patch

import rp_engine.world as runtime
from rp_engine import service
from rp_engine.budget import apply_cognition_budget, apply_expression_budget, approx_tokens
from rp_engine.config import load_engine_config
from rp_engine.decision import compute_utility
from rp_engine.knowledge import (
    _actor_pragmatic_appraisal,
    _compact_contrastive,
    _compact_record,
    get_genre_profile,
    load_knowledge_bundle,
)
from rp_engine.memory import fold_vi
from rp_engine.providers import _COGNITION, _EXPRESSION, ModelResult, ProviderError
from rp_engine.service import MockBackend
from rp_engine.worlds import load_world

CORE_CONFIGS = (
    ("core_1", "Gemma standalone", ("writer_direct",)),
    ("core_2", "DeepSeek standalone", ("cognition_and_expression",)),
    ("core_3", "DeepSeek + Gemma", ("cognition_direct", "expression")),
    ("core_4", "DeepSeek + Gemma + Utility AI", ("cognition_direct", "expression")),
    ("core_5", "Full Stateful Engine", ("cognition", "expression")),
)
L7_CONFIGS = (
    ("A", "V1 without Level 7"),
    ("B", "A + Genrebook and Culturebook"),
    ("C", "B + Situationbook and contrastive examples"),
    ("D", "C + Appraisal Profile and Appraisal Engine"),
    ("E", "D + full Cognitive Knowledge Router"),
)

_BASELINE_PROMPTS = {
    "writer_direct": "Write Vietnamese NPC dialogue directly from the cast and player input.",
    "cognition_and_expression": "Interpret the input and write Vietnamese NPC dialogue in one result.",
    "cognition_direct": "Propose candidate NPC intents, speaker IDs and preference scores.",
}


def profile_for(*stages):
    profiles = {}
    for stage in stages:
        writer = stage in {"expression", "writer_direct"}
        model = "mock-gemma" if writer else "mock-cognition"
        contract = _EXPRESSION if writer else _COGNITION
        prompt = _BASELINE_PROMPTS.get(stage) or contract.output_instruction("json")
        profiles[stage] = {
            "provider": "mock",
            "model_id": model,
            "historical_role": "Gemma" if writer else "DeepSeek",
            "route": None,
            "output_mode": "structured_mock",
            "reasoning": None,
            "prompt_version": hashlib.sha256(prompt.encode()).hexdigest()[:16],
        }
    return profiles


class CallTrace:
    def reset(self):
        self.events = []
        self.calls = []
        self.steps = []
        self.written = []

    def event(self, component, **details):
        self.events.append({"component": component, **details})

    async def invoke(self, stage, operation, context):
        if len(self.calls) >= 2:
            raise RuntimeError("Benchmark turn exceeded the two-call budget.")
        row = {"stage": stage, **profile_for(stage)[stage]}
        self.calls.append(row)
        self.event(
            stage,
            context_tokens_est=approx_tokens(context),
            private_canary_exposed="THOUGHT_LEAK_CANARY" in json.dumps(context, ensure_ascii=False),
        )
        t0 = monotonic()
        try:
            reply = await operation(context)
        except ProviderError as exc:
            self.calls[-1].update(exc.metrics or {})
            raise
        else:
            row.update(reply.metrics)
            row["estimated_input_tokens"] = approx_tokens(context)
            row["estimated_output_tokens"] = approx_tokens(reply.payload)
            return reply
        finally:
            row["elapsed_ms"] = round((monotonic() - t0) * 1000, 2)

    def snapshot(self):
        return self.events, self.calls, self.steps, self.written


class MockModelComparators(MockBackend):
    @staticmethod
    def direct_candidates(context):
        targets = context["addressed"]
        if not targets:
            folded_input = fold_vi(context["player_input"])
            targets = [
                actor_id
                for actor_id, name in context["cast"].items()
                if re.search(rf"\b{re.escape(fold_vi(name))}\b", folded_input)
            ]
        if not targets:
            targets = list(context["cast"])[:1]
        return [
            {
                "speaker_id": target,
                "intent": intent,
                "scores": {
                    "goal_alignment": score,
                    "emotional_alignment": score,
                    "social_benefit": score,
                    "personal_cost": cost,
                },
            }
            for target in targets
            for intent, score, cost in (("respond", 0.35, 0.45), ("ask", 0.75, 0.20))
        ]

    @staticmethod
    def prompt_steps(context, candidates):
        return [
            {
                "step_id": f"reply.{idx}",
                "speaker_id": row["speaker_id"],
                "speaker": context["cast"][row["speaker_id"]],
                "intent": row["intent"],
                "pronouns": {"self_term": "mình", "other_term": "bạn"},
                "heard_speech": {"text": context["player_input"]},
            }
            for idx, row in enumerate(candidates, 1)
        ]

    async def writer_direct(self, context):
        candidates = self.direct_candidates(context)
        return await self.express({"steps": self.prompt_steps(context, candidates[::2])})

    async def cognition_and_expression(self, context):
        candidates = self.direct_candidates(context)
        steps = self.prompt_steps(context, candidates[1::2])
        messages = [
            {
                "step_id": step["step_id"],
                "speaker_id": step["speaker_id"],
                "text": "Bạn có thể nói rõ hơn để mình hiểu không?",
            }
            for step in steps
        ]
        await asyncio.sleep(0.04)
        return ModelResult({"messages": messages}, {})

    async def cognition_direct(self, context):
        await asyncio.sleep(0.04)
        return ModelResult({"candidates": self.direct_candidates(context)}, {})


class ModelBaseline:
    """Execute model-only controls with the same player turns and no state reducer."""

    commits_state = False

    def __init__(self, config, backend=None):
        self.config = config
        self.backend = backend if backend is not None else MockModelComparators()
        self.probe = CallTrace()

    def begin_case(self, case):
        self.world = load_world(case["world_id"])
        state = runtime.initial_state(case["scenario"], world_id=case["world_id"])
        self.scene = runtime.public_scene(state)
        self.inventory = runtime.inventory_view(self.world, state)
        self.history = []

    async def _generate(self, turn):
        cast = {actor_id: info["name"] for actor_id, info in self.world["actors"].items()}
        segments = turn.get("segments", [])
        raw_input = turn.get("raw_text")
        if raw_input is None:
            raw_input = json.dumps(segments, ensure_ascii=False)
        targets = list(
            dict.fromkeys(
                seg["target"]
                for seg in segments
                if seg.get("target") in cast and seg["kind"] in {"say", "invite", "interact"}
            )
        )
        context = {
            "cast": cast,
            "location": self.scene["location"],
            "player_input": raw_input,
            "addressed": targets,
            "recent_dialogue": self.history[-4:],
        }
        trace = self.probe
        if self.config == "core_1":
            return await trace.invoke("writer_direct", self.backend.writer_direct, context)
        if self.config == "core_2":
            return await trace.invoke(
                "cognition_and_expression", self.backend.cognition_and_expression, context
            )

        context, _ = apply_cognition_budget(context)
        reply = await trace.invoke("cognition_direct", self.backend.cognition_direct, context)
        candidates = reply.payload["candidates"]
        by_speaker = {}
        for candidate in candidates:
            by_speaker.setdefault(candidate["speaker_id"], []).append(candidate)
        selected = []
        scored = []
        for actor_id, rows in by_speaker.items():
            if self.config == "core_4":
                scores = [
                    compute_utility(
                        self.world["actors"][actor_id],
                        row["scores"],
                        directly_addressed=actor_id in targets,
                        open_questions_count=0,
                    )
                    for row in rows
                ]
                choice = max(range(len(rows)), key=scores.__getitem__)
                scored.append(
                    {
                        "speaker_id": actor_id,
                        "scores": dict(zip([row["intent"] for row in rows], scores, strict=True)),
                        "selected_intent": rows[choice]["intent"],
                    }
                )
            else:
                choice = 0
            selected.append(rows[choice])
        if scored:
            trace.event("utility_ai", candidates=scored)
        trace.steps = MockModelComparators.prompt_steps(context, selected)
        writer_prompt, _ = apply_expression_budget({"steps": trace.steps})
        return await trace.invoke("expression", self.backend.express, writer_prompt)

    def submit(self, turn):
        self.probe.reset()
        start = monotonic()
        status, error = "model_output", None
        try:
            reply = asyncio.run(self._generate(turn))
        except ProviderError as exc:
            status, error = "failed", exc.code
        else:
            self.probe.written = [
                {
                    **msg,
                    "speaker": self.world["actors"][msg["speaker_id"]]["name"],
                    "kind": "npc",
                }
                for msg in reply.payload["messages"]
            ]
            self.history.extend(self.probe.written)
        trace, calls, steps, written = self.probe.snapshot()
        return {
            "status": status,
            "error": error,
            "api_calls": len(calls),
            "stage_metrics": calls,
            "elapsed_ms": round((monotonic() - start) * 1000, 2),
            "trace": trace,
            "steps": steps,
            "written": written,
            "scene": self.scene,
            "inventory": self.inventory,
            "dialogue": written,
        }


def _exact_reference_books(world, state, evidence, *, level, genre_id=None):
    """Route only literal cue matches from the approved books selected for B–D."""
    source = load_knowledge_bundle()
    genre = get_genre_profile(genre_id or state.get("genre") or world.get("default_genre"))
    use_situations = level in {"C", "D"}
    domains = {"culture_vi", "situations"} if use_situations else {"culture_vi"}
    by_actor = {actor_id: [] for actor_id in evidence}
    records, contrasts = [], []

    for pool, results, compact, limit in (
        (
            [record for record in source["records"] if record["domain"] in domains],
            records,
            _compact_record,
            3,
        ),
        (source["contrastive"] if use_situations else [], contrasts, _compact_contrastive, 2),
    ):
        for record in pool:
            matched = []
            triggers = [fold_vi(trigger) for trigger in record.get("triggers", [])]
            kinds = record.get("event_kinds") or []
            for actor_id, events in evidence.items():
                if any(
                    (not kinds or event.get("kind") in kinds)
                    and any(trigger in fold_vi(event.get("text") or "") for trigger in triggers)
                    for event in events
                ):
                    matched.append(actor_id)
            if matched:
                results.append(compact(record))
                for actor_id in matched:
                    by_actor[actor_id].append(record["id"])
                if len(results) == limit:
                    break

    bundle = {
        "knowledge_version": source["manifest"]["knowledge_version"],
        "policy_version": source["policies"]["policy_version"],
        "scope": "simulator_reference",
        "genre": {
            "id": genre["id"],
            "name_vi": genre["name_vi"],
            "weights": genre.get("weights", {}),
            "constraints": genre.get("constraints", {}),
        },
        "policies": [rule["id"] for rule in source["policies"]["rules"]],
        "records": records,
        "contrastive_pairs": contrasts,
    }
    max_tokens = load_engine_config()["context_budget"]["reference_max_tokens"]
    while approx_tokens(bundle) > max_tokens and (contrasts or records):
        (contrasts if contrasts else records).pop()
    kept = [row["id"] for row in [*records, *contrasts]]
    return {
        "bundle": bundle,
        "searched_domains": sorted(
            domains | ({"contrastive_examples"} if use_situations else set())
        ),
        "per_actor_reference_ids": {
            actor_id: [record_id for record_id in ids if record_id in kept]
            for actor_id, ids in by_actor.items()
        },
        "per_actor_appraisals": {
            actor_id: _actor_pragmatic_appraisal(
                state, actor_id, events, genre, world["actors"][actor_id]
            )
            for actor_id, events in evidence.items()
        }
        if level == "D"
        else {},
        "retrieved_reference_ids": kept,
        "knowledge_version": bundle["knowledge_version"],
        "policy_version": bundle["policy_version"],
        "genre_id": genre["id"],
        "tokens_est": approx_tokens(bundle),
    }


class StatefulProbe(CallTrace):
    """Wrap actual local operations inside one in-process benchmark, then restore them."""

    def __init__(self, level, backend=None):
        self.level = level
        self.backend = backend if backend is not None else MockBackend()
        self.record_domains = (
            {record["id"]: record["domain"] for record in load_knowledge_bundle()["records"]}
            if level != "A"
            else {}
        )
        self.reset()

    def __enter__(self):
        self.stack = ExitStack()
        self.stack.enter_context(patch.dict(os.environ, {"RP_EMBEDDING_MODE": "local"}))
        for module, method, component in (
            (runtime, "_scope", "world_acl"),
            (runtime, "arbitrate_speakers", "utility_ai"),
            (service, "render_batch", "execution_validation"),
        ):
            original = getattr(module, method)
            self.stack.enter_context(
                patch.object(module, method, self._instrument(component, original))
            )
        self.project_turn = service.project_turn
        self.plan_turn = service.plan_turn
        self.resolve_agency = runtime.resolve_physical_agency
        self.route_knowledge = runtime.route_cognitive_knowledge
        self.stack.enter_context(patch.object(service, "project_turn", self._project))
        self.stack.enter_context(patch.object(service, "plan_turn", self._plan))
        self.stack.enter_context(patch.object(runtime, "resolve_physical_agency", self._agency))
        self.stack.enter_context(patch.object(runtime, "route_cognitive_knowledge", self._route))
        if self.level in {"A", "B", "C"}:
            self.stack.enter_context(
                patch.object(runtime, "character_appraisal_profile", lambda _: {})
            )
            self.stack.enter_context(
                patch.object(runtime, "reduce_post_cognition_appraisal", lambda *_: {})
            )
        if self.level == "A":
            self.stack.enter_context(patch.object(runtime, "genre_style_hint", lambda _: ""))
        return self

    def __exit__(self, *exc):
        return self.stack.__exit__(*exc)

    def _instrument(self, component, operation):
        def instrumented(*args, **kwargs):
            start = monotonic()
            try:
                return operation(*args, **kwargs)
            finally:
                self.event(component, elapsed_ms=round((monotonic() - start) * 1000, 2))

        return instrumented

    def _agency(self, *args, **kwargs):
        start = monotonic()
        result = self.resolve_agency(*args, **kwargs)
        self.event(
            "boundary_resolver",
            permission_status=result["permission_status"],
            outcome=result["outcome"],
            elapsed_ms=round((monotonic() - start) * 1000, 2),
        )
        return result

    def _route(self, world, state, evidence, **options):
        if self.level == "A":
            return {
                "bundle": None,
                "per_actor_reference_ids": {},
                "per_actor_appraisals": {},
                "retrieved_reference_ids": [],
                "knowledge_version": None,
                "policy_version": None,
                "genre_id": None,
                "tokens_est": 0,
            }
        start = monotonic()
        if self.level == "E":
            routed = self.route_knowledge(world, state, evidence, **options)
            component = "cognitive_knowledge_router"
        else:
            routed = _exact_reference_books(world, state, evidence, level=self.level, **options)
            component = "reference_books"
        bundle = routed["bundle"]
        self.event(
            component,
            domains=sorted({self.record_domains[r["id"]] for r in bundle["records"]}),
            searched_domains=routed.get("searched_domains"),
            record_ids=[r["id"] for r in bundle["records"]],
            contrastive_ids=[r["id"] for r in bundle["contrastive_pairs"]],
            genre_id=routed["genre_id"],
            reference_tokens_est=routed["tokens_est"],
            policy_version=routed["policy_version"],
            elapsed_ms=round((monotonic() - start) * 1000, 2),
        )
        if routed["per_actor_appraisals"]:
            self.event("appraisal_engine", pre_appraisals=routed["per_actor_appraisals"])
        return routed

    def _project(self, *args, **kwargs):
        start = monotonic()
        state, context = self.project_turn(*args, **kwargs)
        if self.level in {"A", "B", "C"}:
            for actor in context["actors"]:
                actor.pop("appraisal_profile", None)
        self.event("world_engine", elapsed_ms=round((monotonic() - start) * 1000, 2))
        return state, context

    def _plan(self, *args, **kwargs):
        state, expression = self.plan_turn(*args, **kwargs)
        if self.level in {"A", "B", "C"}:
            expression["knowledge"].pop("post_appraisals", None)
        if self.level == "A":
            expression["knowledge"].clear()
            for step in expression["steps"]:
                step.pop("genre", None)
                step.pop("genre_style", None)
        if post := expression["knowledge"].get("post_appraisals"):
            self.event("appraisal_reducer", post_appraisals=post)
        self.steps = deepcopy(expression["steps"])
        return state, expression

    async def cognize(self, context):
        return await self.invoke("cognition", self.backend.cognize, context)

    async def express(self, context):
        reply = await self.invoke("expression", self.backend.express, context)
        self.written = reply.payload["messages"]
        return reply


def verify_execution(report):
    """Validate executed paths independently of labels, timings and response equality."""
    core, level7 = report["core_ablation"], report["l7_ablation"]
    if [r["config"] for r in core] != [spec[0] for spec in CORE_CONFIGS]:
        raise ValueError("Unexpected Core ablation configuration list.")
    if [r["config"] for r in level7] != [f"l7_{level}" for level, _ in L7_CONFIGS]:
        raise ValueError("Unexpected Level 7 ablation configuration list.")

    cases = [(row["run"], row["case"], row["turn"]) for row in core[-1]["records"]]
    for result in (*core, *level7):
        rows = result["records"]
        if (
            len(rows) != result["planned_turns"]
            or [(row["run"], row["case"], row["turn"]) for row in rows] != cases
        ):
            raise ValueError(f"{result['config']} did not run the shared cases.")
        for row in rows:
            if row["api_calls"] != len(row["stage_metrics"]) or row["api_calls"] > 2:
                raise ValueError(f"Invalid model call trace for {result['config']}.")

    for result, (config, _, stages) in zip(core, CORE_CONFIGS, strict=True):
        for row in result["records"]:
            components = {entry["component"] for entry in row["trace"]}
            attempted_stages = tuple(call["stage"] for call in row["stage_metrics"])
            expected = stages if row["ok"] else stages[: len(attempted_stages)]
            if config == "core_5":
                if not {"world_engine", "world_acl", "utility_ai"} <= components:
                    raise ValueError("Core 5 did not execute the stateful runtime.")
            elif (
                attempted_stages != expected
                or "world_engine" in components
                or (("utility_ai" in components) != (config == "core_4"))
            ):
                raise ValueError(f"{config} executed a different Core ablation path.")

    for result, (level, _) in zip(level7, L7_CONFIGS, strict=True):
        for row in result["records"]:
            components = {event["component"] for event in row["trace"]}
            expected_route = {
                "A": set(),
                "B": {"reference_books"},
                "C": {"reference_books"},
                "D": {"reference_books", "appraisal_engine"},
                "E": {"cognitive_knowledge_router", "appraisal_engine"},
            }[level]
            routed = components & {
                "reference_books",
                "cognitive_knowledge_router",
                "appraisal_engine",
            }
            if (
                routed != (expected_route if "cognition" in components else set())
                or not {"world_engine", "world_acl"} <= components
            ):
                raise ValueError(f"Level 7 {level} executed a different ablation path on a turn.")
            for event in row["trace"]:
                if event["component"] == "reference_books":
                    expected_domains = (
                        ["culture_vi"]
                        if level == "B"
                        else ["contrastive_examples", "culture_vi", "situations"]
                    )
                    if event["searched_domains"] != expected_domains:
                        raise ValueError(f"Level 7 {level} searched different reference books.")
        events = [entry for row in result["records"] for entry in row["trace"]]
        components = {item["component"] for item in events}
        expected = {
            "world_engine",
            "world_acl",
            "boundary_resolver",
            "utility_ai",
            "execution_validation",
        }
        if level in {"B", "C", "D"}:
            expected.add("reference_books")
        if level in {"D", "E"}:
            expected.update({"appraisal_engine", "appraisal_reducer"})
        if level == "E":
            expected.add("cognitive_knowledge_router")
        actual = components - {"cognition", "expression"}
        domains = {domain for item in events for domain in item.get("domains", [])}
        has_contrast = any(item.get("contrastive_ids") for item in events)
        if (
            actual != expected
            or (level == "B" and (domains != {"culture_vi"} or has_contrast))
            or (
                level in {"C", "D"}
                and (not {"culture_vi", "situations"} <= domains or not has_contrast)
            )
        ):
            raise ValueError(f"Level 7 {level} executed a different ablation path.")
