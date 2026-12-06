"""Local turn hooks and validated event dispatch."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import Field

from .contracts import Contract

HookName = Literal[
    "before_cognition",
    "after_cognition",
    "before_action",
    "after_action",
    "before_expression",
    "after_expression",
    "before_commit",
    "after_commit",
]


@dataclass(frozen=True)
class HookNotice:
    session_id: str
    generation_id: str
    stage: str
    action_id: str | None = None
    action_kind: str | None = None
    outcome: str | None = None


HookObservers = Mapping[HookName, tuple[Callable[[HookNotice], None], ...]]
ActionObserver = Callable[[HookName, dict], None]


class SemanticEvent(Contract):
    id: str = Field(min_length=1)
    turn: int = Field(ge=1)
    world_clock: int = Field(ge=0)
    actor_id: str = Field(min_length=1)
    kind: str = Field(min_length=1)
    location: str
    payload: dict
    witnesses: list[str]


class EventBus:
    """Validate the whole batch before dispatching it in causal order."""

    def __init__(
        self, records: Iterable[dict], *, turn: int, base_clock: int, end_clock: int
    ) -> None:
        events = tuple(SemanticEvent.model_validate(record) for record in records)
        seen: set[str] = set()
        previous_clock = base_clock
        for event in events:
            cause = event.payload.get("caused_by")
            if (
                event.id in seen
                or event.turn != turn
                or not previous_clock <= event.world_clock <= end_clock
                or (cause is not None and (not isinstance(cause, str) or cause not in seen))
                or event.kind in {"thought", "emotion", "intention", "ooc"}
            ):
                raise ValueError("invalid_event_sequence")
            seen.add(event.id)
            previous_clock = event.world_clock
        self.events = events

    def dispatch(self, reducers: Mapping[str, Callable[[SemanticEvent], None]]) -> None:
        for event in self.events:
            if reducer := reducers.get(event.kind):
                reducer(event.model_copy(deep=True))


@dataclass
class APIBudgetGuard:
    limit: int = 2
    calls: int = 0

    def reserve(self) -> None:
        if self.calls >= min(self.limit, 2):
            raise ValueError("api_budget_exhausted")
        self.calls += 1
