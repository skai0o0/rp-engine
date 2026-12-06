# 03. Mô hình Dữ liệu, Schemas, SQLite DDL & API Contracts

Tài liệu này định nghĩa toàn bộ hợp đồng dữ liệu (`Pydantic v2` làm Single Source of Schema, tự động sinh TypeScript qua `openapi-typescript`), lược đồ cơ sở dữ liệu vật lý `SQLite + FTS5 + sqlite-vec` và giao diện REST/SSE của **FastAPI** cho **Roleplay Harness V1**.

---

## 1. 15 Kho Dữ liệu Logic & Quy tắc Định kiểu Mở rộng

### 1.1. 15 Kho Dữ liệu Logic (Logical Stores)
Dù lưu chung trong một file SQLite ở V1, các phân hệ phải đọc/ghi theo 15 miền logic tách biệt:

| Nhóm | Kho dữ liệu | Trách nhiệm chính |
|---|---|---|
| **Thực tại & Không gian** | `World State` | Thực tại hiện hành theo nhánh (`world_time`, `turn`, các thực thể đang hiện diện) |
| | `Location Graph` | Cây phân cấp địa điểm (`parent_id`) và đồ thị kết nối (`LocationEdge`) |
| | `Object State` | Trạng thái đồ vật, cửa (`open/closed/locked`), vật phẩm đang cầm/nằm ở đâu |
| | `World Clock` | Thời gian giả lập và tiến trình thời gian tích lũy |
| | `Activity State` | Hoạt động đang diễn ra, task queue, duration, cooldown |
| **Tâm lý & Xã hội** | `Character Profile` | Bản sắc, trục tính cách 6 chiều, trọng số quyết định, kỹ năng, biên giới |
| | `Emotion State` | Trạng thái cảm xúc động và động lực ngắn hạn của từng nhân vật |
| | `Relationship State` | Đồ thị quan hệ có hướng (`trust`, `affection`, `respect`, `tension`) |
| | `Address State` | Ma trận xưng hô tiếng Việt có hướng (`self/other`, ngữ cảnh, chính sách chuyển đổi) |
| | `Goal State` | Mục tiêu hiện tại và độ ưu tiên của từng nhân vật |
| **Tri thức & Ký ức** | `Knowledge State` | Sự kiện/thông tin nhân vật biết kèm nguồn thu nhận (`KnowledgeRecord`) |
| | `Belief State` | Niềm tin, giả thuyết, tin đồn kèm độ tin cậy & bằng chứng (`BeliefRecord`) |
| | `Question Store` | Các câu hỏi còn bỏ ngỏ chưa có lời giải (`OpenQuestion`) |
| | `Memory Store` | Ký ức cá nhân kèm vòng đời suy giảm và `retrieval_questions` (`MemoryRecord`) |
| **Lịch sử** | `Event Store` | Nhật ký bất biến các sự kiện đã xác thực (không bị xóa khi nhân vật quên) |

### 1.2. Quy tắc định kiểu cho 15 trạng thái mở rộng (Extended State Typing)
Tuyệt đối **không làm phẳng mọi trạng thái thành số thực `0.0–1.0`**. Định kiểu đúng cấu trúc cho 15 nhóm mở rộng:
- **ID / Enum / Reference:** `Spatial State` (location ID, tọa độ tương đối), `Posture State` (`sitting | standing | lying`), `Speech Style State`.
- **State Machine / Task Object:** `Activity State` (gồm `status`, `started_at`, `duration_sec`, `progress`, `interruptible`), `Pending Event State`.
- **Structured Condition Object:** `Commitment State` (lời hứa kèm người hứa, người nhận, hạn, điều kiện hoàn thành `completion_conditions`), `Conflict State`, `Plot State`.
- **ACL / Rule / Graph Record:** `Boundary State` (danh sách điều cấm kỵ/ngưỡng chịu đựng), `Capability State`, `Inventory State` (số lượng + quyền sở hữu), `Habit State`, `Topic State`, `Physical State` & `Environment State` (nhiều trường vật lý như ánh sáng, độ ồn, khóa cửa).

---

## 2. Core Pydantic v2 Schemas (Contract-First)

Mọi model ranh giới sử dụng `ConfigDict(extra="forbid")` để phát hiện sớm trường thừa/sai tên từ LLM hoặc cấu hình.

### 2.1. Input & Semantic Segments (`input/`)

API hiện nhận danh sách `segments` theo thứ tự. `kind` chọn thao tác cụ thể (ví dụ `say`, `open` hoặc `emote`) và runtime dẫn xuất kênh tương ứng. `modality` nhận 10 giá trị trong contract bên dưới. Các giá trị cũ `speech`, `action`, `thought` vẫn được chấp nhận khi đọc dữ liệu đầu vào. Kernel xử lý `thought` trong bộ nhớ tạm trước khi lưu input và trước khi dựng payload cho model.

```python
from __future__ import annotations
from datetime import datetime
from typing import Any, Literal
from pydantic import BaseModel, ConfigDict, Field

ChannelType = Literal[
    "speech", "action", "thought", "emotion",
    "expression", "intention", "narration", "ooc"
]

ModalityType = Literal[
    "performed", "attempted", "intended", "imagined", "hypothetical",
    "remembered", "negated", "quoted", "claimed", "uncertain"
]

VisibilityScope = Literal["public", "observable", "audible", "owner_only", "system_only"]

AuthorityMode = Literal["strict_simulation", "collaborative_story", "author_mode"]

class TypedInputSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    order: int = Field(ge=0)
    type: ChannelType
    content: str
    actor_id: str = "user"
    target_ids: list[str] = Field(default_factory=list)
    modality: ModalityType = "uncertain"
    channel: Literal["verbal", "visual", "internal", "system"] = "verbal"
    visibility: VisibilityScope = "public"
    volume: Literal["whisper", "normal", "shout"] = "normal"

class ParsedUserInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: int
    branch_id: str
    actor_id: str = "user"
    authority_mode: AuthorityMode = "strict_simulation"
    raw_text_ui_only: str
    segments: list[TypedInputSegment]
    stripped_private_segment_ids: list[str] = Field(default_factory=list)
```

### 2.2. World Graph, World State & Objects (`simulation/`, `state/`)

```python
class LocationProperties(BaseModel):
    model_config = ConfigDict(extra="forbid")

    privacy: Literal["public", "semi_private", "private"] = "public"
    capacity: int = Field(default=8, ge=1)
    ambient_noise: float = Field(default=0.1, ge=0.0, le=1.0)
    description: str = ""

class LocationNode(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    parent_id: str | None = None
    type: Literal["region", "building", "floor", "room", "outdoor", "virtual_channel"]
    properties: LocationProperties = Field(default_factory=LocationProperties)
    status: Literal["official", "pending_validation"] = "official"

class LocationEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_location_id: str
    to_location_id: str
    connection_type: Literal["open_path", "door", "stairs", "window", "digital_channel"]
    door_object_id: str | None = None
    bidirectional: bool = True
    sound_attenuation_open: float = Field(default=0.2, ge=0.0, le=1.0)
    sound_attenuation_closed: float = Field(default=0.85, ge=0.0, le=1.0)
    line_of_sight_when_open: bool = True

class ObjectState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    location_id: str | None = None
    owner_id: str | None = None
    holder_id: str | None = None
    properties: dict[str, Any] = Field(default_factory=dict)  # vd: {"state": "closed", "locked": False}

class CharacterRuntimeState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str
    location_id: str
    posture: Literal["sitting", "standing", "lying", "moving"] = "standing"
    activity: str = "idle"
    energy: float = Field(default=0.8, ge=0.0, le=1.0)
    patience: float = Field(default=0.6, ge=0.0, le=1.0)
    emotions: dict[str, float] = Field(default_factory=dict)  # vd: {"anger": 0.75, "concern": 0.1}
    attention: dict[str, Any] = Field(default_factory=dict) # primary_focus, alertness, distraction, engagement
    active_goal: str | None = None

class WorldState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    world_id: str
    branch_id: str
    state_version: int = Field(ge=0)
    turn: int = Field(ge=0)
    world_time: datetime
    characters: dict[str, CharacterRuntimeState]
    objects: dict[str, ObjectState] = Field(default_factory=dict)
    environment: dict[str, Any] = Field(default_factory=dict)
```

### 2.3. Character Profile, Decision Profile, Relationships & Addressing (`characters/`, `context/`)

```python
class PersonalityAxes(BaseModel):
    model_config = ConfigDict(extra="forbid")

    autonomy: float = Field(ge=0.0, le=1.0)
    agreeableness: float = Field(ge=0.0, le=1.0)
    empathy: float = Field(ge=0.0, le=1.0)
    impulsivity: float = Field(ge=0.0, le=1.0)
    assertiveness: float = Field(ge=0.0, le=1.0)
    curiosity: float = Field(ge=0.0, le=1.0)

class DecisionWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")

    goal_alignment: float = Field(ge=0.0, le=1.0)
    emotional_alignment: float = Field(ge=0.0, le=1.0)
    social_benefit: float = Field(ge=0.0, le=1.0)
    cost_avoidance: float = Field(ge=0.0, le=1.0)

class DecisionProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str
    personality: PersonalityAxes
    decision_weights: DecisionWeights
    dynamic_state: dict[str, float] = Field(default_factory=dict)  # energy, patience, annoyance, social_need, engagement

class CharacterProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    name: str
    aliases: list[str] = Field(default_factory=list)
    speaking_style: str
    core_identity: str
    boundaries: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    decision_profile: DecisionProfile

class RelationshipEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: str
    target_id: str
    relationship_type: str
    trust: float = Field(ge=0.0, le=1.0)
    affection: float = Field(ge=0.0, le=1.0)
    respect: float = Field(ge=0.0, le=1.0)
    tension: float = Field(ge=0.0, le=1.0)

class AddressPair(BaseModel):
    model_config = ConfigDict(extra="forbid")

    self_term: str
    other_term: str

class AddressTransitionPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requires_relationship_event: bool = True
    min_trust_threshold: float | None = Field(default=None, ge=0.0, le=1.0)

class AddressRuleEdge(BaseModel):
    model_config = ConfigDict(extra="forbid")

    speaker_id: str
    target_id: str
    default: AddressPair
    variants: dict[str, AddressPair] = Field(default_factory=dict)  # vd: {"formal": ..., "angry": ...}
    active_variant: str = "default"
    transition_policy: AddressTransitionPolicy = Field(default_factory=AddressTransitionPolicy)
```

### 2.4. Question Engine, Memory, Knowledge & Belief (`context/`, `memory/`)

```python
class QuestionTemplate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    template: str
    parameters: list[str]
    resolver: str
    retrieval_type: Literal["exact", "graph", "hybrid_rag"]
    cache_scope: Literal["state_version", "turn", "session"] = "state_version"
    required: bool = False

class QuestionTrigger(BaseModel):
    model_config = ConfigDict(extra="forbid")

    trigger: Literal["movement", "speech", "contact", "recall", "object_interaction"]
    questions: list[str]

class OpenQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question_id: str
    branch_id: str
    owner: str
    question: str
    status: Literal["unresolved", "partially_resolved", "resolved", "abandoned"] = "unresolved"
    curiosity: float = Field(ge=0.0, le=1.0)
    importance: float = Field(ge=0.0, le=1.0)
    created_at_turn: int
    related_entities: list[str] = Field(default_factory=list)
    resolution_conditions: list[str] = Field(default_factory=list)

class MemoryRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    memory_id: str
    branch_id: str
    owner_id: str
    event_type: Literal["episodic", "observation", "thought", "hearsay", "semantic", "procedural"]
    content: str
    access_scope: list[str]  # Danh sách entity_id được phép đọc (Knowledge ACL)
    retrieval_questions: list[str] = Field(default_factory=list)
    importance: float = Field(ge=0.0, le=1.0)
    emotional_intensity: float = Field(ge=0.0, le=1.0)
    recall_strength: float = Field(default=1.0, ge=0.0, le=1.0)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    recall_count: int = Field(default=0, ge=0)
    source_event_ids: list[str] = Field(default_factory=list)
    created_at_turn: int
    last_recalled_at_turn: int | None = None
    status: Literal["active", "faded", "archived"] = "active"

class KnowledgeRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    knowledge_id: str
    branch_id: str
    owner: str
    fact: str
    source: str
    acquisition: Literal["witnessed", "heard_directly", "told_hearsay", "inferred", "initial"]
    confidence: float = Field(ge=0.0, le=1.0)
    turn: int

class BeliefRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    belief_id: str
    branch_id: str
    owner: str
    proposition: str
    confidence: float = Field(ge=0.0, le=1.0)
    source_chain: list[str] = Field(default_factory=list)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    truth_status_in_world: Literal["verified_true", "verified_false", "unverified"] = "unverified"
    updated_at_turn: int
```

### 2.5. Hợp đồng hai LLM & Decision Engine (`cognition/`, `decision/`, `expression/`)

```python
class ProposedInputEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    segment_id: str | None = None
    type: str
    actor: str
    target: str | None = None
    from_location: str | None = None
    to_location: str | None = None
    object_id: str | None = None
    modality: ModalityType = "performed"
    claim_content: str | None = None

class CandidateAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    type: str
    target_id: str | None = None
    requires: dict[str, Any] = Field(default_factory=dict)          # Conditional Behavior Planning
    evidence_event_ids: list[str] = Field(default_factory=list)    # Semantic Firewall check
    goal_alignment: float = Field(ge=0.0, le=1.0)
    emotional_alignment: float = Field(ge=0.0, le=1.0)
    social_benefit: float = Field(ge=0.0, le=1.0)
    personal_cost: float = Field(ge=0.0, le=1.0)
    delivery_intent: str = ""
    decision_basis: str = ""                                       # Chống lười suy luận

class BeliefUpdateProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposition: str
    confidence_after: float = Field(ge=0.0, le=1.0)
    evidence_event_ids: list[str] = Field(default_factory=list)

class CharacterCognitionProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    character_id: str
    perception_summary: str
    current_goal: str
    emotional_state: str
    conflict: str = ""
    emotion_delta: dict[str, float] = Field(default_factory=dict)
    desires: list[str] = Field(default_factory=list)
    belief_updates: list[BeliefUpdateProposal] = Field(default_factory=list)
    candidate_actions: list[CandidateAction]
    new_open_questions: list[str] = Field(default_factory=list)

class EntityProposal(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: Literal["propose_entity"] = "propose_entity"
    request_id: str
    entity_type: Literal["location", "character", "object"]
    name: str
    parent: str
    connected_to: list[str] = Field(default_factory=list)
    status: Literal["pending_validation"] = "pending_validation"

class CognitiveProposal(BaseModel):
    """Output contract chung của model Cognition (API Call #1), sau khi ModelAdapter chuẩn hóa."""
    model_config = ConfigDict(extra="forbid")

    proposed_events: list[ProposedInputEvent] = Field(default_factory=list)
    character_cognitions: dict[str, CharacterCognitionProposal]
    entity_proposals: list[EntityProposal] = Field(default_factory=list)
    narrative_proposals: list[str] = Field(default_factory=list)

class MicroTurnStep(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_step_id: str
    order: int
    speaker_id: str
    action_type: str
    target_ids: list[str] = Field(default_factory=list)
    delivery_intent: str
    permitted_facts: list[str] = Field(default_factory=list)
    forbidden_outcomes: list[str] = Field(default_factory=list)
    addressing: dict[str, AddressPair] = Field(default_factory=dict)  # target_id -> self/other

class ExecutionContract(BaseModel):
    """Checkpoint S2 — đầu vào duy nhất về kế hoạch cho Gemma (API Call #2)."""
    model_config = ConfigDict(extra="forbid")

    turn_id: int
    branch_id: str
    ordered_micro_turns: list[MicroTurnStep]
    allowed_actions_by_character: dict[str, list[str]]
    voice_and_style_context: dict[str, str]
    stopping_conditions: list[str]
    raw_user_input_included: Literal[False] = False

# Ghi chú mở rộng Level 7 (Phase 7): Khi bật Cognitive Knowledge Engine (08-LEVEL7-COGNITIVE-KNOWLEDGE.md §12–14),
# CharacterCognitionProposal bổ sung các trường `interpretations` (gồm `reference_ids` tách biệt với `evidence_ids`)
# và `appraisal` (pleasantness, expectedness, goal_congruence, social_significance...).

class ExpressionSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["speech", "action", "expression", "thought", "narration"]
    content: str
    target_ids: list[str] = Field(default_factory=list)

class ExpressionMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    step_id: int
    plan_step_id: str
    speaker_id: str
    speech_act: str
    segments: list[ExpressionSegment]

class ExpressionOutput(BaseModel):
    """Output contract chung của các profile Gemma (API Call #2 qua JSON Schema hoặc arguments của `emit_roleplay_turn`)."""
    model_config = ConfigDict(extra="forbid")

    messages: list[ExpressionMessage]
```

Trong runtime, `rp_engine.contracts.CognitiveProposal` dùng `candidates` và tối đa 3 `entity_proposals`. `request_id` dẫn tới sự kiện `discover_entity` hợp lệ ở S1. Địa điểm phải khai báo `connected_to=[parent]`; vật phẩm và nhân vật dùng danh sách rỗng. Snapshot lưu registry và không đổi graph tĩnh của gói thế giới.

### 2.6. Events, State Delta, Turn Record & Branching (`kernel/`, `state/`, `session/`)

API event hiện lưu `id`, `turn`, `world_clock`, `actor_id`, `kind`, `location`, `payload` và `witnesses` theo nhánh. `payload.caused_by` trỏ về sự kiện đã xảy ra trước trong cùng batch. Generation lưu trace ở `metrics.lifecycle`, pin hai prompt ở `metrics.prompt_versions` và ghi riêng dữ liệu `S1` và `S2`.

```python
class SemanticEvent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    event_id: str
    branch_id: str
    turn_id: int
    type: str
    actor: str
    target: str | None = None
    caused_by: list[str] = Field(default_factory=list)
    world_timestamp: datetime
    visibility: VisibilityScope
    perception: dict[str, Literal["full", "partial", "none"]] = Field(default_factory=dict)
    payload: dict[str, Any] = Field(default_factory=dict)

class StateDelta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_state_version: int
    locations: dict[str, str] = Field(default_factory=dict)
    objects: dict[str, dict[str, Any]] = Field(default_factory=dict)
    emotions: dict[str, dict[str, float]] = Field(default_factory=dict)
    relationships: dict[str, dict[str, float]] = Field(default_factory=dict)  # key: "speaker:target"
    knowledge_added: list[str] = Field(default_factory=list)
    beliefs_updated: list[str] = Field(default_factory=list)
    memory_added: list[str] = Field(default_factory=list)
    questions_resolved: list[str] = Field(default_factory=list)
    questions_created: list[str] = Field(default_factory=list)
    clock_delta_seconds: int = Field(default=0, ge=0)

class ValidationResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["passed", "failed_repaired", "failed_aborted"]
    violations: list[dict[str, Any]] = Field(default_factory=list)

class TurnPersistenceSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")

    committed_events: list[str] = Field(default_factory=list)
    state_delta: StateDelta
    memory_added: list[str] = Field(default_factory=list)
    knowledge_added: list[str] = Field(default_factory=list)
    questions_resolved: list[str] = Field(default_factory=list)

class TurnMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    schema_version: int = 1
    prompt_versions: dict[str, str]
    policy_version: int
    knowledge_version: str | None = None
    retrieved_reference_ids: list[str] = Field(default_factory=list)
    acc_profile_version: int | None = None
    acc_activation_seed: int | None = None
    acc_active_entry_ids: list[str] = Field(default_factory=list)
    api_calls: int = Field(ge=0, le=2)
    retry_type: Literal["none", "full", "decision", "expression", "edit_input"] = "none"

class TurnRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    turn_id: int
    branch_id: str
    parent_state_version: int
    resulting_state_version: int | None = None
    parsed_input: ParsedUserInput
    checkpoint_s1_cognition: CognitiveProposal | None = None
    checkpoint_s2_execution_plan: ExecutionContract | None = None
    expression_output: ExpressionOutput | None = None
    validation: ValidationResult
    persistence: TurnPersistenceSummary | None = None
    metadata: TurnMetadata

class BranchRecord(BaseModel):
    model_config = ConfigDict(extra="forbid")

    branch_id: str
    session_id: str
    parent_branch_id: str | None = None
    forked_from_turn_id: int | None = None
    forked_from_state_version: int
    head_state_version: int
    is_active: bool = True
    created_at: datetime

class StateSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    snapshot_id: str
    branch_id: str
    turn_id: int
    checkpoint_stage: Literal["S0", "S1", "S2", "S3"]
    state_version: int
    world_state: WorldState
    relationships_json: dict[str, Any]
    address_rules_json: dict[str, Any]
    cognition_json: CognitiveProposal | None = None
    execution_plan_json: ExecutionContract | None = None
```

---

## 3. Lược đồ SQLite Vật lý (`DDL` + `FTS5` + `sqlite-vec`)

File DB đơn sử dụng `WAL` và kiểm tra khóa ngoại ngay khi mở kết nối. Toàn bộ dữ liệu động gắn `branch_id` hoặc `state_version` để cô lập nhánh tuyệt đối.

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

-- 1. Quản lý phiên và nhánh dòng thời gian
CREATE TABLE branches (
    branch_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    parent_branch_id TEXT REFERENCES branches(branch_id),
    forked_from_turn_id INTEGER,
    forked_from_state_version INTEGER NOT NULL DEFAULT 0,
    head_state_version INTEGER NOT NULL DEFAULT 0,
    is_active INTEGER NOT NULL DEFAULT 0 CHECK (is_active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE snapshots (
    snapshot_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    turn_id INTEGER NOT NULL,
    checkpoint_stage TEXT NOT NULL CHECK (checkpoint_stage IN ('S0', 'S1', 'S2', 'S3')),
    state_version INTEGER NOT NULL,
    payload_json TEXT NOT NULL,
    prompt_versions_json TEXT NOT NULL,
    policy_version INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (branch_id, turn_id, checkpoint_stage)
);

-- 2. Nhật ký lượt và sự kiện bất biến
CREATE TABLE turn_records (
    turn_id INTEGER NOT NULL,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    parent_state_version INTEGER NOT NULL,
    resulting_state_version INTEGER,
    parsed_input_json TEXT NOT NULL,
    cognition_json TEXT,
    execution_plan_json TEXT,
    expression_json TEXT,
    validation_json TEXT NOT NULL,
    persistence_json TEXT,
    metadata_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY (branch_id, turn_id)
);

CREATE TABLE events (
    event_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    turn_id INTEGER NOT NULL,
    type TEXT NOT NULL,
    actor TEXT NOT NULL,
    target TEXT,
    caused_by_json TEXT NOT NULL DEFAULT '[]',
    world_timestamp TEXT NOT NULL,
    visibility TEXT NOT NULL,
    perception_json TEXT NOT NULL,
    payload_json TEXT NOT NULL
);
CREATE INDEX idx_events_branch_turn ON events(branch_id, turn_id);

-- 3. Thực tại, không gian, nhân vật, quan hệ & xưng hô
CREATE TABLE world_states (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    state_version INTEGER NOT NULL,
    turn INTEGER NOT NULL,
    world_time TEXT NOT NULL,
    characters_json TEXT NOT NULL,
    objects_json TEXT NOT NULL,
    environment_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (branch_id, state_version)
);

CREATE TABLE locations (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    location_id TEXT NOT NULL,
    name TEXT NOT NULL,
    parent_id TEXT,
    type TEXT NOT NULL,
    properties_json TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'official',
    PRIMARY KEY (branch_id, location_id)
);

CREATE TABLE location_edges (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    edge_id TEXT NOT NULL,
    from_location_id TEXT NOT NULL,
    to_location_id TEXT NOT NULL,
    connection_type TEXT NOT NULL,
    door_object_id TEXT,
    bidirectional INTEGER NOT NULL DEFAULT 1,
    properties_json TEXT NOT NULL,
    PRIMARY KEY (branch_id, edge_id)
);

CREATE TABLE characters (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    character_id TEXT NOT NULL,
    name TEXT NOT NULL,
    profile_json TEXT NOT NULL,
    PRIMARY KEY (branch_id, character_id)
);

CREATE TABLE relationships (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    relationship_type TEXT NOT NULL,
    trust REAL NOT NULL,
    affection REAL NOT NULL,
    respect REAL NOT NULL,
    tension REAL NOT NULL,
    PRIMARY KEY (branch_id, speaker_id, target_id)
);

CREATE TABLE address_rules (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    speaker_id TEXT NOT NULL,
    target_id TEXT NOT NULL,
    default_json TEXT NOT NULL,
    variants_json TEXT NOT NULL,
    active_variant TEXT NOT NULL DEFAULT 'default',
    transition_policy_json TEXT NOT NULL,
    PRIMARY KEY (branch_id, speaker_id, target_id)
);

CREATE TABLE activities (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    activity_id TEXT NOT NULL,
    character_id TEXT NOT NULL,
    task_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'paused', 'completed', 'cancelled')),
    started_at_world_time TEXT NOT NULL,
    duration_seconds INTEGER NOT NULL,
    progress REAL NOT NULL DEFAULT 0.0,
    payload_json TEXT NOT NULL DEFAULT '{}',
    PRIMARY KEY (branch_id, activity_id)
);

-- 4. Ký ức, Tri thức, Niềm tin, Câu hỏi tồn đọng & Hybrid RAG
CREATE TABLE memories (
    memory_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    owner_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    content TEXT NOT NULL,
    access_scope_json TEXT NOT NULL,      -- JSON array chứa entity_id được phép đọc
    importance REAL NOT NULL,
    emotional_intensity REAL NOT NULL,
    recall_strength REAL NOT NULL,
    confidence REAL NOT NULL,
    recall_count INTEGER NOT NULL DEFAULT 0,
    source_event_ids_json TEXT NOT NULL,
    created_at_turn INTEGER NOT NULL,
    last_recalled_at_turn INTEGER,
    status TEXT NOT NULL DEFAULT 'active'
);
CREATE INDEX idx_memories_branch_owner ON memories(branch_id, owner_id, status);

CREATE TABLE memory_questions (
    question_row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    memory_id TEXT NOT NULL REFERENCES memories(memory_id) ON DELETE CASCADE,
    branch_id TEXT NOT NULL,
    owner_id TEXT NOT NULL,
    question_text TEXT NOT NULL
);

CREATE VIRTUAL TABLE memories_fts USING fts5(
    memory_id UNINDEXED,
    branch_id UNINDEXED,
    content,
    retrieval_questions_text,
    tokenize = 'unicode61 remove_diacritics 0'
);

CREATE TABLE embedding_metadata (
    config_id TEXT PRIMARY KEY,
    provider TEXT NOT NULL,               -- vd: 'local_onnx_e5_small' hoặc 'google_ai_studio'
    model_name TEXT NOT NULL,             -- vd: 'intfloat/multilingual-e5-small'
    embedding_dim INTEGER NOT NULL,       -- mặc định 384 (ONNX INT8), cấu hình động theo model
    updated_at TEXT NOT NULL
);

-- Chiều vector của memory_question_vecs khởi tạo động theo embedding_metadata.embedding_dim
-- (mặc định V0.1: float[384] cho intfloat/multilingual-e5-small ONNX INT8)
CREATE VIRTUAL TABLE memory_question_vecs USING vec0(
    question_row_id INTEGER PRIMARY KEY,
    branch_id TEXT PARTITION KEY,
    embedding float[384]
);

CREATE TABLE knowledge_records (
    knowledge_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    owner TEXT NOT NULL,
    fact TEXT NOT NULL,
    source TEXT NOT NULL,
    acquisition TEXT NOT NULL,
    confidence REAL NOT NULL,
    turn INTEGER NOT NULL
);

CREATE TABLE belief_records (
    belief_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    owner TEXT NOT NULL,
    proposition TEXT NOT NULL,
    confidence REAL NOT NULL,
    source_chain_json TEXT NOT NULL,
    supporting_evidence_json TEXT NOT NULL,
    contradicting_evidence_json TEXT NOT NULL,
    truth_status_in_world TEXT NOT NULL,
    updated_at_turn INTEGER NOT NULL
);

CREATE TABLE open_questions (
    question_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    owner TEXT NOT NULL,
    question TEXT NOT NULL,
    status TEXT NOT NULL,
    curiosity REAL NOT NULL,
    importance REAL NOT NULL,
    created_at_turn INTEGER NOT NULL,
    related_entities_json TEXT NOT NULL,
    resolution_conditions_json TEXT NOT NULL
);

-- 5. Trace & Observability + ACC Branch State (lưu riêng dữ liệu nhạy cảm, không cấp cho RAG NPC)
CREATE TABLE acc_branch_states (
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    entry_id TEXT NOT NULL,
    sticky_turns_remaining INTEGER NOT NULL DEFAULT 0,
    cooldown_turns_remaining INTEGER NOT NULL DEFAULT 0,
    activation_count INTEGER NOT NULL DEFAULT 0,
    last_activated_turn INTEGER,
    PRIMARY KEY (branch_id, entry_id)
);

CREATE TABLE trace_logs (
    trace_id TEXT PRIMARY KEY,
    branch_id TEXT NOT NULL REFERENCES branches(branch_id) ON DELETE CASCADE,
    turn_id INTEGER NOT NULL,
    stage TEXT NOT NULL,
    contains_private_data INTEGER NOT NULL DEFAULT 1,
    payload_json TEXT NOT NULL,
    latency_ms INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
```

### Cơ chế Copy-on-Fork trong SQLite Transaction (`session/` & `memory/`)
Khi thực hiện Retry hoặc Edit User Input tại lượt `t`, Engine mở một transaction duy nhất (`BEGIN IMMEDIATE ... COMMIT`):
1. Tạo bản ghi mới trong `branches` với `parent_branch_id` và `forked_from_turn_id = t`.
2. Nhân bản các bản ghi thuộc nhánh cha có hiệu lực trước mốc fork (`world_states` tại `S0`, `locations`, `location_edges`, `characters`, `relationships`, `address_rules`, `activities`, `memories`, `memory_questions`, `knowledge_records`, `belief_records`, `open_questions`, `acc_branch_states` kèm bản ghi tương ứng trong `memories_fts` và `memory_question_vecs`) sang `branch_id` mới.
3. Chuyển `is_active = 1` sang nhánh mới và `is_active = 0` cho nhánh cũ; nhờ vậy mọi truy vấn lọc `branch_id = :active_branch_id` được cô lập 100% mà không cần join đệ quy.

### Chiến lược truy vấn Hybrid RAG bảo đảm Knowledge ACL trên `sqlite-vec`
1. **Bước 1 (Relational Eligibility):** Xác định danh sách `memory_id` hợp lệ cho nhân vật $c$ tại nhánh đang hoạt động $b_{\text{active}}$ qua bảng `memories` (kiểm tra `c` thuộc `access_scope_json` hoặc `owner_id = c` và `branch_id = b_active`, `status != 'archived'`).
2. **Bước 2 (Bounded Retrieval):**
   - Với **FTS5**: lọc trực tiếp `WHERE branch_id = :b AND memory_id IN (...)`.
   - Với **`sqlite-vec`**: dùng phân vùng `branch_id = :b` kết hợp ràng buộc `question_row_id IN (SELECT question_row_id FROM memory_questions WHERE branch_id = :b AND memory_id IN (...))` (hoặc truy vấn K mở rộng theo partition nhánh rồi **loại bỏ ngay** mọi `memory_id` không nằm trong tập `M_eligible` trước khi tính RRF).
3. **Bước 3 (RRF Fusion + Decay Weighting):** Trộn thứ hạng lexical & semantic của riêng tập `M_eligible`, nhân hệ số `recall_strength` trước khi trả về `Context Builder`.
4. **Cô lập Tầng Tri thức Level 7 (`knowledge/` vs `memories/` vs `tests/`):** Chỉ mục tri thức diễn giải toàn cục (`08-LEVEL7-COGNITIVE-KNOWLEDGE.md §12–13`) tách biệt khỏi ký ức cá nhân và `trace_logs` chứa dữ liệu riêng tư; tập kiểm thử giữ lại `tests/cognitive_knowledge/` **tuyệt đối không** được đưa vào chỉ mục retrieval.

---

## 4. FastAPI REST & Safe SSE API Contracts

> **Quy tắc mạng & bảo mật V1 (`ADR-009`):** Backend mặc định chỉ bind `127.0.0.1` (truy cập qua localhost / SSH tunnel / Tailscale), không có hệ thống đăng nhập nhiều user và **tuyệt đối không lộ** `OPENROUTER_API_KEY` hay `GOOGLE_AI_STUDIO_API_KEY` qua bất kỳ endpoint nào.

### 4.1. Bảng Endpoints chuẩn V1

| Nhóm | Method & Path | Mô tả chức năng |
|---|---|---|
| **Worlds (Native)** | `POST /api/v1/worlds/compile` | Biên dịch `{"payload": {...}}` hoặc `{"format": "yaml", "document": "..."}`. Hỗ trợ `format: "json"` cho tài liệu dạng chuỗi. World đã lưu dùng được khi tạo session. |
| **Sessions & Turns** | `POST /api/v1/sessions` | Tạo phiên chơi mới từ world đã biên dịch, khởi tạo nhánh gốc `main` và `S0` |
| | `POST /api/v1/sessions/{id}/turns` | Thực thi lượt mới (trả về `TurnRecord` đã qua Validation hoặc lỗi `Strict Abort`) |
| | `GET /api/v1/sessions/{id}/turns/{turn_id}/stream` | **Safe SSE** stream tiến trình từng lifecycle stage (`TURN_START` → `VALIDATION`); chỉ phát text sau khi `Validation Engine` đạt |
| **Retry & Branching** | `POST /api/v1/sessions/{id}/turns/{turn_id}/retry` | Chạy `full`, `decision`, hoặc `expression` (kèm 1-click từ `S2`) via Copy-on-Fork sang nhánh mới |
| | `POST /api/v1/sessions/{id}/turns/{turn_id}/edit` | Chỉnh sửa User Input tại `turn_id` (`S0`), Copy-on-Fork sang nhánh mới |
| | `POST /api/v1/sessions/{id}/branches/switch` | Chuyển `active_branch_id` (`0` LLM API call) và đồng bộ toàn bộ state |
| | `GET /api/v1/sessions/{id}/branches` | Lấy cây phân nhánh (`Branch Tree`) |
| **Inspectors** | `GET /api/v1/sessions/{id}/state` | Lấy `WorldState`, `Relationships`, `AddressMatrix`, `Beliefs`, `OpenQuestions` hiện hành |
| | `GET /api/v1/sessions/{id}/turns/{turn_id}/trace` | Lấy `Trace Recorder` đầy đủ (Input segments, ACL, Cognition/Expression context, Utility AI, Firewall, Validation details) |
| **ACC (Level 8 opt-in)** | `GET /api/v1/sessions/{id}/acc` | Đọc cấu hình ACC (`Automatic / Advanced / Expert`), entries & version hiện hành |
| | `PUT /api/v1/sessions/{id}/acc` | Cập nhật profile/entries ACC (mặc định áp dụng cho lượt kế tiếp; ghi nhận `profile_version`) |
| | `POST /api/v1/sessions/{id}/acc/preview` | Preview local danh sách entry kích hoạt & phân bổ token theo state/checkpoint hiện tại (`0` LLM call, tự redact dữ liệu mật) |

### 4.2. Mẫu Payload chính

**1. Gửi lượt mới (`POST /api/v1/sessions/{id}/turns`):**
```json
{
  "input_mode": "structured",
  "authority_mode": "strict_simulation",
  "raw_text": "*Tôi nhìn Bella.* (Mình vẫn còn lo cô ấy giận.) \"Cậu đang nấu gì vậy?\"",
  "segments": [
    { "type": "action", "content": "Nhìn Bella", "target_ids": ["bella"], "modality": "performed" },
    { "type": "thought", "content": "Mình vẫn còn lo cô ấy giận.", "modality": "performed" },
    { "type": "speech", "content": "Cậu đang nấu gì vậy?", "target_ids": ["bella"], "modality": "performed" }
  ],
  "render_mode": "classic_rp"
}
```

**2. Safe SSE Stream Events (`GET .../stream` — không stream token thô chưa qua Validation):**
```text
event: lifecycle_stage
data: {"turn_id": 106, "stage": "SIMULATION", "api_calls_used": 1, "elapsed_ms": 420}

event: turn_completed
data: {"branch_id": "b_106_a", "state_version": 107, "api_calls": 2, "messages": [...]}

# Hoặc khi bị Strict Abort tại Validation Engine:
event: validation_failed
data: {"branch_id": "b_106_a", "checkpoint_s2_ready": true, "retry_from": "S2", "violations": [{"code": "INTENT_REVERSAL", "detail": "Contract yêu cầu refuse nhưng thoại lại accept"}]}
```

**3. Yêu cầu Retry (`POST /api/v1/sessions/{id}/turns/{turn_id}/retry`):**
```json
{
  "retry_type": "decision",
  "source_branch_id": "b_106_a",
  "exclude_action_ids": ["a_refuse"]
}
```
Response trả về `branch_id` mới (`b_106_b`), `state_version`, `api_calls` (`1` cho `decision` hoặc `expression`, `2` cho `full`), và danh sách `messages` mới mà không làm biến đổi nhánh `b_106_a`.

### 4.3. Presentation Service, Visibility Scopes & 14 Client Read Models (Level 9)

Để phục vụ hai giao diện **Adventure Mode** và **Story Mode** ([10-LEVEL9-UX-UI-PRESENTATION.md](10-LEVEL9-UX-UI-PRESENTATION.md)) mà không làm lộ dữ liệu mật xuống trình duyệt:
1. **Server-Side ACL theo 3 Scope độc lập (`Visibility Resolver`):** Mọi response từ `Presentation Service` đều được lọc tại backend theo scope **`Player`** (mặc định, tuyệt đối không trả vị trí NPC bí mật, raw emotion/trust, bí mật chưa khám phá, plot chưa kích hoạt, `candidate_actions`, utility scores hay trace nội bộ), **`Author`** (theo quyền chủ sở hữu session và policy), hoặc **`Debug`** (phục vụ Inspector / V0.1 Workbench). Client không bao giờ chỉ ẩn bằng CSS.
2. **Idempotent Intent Contract (`§5` & `§13.2` Level 9):** Client chỉ gửi ý định (`session_id`, `branch_id`, `expected_state_version`, `client_request_id`, `segments[]`); Server tự xác định `actor`, quyền hạn, `modality` và `visibility` cuối cùng. Không dùng text stream chưa xác thực để cập nhật inventory, vị trí, quan hệ hay timeline.
3. **14 Client Read Models chuẩn hóa:** `SessionView`, `SceneView`, `CharacterView`, `MessageView`, `PlayerView`, `ActionView`, `WorldMapView`, `InventoryView`, `RelationshipView`, `QuestView`, `MemoryView`, `TimelineView`, `AssetView`, `GenerationView` (chi tiết từng View Model tại [10-LEVEL9-UX-UI-PRESENTATION.md](10-LEVEL9-UX-UI-PRESENTATION.md#131-client-read-models)).
