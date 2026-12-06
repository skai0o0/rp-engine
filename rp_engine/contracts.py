from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_.:-]{1,80}$")]
ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=240)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=1600)]
Intent = Literal["acknowledge", "explain", "ask", "respond", "decline", "reassure", "listen"]
Volume = Literal["whisper", "normal", "shout"]
Modality = Literal["speech", "action", "thought", "uncertain"]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Segment(Contract):
    kind: Literal[
        "open",
        "close",
        "move",
        "say",
        "emote",
        "thought",
        "wait",
        "invite",
        "look",
        "take",
        "drop",
        "use",
        "interact",
    ]
    target: Key | None = None
    text: Text | None = None
    topic: Key | None = None
    volume: Volume | None = None
    modality: Modality | None = None

    @model_validator(mode="after")
    def check_fields(self):
        if (
            self.kind in {"open", "close", "move", "invite", "take", "drop", "use"}
            and not self.target
        ):
            raise ValueError("target is required")
        if self.kind == "interact" and (not self.target or not self.text):
            raise ValueError("target and text are required")
        if self.kind in {"say", "emote", "thought"} and not self.text:
            raise ValueError("text is required")
        if self.text and self.kind not in {"say", "emote", "thought", "interact"}:
            raise ValueError("text is not allowed for physical actions")
        if self.topic and self.kind != "say":
            raise ValueError("topic is only allowed on dialogue")
        if self.volume is not None and self.kind != "say":
            raise ValueError("volume is only allowed on dialogue")
        if self.target and self.kind in {"thought", "wait", "look"}:
            raise ValueError("target is not allowed")
        return self


class SessionCreate(Contract):
    scenario: Key = "golden"
    world_id: Key | None = None
    genre: Key | None = None


class ModelProfilesUpdate(Contract):
    cognition_model: str = Field(min_length=1, max_length=120)
    expression_model: str = Field(min_length=1, max_length=120)


class GenreUpdateRequest(Contract):
    genre: Key
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class RetryRequest(Contract):
    client_request_id: Key
    expected_state_version: int = Field(ge=0)
    branch_id: Key
    mode: Literal["expression", "decision", "full"] = "expression"
    recompile_acc: bool = False
    exclude_action_ids: list[Key] = Field(default_factory=list, max_length=16)
    decision_seed: int | None = None
    decision_temperature: float | None = Field(default=None, ge=0.0, le=1.0)


class EditTurnRequest(Contract):
    client_request_id: Key
    expected_state_version: int = Field(ge=0)
    branch_id: Key
    segments: list[Segment] | None = Field(default=None, max_length=12)
    raw_text: Text | None = None
    default_target: Key | None = None
    recompile_acc: bool = False

    @model_validator(mode="after")
    def check_body(self):
        if (self.segments is None) == (self.raw_text is None):
            raise ValueError("Provide either structured segments or raw_text")
        if self.segments is not None and not self.segments:
            raise ValueError("segments cannot be empty")
        return self


class AccUpdateRequest(Contract):
    enabled: bool
    mode: Literal["automatic", "advanced", "expert"] = "automatic"
    entries: list[dict] = Field(default_factory=list, max_length=60)
    limits: dict | None = None
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class AccPreviewRequest(Contract):
    draft_text: Text | None = None
    view_scope: Literal["player", "debug"] = "debug"


class SessionRenameRequest(Contract):
    title: ShortText


class WorldCreateRequest(Contract):
    id: Key
    name: ShortText
    default_genre: Key = "slice_of_life"
    scenario_id: Key = "default"
    scenario_label: ShortText = "Kịch bản mặc định"
    locations: dict
    edges: list[dict] = Field(default_factory=list)
    doors: dict = Field(default_factory=dict)
    items: dict = Field(default_factory=dict)
    positions: dict
    actors: dict
    relationships: dict = Field(default_factory=dict)
    world_truths: dict = Field(default_factory=dict)
    assets: dict = Field(default_factory=dict)


class WorldImportRequest(Contract):
    payload: dict


class SessionImportRequest(Contract):
    scenario: Key = "golden"
    world_id: Key | None = None
    state: dict
    messages: list[dict] = Field(default_factory=list, max_length=2000)

    @model_validator(mode="after")
    def check_state(self):
        for required in ("turn", "clock_seconds", "positions", "doors", "relationships"):
            if required not in self.state:
                raise ValueError(f"state missing required key: {required}")
        return self


class TurnRequest(Contract):
    client_request_id: Key
    expected_state_version: int = Field(ge=0)
    branch_id: Key
    segments: list[Segment] | None = Field(default=None, min_length=1, max_length=12)
    raw_text: Text | None = None
    default_target: Key | None = None

    @model_validator(mode="after")
    def check_mode(self):
        if (self.segments is None) == (self.raw_text is None):
            raise ValueError("Provide either segments or raw_text")
        if self.raw_text is None and self.default_target is not None:
            raise ValueError("default_target is only allowed with raw_text")
        return self


class SwitchRequest(Contract):
    branch_id: Key
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class AssetCreateRequest(Contract):
    id: Key
    type: Literal[
        "world_cover",
        "character_portrait",
        "location_background",
        "item_icon",
        "achievement_icon",
        "chapter_cover",
        "memory_cg",
    ]
    entity_id: Key
    world_id: Key | None = None
    expression: str = Field(default="neutral", max_length=40)
    outfit: str = Field(default="default", max_length=40)
    time_of_day: str | None = Field(default=None, max_length=24)
    url: str | None = Field(default=None, max_length=512)
    data_base64: str | None = Field(default=None, max_length=500_000)
    mime_type: str | None = Field(default=None, max_length=40)


class PluginsUpdateRequest(Contract):
    enabled: bool
    modules: dict[str, bool] = Field(default_factory=dict)
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class PluginActionRequest(Contract):
    action: Literal["unlock_skill", "craft_item", "equip_item"]
    target_id: Key
    expected_branch_id: Key
    expected_state_version: int = Field(ge=0)


class WorldPublishRequest(Contract):
    author: str = Field(default="Tác giả nội bộ", max_length=80)
    description: str = Field(default="", max_length=280)
    tags: list[str] = Field(default_factory=list, max_length=8)


class CommunityInstallRequest(Contract):
    custom_id: Key | None = None


class ActionScores(Contract):
    goal_alignment: float = Field(default=0.5, ge=0.0, le=1.0)
    emotional_alignment: float = Field(default=0.5, ge=0.0, le=1.0)
    social_benefit: float = Field(default=0.5, ge=0.0, le=1.0)
    personal_cost: float = Field(default=0.5, ge=0.0, le=1.0)


class EmotionDelta(Contract):
    metric: Literal[
        "anger",
        "trust",
        "concern",
        "curiosity",
        "joy",
        "sadness",
        "fear",
        "anxiety",
        "frustration",
        "relief",
        "hope",
        "affection",
        "satisfaction",
        "stress",
        "affinity",
        "respect",
        "familiarity",
        "attachment",
        "resentment",
        "tension",
    ]
    delta: float = Field(ge=-0.5, le=0.5)


class BeliefProposal(Contract):
    proposition: ShortText
    confidence: float = Field(ge=0.0, le=1.0)


class Candidate(Contract):
    npc_id: Key
    intent: Intent
    evidence_ids: list[Key] = Field(max_length=12)
    fact_ids: list[Key] = Field(max_length=5)
    target_id: Key = "user"
    cue: str = Field(default="", max_length=240)
    secondary_intent: Literal[
        "none",
        "acknowledge",
        "explain",
        "ask",
        "respond",
        "decline",
        "reassure",
        "listen",
    ] = "none"
    scores: ActionScores = Field(default_factory=ActionScores)
    emotion_deltas: list[EmotionDelta] = Field(default_factory=list, max_length=4)
    belief_proposals: list[BeliefProposal] = Field(default_factory=list, max_length=2)
    new_questions: list[ShortText] = Field(default_factory=list, max_length=2)
    reference_ids: list[Key] = Field(default_factory=list, max_length=6)


class CognitiveProposal(Contract):
    candidates: list[Candidate] = Field(max_length=8)


class WrittenMessage(Contract):
    step_id: Key
    speaker_id: Key
    text: Text
    speech_act: str = Field(default="", max_length=60)
    emotion_tone: str = Field(default="", max_length=60)


class ExpressionOutput(Contract):
    messages: list[WrittenMessage] = Field(max_length=8)
