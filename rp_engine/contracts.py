from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.:-]{1,80}$")]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
Intent = Literal["acknowledge", "explain", "ask", "respond", "decline", "reassure", "listen"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Segment(Contract):
    kind: Literal["open", "move", "say", "thought", "wait", "invite", "look"]
    target: Key | None = None
    text: Text | None = None
    topic: Key | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if self.kind in {"open", "move", "invite"} and not self.target:
            raise ValueError("target is required")
        if self.kind in {"say", "thought"} and not self.text:
            raise ValueError("text is required")
        if self.text and self.kind not in {"say", "thought"}:
            raise ValueError("text is not allowed for physical actions")
        if self.topic and self.kind != "say":
            raise ValueError("topic is only allowed on dialogue")
        if self.target and self.kind in {"thought", "wait", "look"}:
            raise ValueError("target is not allowed")
        return self


class SessionCreate(Contract):
    scenario: Literal["golden", "locked"] = "golden"


class RetryRequest(Contract):
    client_request_id: Key
    expected_state_version: int = Field(ge=0)
    branch_id: Key


class TurnRequest(RetryRequest):
    segments: list[Segment] = Field(min_length=1, max_length=12)


class SwitchRequest(Contract):
    branch_id: Key
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class Candidate(Contract):
    npc_id: Key
    intent: Intent
    evidence_ids: list[Key] = Field(max_length=12)
    fact_ids: list[Key] = Field(max_length=5)


class CognitiveProposal(Contract):
    candidates: list[Candidate] = Field(max_length=8)


class WrittenMessage(Contract):
    step_id: Key
    speaker_id: Key
    text: Text


class ExpressionOutput(Contract):
    messages: list[WrittenMessage] = Field(max_length=8)
