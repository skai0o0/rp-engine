"""OpenRouter wire adapter for actor-scoped Decision Model requests."""

from dataclasses import dataclass, field
from math import fsum, isfinite

import httpx
from pydantic import ValidationError

from .decision_provider import (
    ChoiceAnswer,
    ChoiceQuestion,
    DecisionRequest,
    DecisionResponse,
    NoulAnswer,
    NoulQuestion,
    ScoreAnswer,
    validate_decision_response,
)
from .providers import ProviderError, _cost, _status_code, _token_counts

DECISIONS_URL = "https://openrouter.ai/api/alpha/decisions"


def _questions(request: DecisionRequest) -> dict:
    questions = {}
    for question in request.questions:
        wire = {"type": question.kind, "instructions": question.prompt}
        if isinstance(question, ChoiceQuestion):
            if len(question.options) < 2:
                raise ValueError("decision_choice_requires_alternatives")
            wire["criteria"] = {option.id: option.label for option in question.options}
            if len(wire["criteria"]) != len(question.options):
                raise ValueError("decision_duplicate_options")
        elif not isinstance(question, NoulQuestion):
            wire["criteria"] = [level.label for level in question.levels]
        questions[question.question_id] = wire
    if len(questions) != len(request.questions):
        raise ValueError("decision_duplicate_questions")
    return questions


def _distribution(native: dict, model: str) -> dict:
    if not isinstance(native, dict) or not native or any(
        type(value) not in {int, float} or not isfinite(value) or not 0 <= value <= 1
        for value in native.values()
    ):
        raise ValueError("decision_invalid_probability")
    total = fsum(native.values())
    error = abs(total - 1.0)
    if error <= 1e-6:
        return native
    # Clef-flash emitted four-place rounded probabilities in the live pilot.
    # The maximum sum error from rounding each member is half a unit per member.
    if model == "cloudflare/clef-flash" and error <= len(native) * 0.00005 + 1e-9:
        return {key: value / total for key, value in native.items()}
    raise ValueError("decision_invalid_probability_sum")


def _metadata(payload: dict, requested_model: str) -> dict:
    def text_field(key: str) -> str | None:
        value = payload.get(key)
        return value if isinstance(value, str) and 0 < len(value) <= 150 else None

    usage = payload.get("usage")
    usage = usage if isinstance(usage, dict) else {}
    details = usage.get("input_tokens_details")
    return {
        "provider": "openrouter",
        "model_id": text_field("model") or requested_model,
        "upstream": text_field("provider"),
        "request_id": text_field("id"),
        "usage": _token_counts({
            **{key: usage.get(key) for key in ("input_tokens", "output_tokens", "total_tokens")},
            "cached_input_tokens": details.get("cached_tokens") if isinstance(details, dict) else None,
        }),
        "cost_usd": _cost(usage.get("cost")),
    }


def _decode(payload: dict, request: DecisionRequest, model: str) -> DecisionResponse:
    raw = payload["answers"]
    if not isinstance(raw, dict) or raw.keys() != {q.question_id for q in request.questions}:
        raise ValueError("decision_answer_ids")
    answers = {}
    native_probabilities = {}
    for question in request.questions:
        key = question.question_id
        answer = raw[key]
        if not isinstance(answer, dict) or answer.get("type") != question.kind:
            raise ValueError("decision_answer_kind")
        confidence = answer.get("confidence")
        if isinstance(question, NoulQuestion):
            yes = answer["noul"]
            answers[key] = NoulAnswer(probability_yes=yes, confidence=confidence)
            native_probabilities[key] = {"yes": yes}
            continue
        native = answer.get("probabilities")
        probabilities = None
        if native is not None:
            probabilities = _distribution(native, model)
            native_probabilities[key] = native
        if isinstance(question, ChoiceQuestion):
            answers[key] = ChoiceAnswer(
                probabilities=probabilities, selected_id=answer.get("choice"), confidence=confidence
            )
        else:
            if probabilities is not None:
                if probabilities.keys() != {str(index) for index in range(len(question.levels))}:
                    raise ValueError("decision_answer_support")
                probabilities = {
                    level.id: probabilities[str(index)] for index, level in enumerate(question.levels)
                }
            answers[key] = ScoreAnswer(
                value=answer.get("score"), probabilities=probabilities, confidence=confidence
            )
    response = DecisionResponse(
        answers=answers, native_probabilities=native_probabilities, **_metadata(payload, model)
    )
    validate_decision_response(request, response)
    return response


@dataclass(frozen=True)
class OpenRouterDecisionProvider:
    model: str
    api_key: str = field(repr=False)
    timeout: float
    transport: httpx.AsyncBaseTransport | None = field(default=None, repr=False)

    async def evaluate(self, request: DecisionRequest) -> DecisionResponse:
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout, transport=self.transport, follow_redirects=False
            ) as client:
                response = await client.post(
                    DECISIONS_URL,
                    headers={"Authorization": f"Bearer {self.api_key}"},
                    json={
                        "model": self.model,
                        "state": request.state,
                        "questions": _questions(request),
                        "provider": {"allow_fallbacks": False},
                    },
                )
                response.raise_for_status()
        except httpx.TimeoutException:
            raise ProviderError("provider_timeout") from None
        except httpx.HTTPStatusError as error:
            raise ProviderError(_status_code(error.response.status_code)) from None
        except httpx.RequestError:
            raise ProviderError("provider_unavailable") from None
        except (TypeError, ValueError):
            raise ProviderError("provider_invalid_input") from None
        payload = None
        try:
            payload = response.json()
            if not isinstance(payload, dict) or "error" in payload:
                raise ValueError("decision_invalid_response")
            return _decode(payload, request, self.model)
        except (KeyError, TypeError, ValueError, ValidationError):
            metrics = _metadata(payload, self.model) if isinstance(payload, dict) else None
            raise ProviderError("provider_invalid_output", metrics) from None
