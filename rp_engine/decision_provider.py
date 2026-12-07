"""Provider-neutral probability contract for actor-scoped decisions."""

from math import isclose
from typing import Annotated, Literal, Protocol

from pydantic import Field, FiniteFloat, Strict

from .contracts import Contract

Probability = Annotated[FiniteFloat, Strict(), Field(ge=0.0, le=1.0)]


class DecisionOption(Contract):
    id: str = Field(min_length=1)
    label: str = Field(min_length=1)


class NoulQuestion(Contract):
    kind: Literal["noul"] = "noul"
    question_id: str
    prompt: str


class ChoiceQuestion(Contract):
    kind: Literal["choice"] = "choice"
    question_id: str
    prompt: str
    options: list[DecisionOption] = Field(min_length=1)


class ScoreQuestion(Contract):
    kind: Literal["score"] = "score"
    question_id: str
    prompt: str
    levels: list[DecisionOption] = Field(min_length=2)


DecisionQuestion = Annotated[
    NoulQuestion | ChoiceQuestion | ScoreQuestion, Field(discriminator="kind")
]


class NoulAnswer(Contract):
    kind: Literal["noul"] = "noul"
    probability_yes: Probability
    confidence: Probability | None = None


class ChoiceAnswer(Contract):
    kind: Literal["choice"] = "choice"
    probabilities: dict[str, Probability]
    selected_id: str | None = None
    confidence: Probability | None = None


class ScoreAnswer(Contract):
    kind: Literal["score"] = "score"
    probabilities: dict[str, Probability] | None = None
    value: FiniteFloat | None = None
    confidence: Probability | None = None


DecisionAnswer = Annotated[NoulAnswer | ChoiceAnswer | ScoreAnswer, Field(discriminator="kind")]


class DecisionRequest(Contract):
    actor_id: str
    revision: int = Field(ge=0)
    state: dict
    questions: list[DecisionQuestion] = Field(min_length=1)


class DecisionResponse(Contract):
    answers: dict[str, DecisionAnswer]
    provider: str | None = None
    model_id: str | None = None
    usage: dict[str, int] = Field(default_factory=dict)
    upstream: str | None = None
    request_id: str | None = None
    cost_usd: FiniteFloat | None = Field(default=None, ge=0)
    native_probabilities: dict[str, dict[str, Probability]] = Field(default_factory=dict)


class DecisionProvider(Protocol):
    async def evaluate(self, request: DecisionRequest) -> DecisionResponse: ...


def validate_decision_response(request: DecisionRequest, response: DecisionResponse) -> None:
    questions = {question.question_id: question for question in request.questions}
    if len(questions) != len(request.questions) or questions.keys() != response.answers.keys():
        raise ValueError("decision_answer_ids")
    for question_id, question in questions.items():
        answer = response.answers[question_id]
        if question.kind != answer.kind:
            raise ValueError("decision_answer_kind")
        if isinstance(question, NoulQuestion):
            continue
        options = question.options if isinstance(question, ChoiceQuestion) else question.levels
        support = {option.id for option in options}
        if len(support) != len(options):
            raise ValueError("decision_answer_support")
        if isinstance(answer, ScoreAnswer):
            if answer.value is not None and not 0 <= answer.value <= len(options) - 1:
                raise ValueError("decision_answer_score")
            if answer.probabilities is None and answer.value is None:
                raise ValueError("decision_answer_score")
        if answer.probabilities is not None:
            if support != answer.probabilities.keys():
                raise ValueError("decision_answer_support")
            if not isclose(sum(answer.probabilities.values()), 1.0, abs_tol=1e-6):
                raise ValueError("decision_answer_probability")
        if (
            isinstance(answer, ChoiceAnswer)
            and answer.selected_id is not None
            and answer.selected_id not in support
        ):
            raise ValueError("decision_answer_selection")
