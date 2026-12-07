"""Opt-in, same-room NPC actions driven by active goals and witnessed events."""

import asyncio
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from math import isfinite
from time import monotonic
from typing import Literal

from pydantic import Field

from .contracts import Contract
from .decision import arbitrate_speakers, record_belief_with_provenance
from .decision_provider import (
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionOption,
    DecisionProvider,
    DecisionRequest,
    DecisionResponse,
    NoulAnswer,
    NoulQuestion,
    ScoreQuestion,
    validate_decision_response,
)
from .development import developed_actor
from .knowledge import genre_style_hint, reduce_post_cognition_appraisal
from .living import is_speaker_on_cooldown, update_goals
from .providers import ProviderError
from .world import (
    _build_reply_step,
    _exits,
    _fact_view,
    _npc_reply_audience,
    _passage,
    _perceive,
    _queued_reply_context,
    _supports,
)
from .worlds import world_for_state

MAX_MICRO_TURNS = 32


class ActionQueueConfig(Contract):
    max_micro_turns: int = Field(default=8, ge=1, le=MAX_MICRO_TURNS)
    max_pending: int = Field(default=64, ge=1, le=256)
    max_expansions: int = Field(default=128, ge=1, le=1024)
    max_decision_requests: int = Field(default=16, ge=0, le=128)
    decision_timeout_seconds: float = Field(default=2.0, gt=0, le=60)
    seed_kinds: tuple[str, ...] = ("wait", "look")
    generalized: bool = False


@dataclass(frozen=True)
class Opportunity:
    actor_id: str
    goal_id: str
    source_id: str
    origin: Literal["goal", "cognition", "reaction", "initiative"] = "goal"


@dataclass(frozen=True)
class Action:
    kind: Literal["open", "take", "say"]
    target_id: str
    fact: dict | None = None
    belief: dict | None = None


class DecisionProviderError(ValueError):
    code = "decision_provider_failed"


_DECISION_PROVIDER_ERRORS = {
    "provider_auth",
    "provider_invalid_input",
    "provider_invalid_output",
    "provider_rate_limited",
    "provider_timeout",
    "provider_unavailable",
}


def _decision_error(exc: ProviderError) -> dict:
    metadata = exc.metrics
    metrics = {
        key: value
        for key, value in metadata.items()
        if (
            key in {"provider", "model", "model_id", "upstream", "request_id"}
            and isinstance(value, str)
            and 0 < len(value) <= 150
        )
        or (
            key in {"latency_ms", "cost_usd"}
            and type(value) in (int, float)
            and isfinite(value)
            and value >= 0
        )
    }
    if isinstance(usage := metadata.get("usage"), dict):
        metrics["usage"] = {
            key: value
            for key, value in usage.items()
            if key in {"input_tokens", "output_tokens", "total_tokens", "cached_input_tokens"}
            and type(value) is int
            and value >= 0
        }
    return {
        "code": exc.code if exc.code in _DECISION_PROVIDER_ERRORS else "decision_provider_failed",
        "metrics": metrics,
    }


def _eligible(world: dict, state: dict, goal: dict, opportunity: Opportunity) -> Action | None:
    actor_id = opportunity.actor_id
    data = goal.get("action") or {}
    if not isinstance(data, dict) or goal.get("status") != "active":
        return None
    kind, target = data.get("kind"), data.get("target_id")
    if not isinstance(target, str):
        return None
    location = state["positions"][actor_id]
    user = world["player"]["id"]
    if (
        location != state["positions"][user]
        or state["actor_status"].get(actor_id, "awake") != "awake"
    ):
        return None
    if kind == "open" and any(
        door == target and status == "closed" for _, door, status in _exits(world, state, location)
    ):
        return Action(kind, target)
    if kind == "take" and target in world.get("items", {}):
        held = any(target in items for items in state["inventory"].values())
        if not held and state["item_locations"].get(target) == location:
            return Action(kind, target)
    if kind != "say" or target == actor_id or state["positions"].get(target) != location:
        return None
    if is_speaker_on_cooldown(state, actor_id) and not goal.get("trigger"):
        return None
    fact_id, belief_id = data.get("fact_id"), data.get("belief_id")
    if fact_id and belief_id:
        return None
    if fact_id:
        if not isinstance(fact_id, str) or fact_id not in world.get("fact_catalog", {}):
            return None
        if fact_id not in state["knowledge"][actor_id]:
            return None
        return Action(kind, target, fact=_fact_view(world, fact_id))
    if belief_id:
        for belief in (state.get("beliefs") or {}).get(actor_id, []):
            if belief["id"] == belief_id and belief.get("proposition"):
                return Action(kind, target, belief=belief)
        return None
    return Action(kind, target)


def _matches_source(goal: dict, event: dict, *, seed: bool) -> bool:
    trigger = goal.get("trigger")
    if seed:
        return trigger is None
    if not isinstance(trigger, dict) or trigger.get("kind") != event["kind"]:
        return False
    payload = event["payload"]
    return trigger.get("target_id") in (None, payload.get("target_id", payload.get("target")))


class _ActionQueue:
    def __init__(
        self,
        state: dict,
        expression: dict,
        config: ActionQueueConfig,
        provider: DecisionProvider | None,
        metrics: dict,
        progress: Callable[[], None],
    ):
        self.state = state
        self.world = world_for_state(state)
        self.expression = expression
        self.config = config
        self.provider = provider
        self.metrics = metrics
        self.progress = progress
        self.pending: deque[Opportunity] = deque()
        self.seen: set[Opportunity] = set()
        self.events: dict[str, dict] = {}
        self.depths: dict[str, int] = {}
        self.micro_turns: list[dict] = []
        self.skipped: list[dict] = []
        self.expansions = 0
        self.pending_limit_hit = False
        self.candidates = expression.pop("queue_candidates", [])
        self.dialogue: dict[Opportunity, tuple[dict, dict]] = {}
        self.speech_options: dict[str, dict] = {}
        self.initiated: set[str] = set()
        self.root_goals: set[tuple[str, str]] = set()
        self.user = self.world["player"]["id"]
        self.goals = {
            (actor, goal["id"]): goal
            for actor, goals in state["goals"].items()
            for goal in goals
            if isinstance(goal.get("id"), str) and goal.get("action")
        }

    def enqueue(self, event: dict, *, seed: bool = False) -> None:
        self.events[event["id"]] = event
        self.depths[event["id"]] = 0 if seed else self.depths[event["payload"]["caused_by"]] + 1
        for (actor_id, goal_id), goal in sorted(self.goals.items(), key=self._priority):
            if actor_id not in self.world["actors"] or goal.get("status") != "active":
                continue
            root = seed and not goal.get("trigger")
            if actor_id not in event["witnesses"] and (self.config.generalized or not root):
                continue
            if root and (actor_id, goal_id) in self.root_goals:
                continue
            if seed and not root and not self.config.generalized:
                continue
            if (
                _matches_source(goal, event, seed=root)
                and self.push(Opportunity(actor_id, goal_id, event["id"]))
                and root
            ):
                self.root_goals.add((actor_id, goal_id))

    def push(self, opportunity: Opportunity) -> bool:
        if opportunity in self.seen:
            return False
        if len(self.pending) >= self.config.max_pending:
            self.pending_limit_hit = True
            return False
        self.seen.add(opportunity)
        self.pending.append(opportunity)
        return True

    def add_dialogue(
        self,
        actor: str,
        source: dict,
        origin: Literal["cognition", "reaction", "initiative"],
        option: dict,
        candidate: dict,
    ) -> None:
        opportunity = Opportunity(
            actor, f"{origin}:{actor}:{option['intent']}", source["id"], origin
        )
        if self.push(opportunity):
            self.dialogue[opportunity] = (option, candidate)

    def derive_dialogue(self, event: dict, *, seed: bool) -> None:
        actor_id = event["actor_id"]
        payload = event["payload"]
        dependent_listeners = set()
        for listener, option, candidate in self.candidates:
            depends = option.get("after")
            if listener not in event["witnesses"]:
                continue
            if depends:
                if (
                    event["kind"] == "npc_say"
                    and depends["npc_id"] == actor_id
                    and (preceding := self.speech_options.get(event["id"]))
                    and _supports(preceding, option)
                ):
                    self.add_dialogue(listener, event, "cognition", option, candidate)
                    dependent_listeners.add(listener)
            elif seed and option["evidence_id"] == event["id"]:
                self.add_dialogue(listener, event, "cognition", option, candidate)
        if event["kind"] == "npc_say":
            listener = payload.get("target_id")
            has_message = any(payload.get(key) for key in ("fact_id", "fact_ids", "claim"))
            if (
                listener in self.world["actors"]
                and listener in event["witnesses"]
                and (
                    has_message or payload.get("intent") not in {"acknowledge", "listen", "decline"}
                )
                and listener not in dependent_listeners
            ):
                self.add_dialogue(
                    listener,
                    event,
                    "reaction",
                    {
                        "intent": "acknowledge",
                        "is_preset": False,
                        "directly_addressed": True,
                        "cue": "Đáp ngắn với người vừa nói. Chỉ dùng điều đã nghe.",
                    },
                    {"target_id": actor_id},
                )

    def initiative(self, event: dict) -> None:
        for actor_id in sorted(self.world["actors"]):
            if actor_id in self.initiated or actor_id not in event["witnesses"]:
                continue
            social_need = (self.state.get("needs") or {}).get(actor_id, {}).get("social_need", 0.0)
            goals = self.state["goals"].get(actor_id, [])
            goal_priority = max(
                (
                    -self._priority(((actor_id, ""), goal))[0]
                    for goal in goals
                    if not goal.get("action") and goal.get("status") == "active"
                ),
                default=0.0,
            )
            if max(goal_priority, social_need) < 0.8:
                continue
            self.initiated.add(actor_id)
            self.add_dialogue(
                actor_id,
                event,
                "initiative",
                {
                    "intent": "ask",
                    "is_preset": False,
                    "directly_addressed": False,
                    "cue": "Chủ động hỏi thăm người chơi về tình huống hiện tại.",
                },
                {
                    "target_id": self.user,
                    "scores": {
                        "goal_alignment": max(0.5, min(1.0, goal_priority)),
                        "social_benefit": max(0.5, social_need),
                        "personal_cost": 0.15,
                    },
                },
            )

    @staticmethod
    def _priority(item: tuple) -> tuple:
        (actor_id, goal_id), goal = item
        priority = goal.get("priority", 0.5)
        if not isinstance(priority, (int, float)) or not isfinite(priority):
            priority = 0.5
        return -priority, actor_id, goal_id

    def next_batch(self) -> list[tuple[Opportunity, Action]]:
        first = self.pending.popleft()
        opportunities = [first]
        for opportunity in tuple(self.pending):
            if len(opportunities) >= min(64, self.config.max_expansions - self.expansions):
                break
            if (
                opportunity.actor_id == first.actor_id
                and opportunity.source_id == first.source_id
                and (opportunity.origin == "goal") == (first.origin == "goal")
            ):
                self.pending.remove(opportunity)
                opportunities.append(opportunity)
        self.expansions += len(opportunities)
        eligible = []
        for opportunity in opportunities:
            if action := self.eligible(opportunity):
                eligible.append((opportunity, action))
            else:
                self.skip(opportunity, "ineligible")
        return eligible

    def eligible(self, opportunity: Opportunity) -> Action | None:
        if opportunity.origin == "goal":
            goal = self.goals[opportunity.actor_id, opportunity.goal_id]
            return _eligible(self.world, self.state, goal, opportunity)
        actor = opportunity.actor_id
        option, candidate = self.dialogue[opportunity]
        source = self.events[opportunity.source_id]
        if actor not in source["witnesses"]:
            return None
        status = self.state["actor_status"].get(actor, "awake")
        if status == "sleeping" or (status == "busy" and not option.get("directly_addressed")):
            return None
        if not set(option.get("fact_ids", [])) <= self.state["knowledge"][actor].keys():
            return None
        target = (
            option.get("address") if option.get("is_preset", True) else candidate.get("target_id")
        )
        target = target or self.user
        if (question := option.get("resolve_question")) and question not in (
            self.state["open_questions"].get(target) or {}
        ):
            return None
        positions = self.state["positions"]
        location = positions[actor]
        if location != positions[self.user]:
            if (
                opportunity.origin != "cognition"
                or target != self.user
                or _passage(self.world, self.state, location, positions[self.user]) != "open"
            ):
                return None
        elif target == actor or positions.get(target) != location:
            return None
        if opportunity.origin == "initiative" and is_speaker_on_cooldown(self.state, actor):
            return None
        return Action("say", target)

    def skip(self, opportunity: Opportunity, reason: str) -> None:
        self.skipped.append(
            {
                "actor_id": opportunity.actor_id,
                "goal_id": opportunity.goal_id,
                "source_id": opportunity.source_id,
                "reason": reason,
            }
        )

    async def choose(self, eligible: list[tuple[Opportunity, Action]]) -> Opportunity | None:
        first = eligible[0][0]
        self.metrics["policy"] = "local_policy" if self.provider is None else "decision_provider"
        if self.provider is None:
            return first
        actor_id = first.actor_id
        source = self.events[first.source_id]
        options = []
        witnessed_speech = None
        if self.config.generalized and actor_id in source["witnesses"]:
            witnessed_speech = next(
                (
                    entry["text"]
                    for entry in self.expression["user_entries"]
                    if entry.get("event_id") == source["id"] and entry["kind"] == "say"
                ),
                None,
            )
        verbs = {"open": "Mở", "take": "Lấy", "say": "Nói với"}
        for opportunity, action in eligible:
            goal = self.goals.get((actor_id, opportunity.goal_id), {})
            label = f"{verbs[action.kind]} {action.target_id}"
            if goal.get("text"):
                label = f"{label}: {goal['text']}"
            if opportunity in self.dialogue:
                option = self.dialogue[opportunity][0]
                label = f"{label} ({option['intent']})"
                heard = option.get("heard_speech") or {}
                if heard.get("event_id") == source["id"] and actor_id in source["witnesses"]:
                    witnessed_speech = heard["text"]
            options.append(DecisionOption(id=opportunity.goal_id, label=label))
        alternatives = [option.model_dump() for option in options]
        choice_questions = (
            [
                ChoiceQuestion(
                    question_id="action",
                    prompt="Nếu hành động, bạn sẽ chọn phương án nào?",
                    options=options,
                )
            ]
            if len(options) > 1
            else []
        )
        payload = source["payload"]
        questions = [
            NoulQuestion(
                question_id="act", prompt="Trong tình huống này, bạn có muốn hành động không?"
            ),
            *choice_questions,
        ]
        if not self.config.generalized:
            questions.append(
                ScoreQuestion(
                    question_id="urgency",
                    prompt="Việc hành động lúc này khẩn thiết đến mức nào?",
                    levels=[
                        DecisionOption(id="low", label="Thấp"),
                        DecisionOption(id="medium", label="Vừa"),
                        DecisionOption(id="high", label="Cao"),
                    ],
                )
            )
        request = DecisionRequest(
            actor_id=actor_id,
            revision=len(self.micro_turns),
            state={
                "location": self.state["positions"][actor_id],
                "personality": dict(
                    developed_actor(self.world, self.state, actor_id).get("personality") or {}
                ),
                "needs": dict((self.state.get("needs") or {}).get(actor_id, {})),
                "eligible_actions": alternatives,
                "source": {
                    "id": source["id"],
                    "kind": source["kind"],
                    "target_id": payload.get("target_id", payload.get("target")),
                    "outcome": payload["outcome"],
                    **({"actor_id": source["actor_id"]} if self.config.generalized else {}),
                    **(
                        {"intent": payload["intent"]}
                        if self.config.generalized and "intent" in payload
                        else {}
                    ),
                    **(
                        {"heard_speech": witnessed_speech[:400]}
                        if self.config.generalized and witnessed_speech
                        else {}
                    ),
                },
                "known_fact_ids": sorted(self.state["knowledge"][actor_id]),
                "beliefs": [
                    {"id": belief["id"], "proposition": belief["proposition"]}
                    for belief in (self.state.get("beliefs") or {}).get(actor_id, [])
                ],
            },
            questions=questions,
        )
        mark = monotonic()
        records = self.metrics["batches"]
        trace = {
            "actor_id": actor_id,
            "revision": request.revision,
            "source_id": source["id"],
            "dependency_depth": self.depths[source["id"]] + 1,
            "candidate_sources": {
                opportunity.goal_id: opportunity.origin for opportunity, _ in eligible
            },
            "questions": [question.model_dump(mode="json") for question in request.questions],
            "status": "failed",
            "selection_source": "decision_probability",
            "fallback_used": False,
        }
        records.append(trace)
        self.metrics["requests"] += 1
        self.metrics["sequential_rounds"] += 1
        self.metrics["causal_round_depth"] = max(
            self.metrics["causal_round_depth"], trace["dependency_depth"]
        )
        try:
            async with asyncio.timeout(self.config.decision_timeout_seconds):
                reply = await self.provider.evaluate(request.model_copy(deep=True))
            response = DecisionResponse.model_validate(
                reply.model_dump(mode="python") if isinstance(reply, DecisionResponse) else reply
            )
            validate_decision_response(request, response)
            trace["response"] = response.model_dump(mode="json")
            trace["status"] = "ok"
        except ProviderError as exc:
            trace["error"] = _decision_error(exc)
            raise ProviderError(trace["error"]["code"], trace["error"]["metrics"]) from None
        except Exception as exc:
            raise DecisionProviderError("decision_provider_failed") from exc
        finally:
            trace["elapsed_ms"] = (monotonic() - mark) * 1000
            self.metrics["elapsed_ms"] += trace["elapsed_ms"]
            self.progress()
        act = response.answers["act"]
        assert isinstance(act, NoulAnswer)
        if act.probability_yes < 0.5:
            return None
        if not choice_questions:
            return first
        choice = response.answers["action"]
        assert isinstance(choice, ChoiceAnswer)
        return max(eligible, key=lambda option: choice.probabilities[option[0].goal_id])[0]

    def execute(self, opportunity: Opportunity, action: Action) -> dict | None:
        world, state = self.world, self.state
        revision = len(self.micro_turns) + 1
        event_id = f"q{state['turn']}.{revision}"
        actor_id, target = opportunity.actor_id, action.target_id
        location = state["positions"][actor_id]
        actor = developed_actor(world, state, actor_id)
        planned_step = None
        utility = None
        if opportunity in self.dialogue:
            planned = self.plan_dialogue(opportunity, event_id)
            if planned is None:
                return None
            planned_step, utility = planned
            audience = planned_step["audience_ids"]
        elif action.kind == "say":
            audience = _npc_reply_audience(world, state, actor_id, target, event_id)
        else:
            audience = [self.user]
            audience.extend(
                listener
                for listener, _ in _perceive(
                    world,
                    state,
                    location,
                    kind="emote",
                    target=None,
                    event_id=event_id,
                    emitter_id=actor_id,
                )
            )
        event = {
            "id": event_id,
            "turn": state["turn"],
            "world_clock": state["clock_seconds"],
            "actor_id": actor_id,
            "kind": "npc_say" if action.kind == "say" else action.kind,
            "location": location,
            "payload": {
                "channel": "speech" if action.kind == "say" else "action",
                "modality": "performed",
                "outcome": "ok",
                "target_id": target,
                "caused_by": opportunity.source_id,
            },
            "witnesses": [actor_id, *audience],
        }
        row = {
            "id": event_id,
            "actor_id": actor_id,
            "kind": event["kind"],
            "target_id": target,
            "goal_id": opportunity.goal_id,
            "policy_source": opportunity.origin,
            "selection_source": "decision_probability" if self.provider else "deterministic_rule",
            "utility": utility,
            "fallback_used": False,
            "caused_by": opportunity.source_id,
            "outcome": "ok",
            "witnesses": event["witnesses"],
            "world_clock": event["world_clock"],
            "location": location,
        }
        if planned_step:
            event["payload"]["intent"] = planned_step["intent"]
            if planned_step.get("disclosure"):
                event["payload"]["fact_ids"] = [fact["id"] for fact in planned_step["facts"]]
            self.expression["steps"].append(planned_step)
            row["step_id"] = event_id
        elif action.kind == "say":
            self.speak(actor_id, actor, action, event, row, audience)
        elif action.kind == "open":
            state["doors"][target] = "open"
            row["text"] = f"{actor['name']} mở {world['doors'][target]['name']}."
            row["speaker"] = actor["name"]
        elif action.kind == "take":
            del state["item_locations"][target]
            state["inventory"].setdefault(actor_id, []).append(target)
            row["text"] = f"{actor['name']} nhặt {world['items'][target]['name']}."
            row["speaker"] = actor["name"]
        if opportunity.origin == "goal":
            self.goals[actor_id, opportunity.goal_id]["status"] = "completed"
        update_goals(world, state)
        self.expression["commit_events"].append(event)
        self.micro_turns.append(row)
        return event

    def plan_dialogue(self, opportunity: Opportunity, event_id: str) -> tuple[dict, float] | None:
        actor_id = opportunity.actor_id
        option, candidate = self.dialogue[opportunity]
        admitted, trace = arbitrate_speakers(
            self.world,
            self.state,
            [(actor_id, option, candidate)],
            actor_memory_ids=self.expression.get("memory_ids") or {},
            actor_reference_ids=self.expression["knowledge"].get("per_actor_reference_ids"),
        )
        self.expression["trace"].extend(trace)
        if not admitted:
            self.skip(opportunity, "social_policy")
            return None
        actor = developed_actor(self.world, self.state, actor_id)
        self.expression["knowledge"].setdefault("post_appraisals", {})[actor_id] = (
            reduce_post_cognition_appraisal(actor, self.state, candidate, self.state.get("genre"))
        )
        self.speech_options[event_id] = option
        step = _build_reply_step(
            self.world,
            self.state,
            actor_id,
            option,
            candidate,
            admitted[0][3],
            event_id,
            queued=True,
        )
        self.add_witnessed_context(step, opportunity.source_id)
        return step, trace[0]["utility_score"]

    def add_witnessed_context(self, step: dict, source_id: str) -> None:
        source = self.events[source_id]
        step["witnessed_source"] = {
            "id": source_id,
            "kind": source["kind"],
            "actor_id": source["actor_id"],
            **(
                {"intent": source["payload"]["intent"]}
                if "intent" in source["payload"]
                else {}
            ),
        }

    def scope_shared_speech_sources(self) -> None:
        steps = self.expression["steps"]
        recipients = {self.user}
        for step in steps:
            recipients.add(step["speaker_id"])
            recipients.update(step["audience_ids"])
        for step in steps:
            for field, id_key in (("heard_speech", "event_id"), ("witnessed_source", "id")):
                if snippet := step.get(field):
                    source = self.events.get(snippet.get(id_key))
                    if source is None or not recipients.issubset(source["witnesses"]):
                        del step[field]

    def speak(
        self,
        actor_id: str,
        actor: dict,
        action: Action,
        event: dict,
        row: dict,
        audience: list[str],
    ) -> None:
        event_id = event["id"]
        target = action.target_id
        self_term, other_term = actor["pronouns"].get(target, actor["pronouns"]["default"])
        event["payload"]["intent"] = "acknowledge"
        step = {
            "step_id": event_id,
            "speaker_id": actor_id,
            "speaker": actor["name"],
            "intent": "acknowledge",
            "audience_ids": audience,
            "genre": self.state.get("genre", "slice_of_life"),
            "genre_style": genre_style_hint(self.state.get("genre")),
            "voice": actor["voice"],
            "pronouns": {"target_id": target, "self_term": self_term, "other_term": other_term},
            "facts": [action.fact] if action.fact else [],
            "_known_fact_ids": sorted(self.state["knowledge"][actor_id]),
        }
        if action.fact:
            fact_id = action.fact["id"]
            fact_text = action.fact["text"]
            step["disclosure"] = (
                f"Theo lời kể, {fact_text}"
                if action.fact["truth_status"] == "unverified"
                else fact_text
            )
            event["payload"]["fact_id"] = fact_id
            for listener in audience:
                self.state["knowledge"][listener].setdefault(
                    fact_id,
                    {
                        "source_id": event_id,
                        "speaker_id": actor_id,
                        "acquisition": "heard_directly",
                        "confidence": 0.95,
                    },
                )
        elif action.belief:
            proposition = action.belief["proposition"]
            source_chain = list(dict.fromkeys([*action.belief.get("source_chain", []), actor_id]))
            step["disclosure"] = f"{self_term} nghe nói rằng {proposition}"
            event["payload"]["claim"] = proposition
            for listener in audience:
                if listener != self.user and listener not in source_chain:
                    record_belief_with_provenance(
                        self.world,
                        self.state,
                        listener,
                        proposition,
                        source=event_id,
                        source_chain=source_chain,
                        confidence=0.35,
                        evidence_ids=[event_id],
                    )
        if self.config.generalized:
            _queued_reply_context(self.world, self.state, actor_id, target, step)
            self.add_witnessed_context(step, event["payload"]["caused_by"])
        self.expression["steps"].append(step)
        row["step_id"] = event_id

    async def run(self, seeds: list[dict]) -> None:
        if self.config.generalized:
            # A response already authorized by the player action gets its own decision before
            # discretionary objectives. Independent work stays queued for the next revision.
            for seed in seeds:
                self.derive_dialogue(seed, seed=True)
        for seed in seeds:
            self.enqueue(seed, seed=True)
        if self.config.generalized:
            for seed in seeds:
                if seed["kind"] in {"wait", "look"} or seed["kind"].startswith("living_"):
                    self.initiative(seed)
        stop = "queue_empty"
        while self.pending:
            if len(self.micro_turns) >= self.config.max_micro_turns:
                stop = "micro_turn_limit"
                break
            if self.expansions >= self.config.max_expansions:
                stop = "expansion_limit"
                break
            eligible = self.next_batch()
            if not eligible:
                continue
            if (
                self.provider is not None
                and self.metrics["requests"] >= self.config.max_decision_requests
            ):
                stop = "decision_request_limit"
                break
            selected = await self.choose(eligible)
            for opportunity, _ in eligible:
                if opportunity != selected:
                    self.skip(opportunity, "not_selected" if selected else "declined")
            if selected is None:
                continue
            action = self.eligible(selected)
            if action is None:
                self.skip(selected, "stale")
                continue
            if event := self.execute(selected, action):
                self.enqueue(event)
                if self.config.generalized:
                    self.derive_dialogue(event, seed=False)
        if stop == "queue_empty" and self.pending_limit_hit:
            stop = "pending_limit"
        if self.config.generalized:
            self.scope_shared_speech_sources()
        self.expression["micro_turns"] = self.micro_turns
        self.expression["action_queue"] = {
            "stop_reason": stop,
            "expansions": self.expansions,
            "pending": len(self.pending),
            "skipped": self.skipped,
        }


async def run_action_queue(
    state: dict,
    expression: dict,
    config: ActionQueueConfig,
    provider: DecisionProvider | None,
    metrics: dict,
    progress: Callable[[], None],
) -> None:
    if config.generalized:
        seeds = [
            event
            for event in expression["commit_events"]
            if event["payload"].get("outcome")
            in {"ok", "accepted", "declined", "resisted", "unconfirmed"}
            and event["payload"].get("modality") in {"performed", "claimed"}
        ]
    elif expression["steps"]:
        return
    else:
        seeds = [
            event
            for event in expression["commit_events"]
            if event["kind"] in config.seed_kinds
            and event["payload"].get("outcome") == "ok"
            and event["payload"].get("modality") == "performed"
        ][-1:]
    if not seeds:
        expression.pop("queue_candidates", None)
        return
    metrics.update(
        requests=0,
        sequential_rounds=0,
        causal_round_depth=0,
        elapsed_ms=0.0,
        batches=[],
        policy="local_policy" if provider is None else "decision_provider",
        fallback_used=False,
    )
    await _ActionQueue(state, expression, config, provider, metrics, progress).run(seeds)
