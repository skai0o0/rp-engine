export type Scenario = string;
export type Mode = "mock" | "live";
export type Volume = "whisper" | "normal" | "shout";
export type RetryMode = "expression" | "decision" | "full";
export type Intent =
  | "open"
  | "close"
  | "move"
  | "say"
  | "emote"
  | "take"
  | "drop"
  | "use"
  | "interact"
  | "thought"
  | "wait"
  | "invite"
  | "look";
export type Segment = {
  kind: Intent;
  target?: string;
  text?: string;
  topic?: string;
  volume?: Volume;
};
export type DoorExit = {
  id: string;
  label: string;
  door_id: string | null;
  door_state: string | null;
};
export type Actor = { id: string; name: string };
export type Scene = { location: string; clock: string; exits: DoorExit[]; nearby: Actor[] };
export type Message = { speaker_id: string; speaker: string; text: string; kind: string };
export type Branch = {
  id: string;
  label: string;
  version: number;
  parent_branch_id?: string | null;
  parent_version?: number | null;
};
export type TurnHistoryItem = {
  id: string;
  version: number;
  api_calls: number;
  can_retry: boolean;
  can_full_retry?: boolean;
  retry_of: string | null;
};
export type WorldInfo = {
  id: string;
  name: string;
  builtin?: boolean;
  default_genre?: string;
  scenarios: { id: string; label: string }[];
};
export type PresentationMode = "adventure" | "story";
export type VisibilityScope = "player" | "author" | "debug";
export type WorldMapNode = {
  id: string;
  name: string;
  current: boolean;
  discovered: boolean;
  occupants: { id: string; name: string }[];
};
export type WorldMapEdge = {
  from: string;
  to: string;
  door_id: string | null;
  door_name: string | null;
  door_state: string;
};
export type PresentationCharacter = {
  id: string;
  name: string;
  presence: "in_scene" | "away";
  location: string | null;
  location_id: string | null;
  status: string;
  activity: string | null;
  relationship_label: string;
  relationship_mood?: string;
  relationships?: Record<string, number>;
  avatar: { url: string | null; fallback: string; initial: string };
};
export type SuggestedAction = {
  id: string;
  label: string;
  segment: Segment;
};
export type AssetType =
  | "world_cover"
  | "character_portrait"
  | "location_background"
  | "item_icon"
  | "achievement_icon"
  | "chapter_cover"
  | "memory_cg";
export type AssetRecord = {
  id: string;
  type: AssetType;
  world_id: string | null;
  entity_id: string;
  expression: string;
  outfit: string;
  time_of_day: string | null;
  visibility_policy: string;
  version: number;
  source: string;
  mime_type: string | null;
  ext: string | null;
  uri: string;
  fallback: string;
};
export type AssetCreatePayload = {
  id: string;
  type: AssetType;
  world_id?: string | null;
  entity_id: string;
  expression?: string;
  outfit?: string;
  time_of_day?: string | null;
  visibility_policy?: string;
  url?: string | null;
  data_base64?: string | null;
  mime_type?: string | null;
  fallback?: string | null;
};
export type CinematicVoiceProfile = {
  actor_id: string;
  lang: string;
  pitch: number;
  rate: number;
  tone: string;
};
export type CinematicStageCast = {
  id: string;
  name: string;
  expression: string;
  outfit: string;
  portrait_url: string | null;
  focus: boolean;
  voice_profile: CinematicVoiceProfile;
};
export type MemoryCgItem = {
  id: string;
  title: string;
  turn: number;
  cg_url: string | null;
  location: string;
};
export type CinematicStageView = {
  location_id: string;
  location_name: string;
  time_of_day: string;
  lighting: string;
  background_url: string | null;
  world_cover_url: string | null;
  active_speaker_id: string | null;
  stage_cast: CinematicStageCast[];
  memory_cgs: MemoryCgItem[];
};
export type PluginModuleId =
  | "progression"
  | "skills"
  | "quests"
  | "achievements"
  | "economy"
  | "crafting"
  | "factions";
export type SkillDefinition = {
  id: string;
  name: string;
  description: string;
  cost: number;
  requires: string[];
  bonus: string;
};
export type CraftingRecipe = {
  id: string;
  name: string;
  description: string;
  cost_currency: number;
  required_items: string[];
  slot: string;
  effect: string;
};
export type AchievementDef = {
  id: string;
  name: string;
  description: string;
};
export type GameplayQuest = {
  id: string;
  title: string;
  kind: string;
  target: string;
  status: string;
  reward_xp: number;
  reward_currency: number;
};
export type GameplayState = {
  level: number;
  xp: number;
  next_level_xp: number;
  skill_points: number;
  unlocked_skills: string[];
  currency: number;
  currency_name: string;
  equipment: Record<string, string | null>;
  crafted_items: string[];
  achievements: AchievementDef[];
  quests: GameplayQuest[];
  factions: Record<string, { name: string; reputation: number }>;
};
export type GameplayPluginsView = {
  enabled: boolean;
  modules: Record<PluginModuleId, boolean>;
  exploration: { discovered: number; total: number; percent: number };
  state: GameplayState;
  catalogs: {
    skills: SkillDefinition[];
    recipes: CraftingRecipe[];
    achievements: AchievementDef[];
  };
};
export type ReplayFrame = {
  frame: number;
  speaker_id: string;
  speaker: string;
  kind: string;
  text: string;
  location: string;
  time_of_day: string;
  lighting: string;
};
export type ReplayResponse = {
  session_title: string;
  scope: VisibilityScope;
  frames: ReplayFrame[];
  readonly: boolean;
};
export type CommunityWorldPackage = {
  package_id: string;
  title: string;
  author: string;
  description: string;
  tags: string[];
  plugins_recommended: string[];
  published: boolean;
  version?: string;
  actor_count: number;
  location_count: number;
};
export type WorldPackage = Record<string, unknown> & {
  package_manifest: { id: string; version: string; content_hash: string };
};
export type WorldPackagePublish = {
  author: string; description: string; tags: string[]; version: string; reviewed_hash: string;
};
export type PresentationView = {
  session_id: string;
  title: string;
  scope: VisibilityScope;
  world_id: string;
  world_name: string;
  scenario: string;
  genre: string;
  branch_id: string;
  version: number;
  chapter: { number: number; title: string; location: string; clock: string };
  scene: Scene;
  world_map: { current_location_id: string; nodes: WorldMapNode[]; edges: WorldMapEdge[] };
  characters: PresentationCharacter[];
  relationships_graph: {
    nodes: { id: string; name: string }[];
    edges: {
      source: string;
      target: string;
      target_name: string;
      label: string;
      metrics?: Record<string, number>;
    }[];
  };
  quests: { id: string; owner_id: string; owner_name: string; text: string; status: string; priority?: number }[];
  memories: { id: string; turn: number; content: string; recall_strength: number }[];
  inventory: Actor[];
  room_items: Actor[];
  suggested_actions: SuggestedAction[];
  cinematic?: CinematicStageView;
  plugins?: GameplayPluginsView;
  debug: Record<string, unknown> | null;
};
export type ModelProfiles = {
  mode: Mode;
  cognition: {
    active_model: string;
    reasoning: string;
    output_mode: string;
    models: string[];
    reasoning_support: Record<string, string[]>;
    api_key_configured: boolean;
  };
  expression: {
    active_model: string;
    output_mode: string;
    models: string[];
    api_key_configured: boolean;
  };
  decision: {
    active_model: string;
    models: string[];
    provider: string;
    api_key_configured: boolean;
  };
};
export type ModelSelection = {
  cognition_model: string;
  expression_model: string;
  decision_model: string;
};
export type WorldCreatePayload = {
  id: string;
  name: string;
  default_genre: string;
  scenario_id: string;
  scenario_label: string;
  locations: Record<string, { name: string }>;
  edges: { ends: [string, string]; door_id?: string }[];
  doors: Record<string, { name: string }>;
  items: Record<string, { name: string; location: string; unlocks?: string }>;
  positions: Record<string, string>;
  actors: Record<
    string,
    {
      name: string;
      voice: string;
      accepts_invites: boolean;
      pronouns: Record<string, [string, string]>;
      personality: Record<string, number>;
      boundaries: string[];
      initial_goals?: { id: string; text: string; status: string }[];
    }
  >;
  assets?: { portraits?: Record<string, string> };
};
export type GenreInfo = {
  id: string;
  name_vi: string;
  description_vi: string;
};
export type KnowledgeStatus = {
  knowledge_version: string;
  policy_version: string;
  schema_version: number;
  language: string;
  approved_count: number;
  genres: GenreInfo[];
};
export type LastKnowledge = {
  knowledge_version?: string;
  policy_version?: string;
  genre?: string;
  retrieved_reference_ids?: string[];
  per_actor_reference_ids?: Record<string, string[]>;
  reference_tokens_est?: number;
  appraisals?: Record<
    string,
    { status?: string; winner?: string | null; score?: number; scores?: Record<string, number> }
  >;
};
export type AccMode = "automatic" | "advanced" | "expert";
export type AccEntry = {
  id: string;
  version?: number;
  enabled: boolean;
  kind: "instruction" | "knowledge" | "example" | "style" | "scene_context" | "character_context";
  language?: string;
  content: string;
  target_models: ("cognition" | "expression")[];
  scope?: { world_ids?: string[]; branch_ids?: string[]; character_ids?: string[] };
  access_policy?: "public" | "perception_or_known" | "narrator_only";
  activation?: Record<string, unknown>;
  placement?: { section: string; priority: number };
  lifetime?: { sticky_turns?: number; cooldown_turns?: number; activation_delay?: number };
  budget?: { max_tokens?: number };
  conflict?: { group?: string | null; strategy?: string };
  source?: string;
};
export type AccConfig = {
  enabled: boolean;
  mode: AccMode;
  profile_version: number;
  entries: AccEntry[];
  limits?: Record<string, number>;
};
export type AccPreset = {
  id: string;
  name: string;
  description: string;
  enabled: boolean;
  mode: AccMode;
  entries: AccEntry[];
};
export type AccPreview = {
  enabled: boolean;
  mode: string;
  profile_version: number;
  view_scope: VisibilityScope;
  cognition: {
    tokens_est: number;
    active_entry_ids: string[];
    context_hash: string;
    trace: {
      activated: {
        id: string;
        actor_id: string;
        kind?: string;
        section?: string;
        priority?: number;
        source?: string;
        reason: string;
        tokens_est?: number;
      }[];
      rejected: { id: string; actor_id: string; reason: string }[];
    };
  };
  expression: {
    tokens_est: number;
    active_entry_ids: string[];
    context_hash: string;
    trace: {
      activated: {
        id: string;
        actor_id: string;
        kind?: string;
        section?: string;
        priority?: number;
        source?: string;
        reason: string;
        tokens_est?: number;
      }[];
      rejected: { id: string; actor_id: string; reason: string }[];
    };
  };
};
export type SessionSummary = {
  id: string;
  scenario: string;
  title?: string;
  world_id: string;
  branch_id: string;
  version: number;
  branch_count: number;
  clock: string;
};
export type Generation = {
  id: string;
  status: "running" | "committed" | "failed";
  stage: string;
  api_calls: number;
  can_retry: boolean;
  can_full_retry: boolean;
  elapsed_ms?: number;
  errorCode?: string;
};
export type Session = {
  id: string;
  scenario: Scenario;
  title?: string;
  world_id?: string;
  genre?: string;
  acc?: { enabled: boolean; mode: AccMode; profile_version: number; entry_count: number };
  branch_id: string;
  version: number;
  scene: Scene;
  inventory?: Actor[];
  room_items?: Actor[];
  messages: Message[];
  branches: Branch[];
  active_generation: Generation | null;
  last_generation?: Generation | null;
  turn_history?: TurnHistoryItem[];
};
export type InspectorCharacter = {
  id: string;
  name: string;
  location: string;
  location_id: string;
  status?: string;
  activity?: string;
  goals?: { id: string; text: string; priority?: number; status: string }[];
  relationships: Record<string, number>;
  knowledge: { id: string; text: string; truth_status: string; acquisition: string }[];
  beliefs: {
    id: string;
    proposition: string;
    confidence: number;
    truth_status: string;
    source?: string;
    source_chain?: string[];
    contradicts_world_truth?: string;
  }[];
  open_questions: { id: string; text: string; status: string }[];
  memory_count: number;
  recent_memories: { id: string; turn: number; content: string; recall_strength: number }[];
};
export type InspectorDecision = {
  npc_id: string;
  intent: string;
  target_id: string;
  selected: boolean;
  is_preset: boolean;
  directly_addressed: boolean;
  utility_score: number;
  speaker_score: number;
  memory_ids: string[];
  evidence_ids?: string[];
  reference_ids?: string[];
  applied_emotion_deltas: Record<string, number>;
};
export type InspectorStageMetrics = {
  model?: string | null;
  model_id?: string | null;
  resolved_model?: string | null;
  provider?: string | null;
  latency_ms?: number | null;
  elapsed_ms?: number | null;
  input_tokens?: number;
  output_tokens?: number;
  cached_input_tokens?: number;
  usage?: Record<string, number>;
  cost?: number | null;
  cost_usd?: number | null;
};
type InspectorDecisionQuestion = {
  question_id: string;
  kind: "noul" | "choice" | "score";
  prompt?: string;
  options?: { id: string; label: string }[];
  levels?: { id: string; label: string }[];
};
type InspectorDecisionAnswer = {
  probability_yes?: number;
  probabilities?: Record<string, number> | null;
  selected_id?: string | null;
  value?: number | null;
  confidence?: number | null;
};
export type InspectorDecisionBatch = {
  actor_id: string;
  revision: number;
  source_id: string;
  dependency_depth?: number;
  elapsed_ms?: number;
  status: "ok" | "failed";
  candidate_sources?: Record<string, string>;
  questions: InspectorDecisionQuestion[];
  response?: InspectorStageMetrics & { answers: Record<string, InspectorDecisionAnswer> };
  error?: { code: string; metrics?: InspectorStageMetrics };
};
export type InspectorDecisionMetrics = {
  requests: number;
  elapsed_ms?: number;
  policy?: string;
  reused_plan?: boolean;
  batches?: InspectorDecisionBatch[];
};
export type InspectorQueue = {
  stop_reason?: string;
  expansions?: number;
  pending?: number;
  micro_turns: {
    id: string;
    actor_id: string;
    kind: string;
    target_id?: string;
    location: string;
    world_clock: number;
    witnesses?: string[];
    payload: { caused_by?: string; outcome?: string };
  }[];
  skipped?: { actor_id: string; goal_id: string; source_id: string; reason: string }[];
};
export type InspectorAttempt = {
  id: string;
  status: "committed" | "failed";
  stage: string;
  api_calls: number;
  retry_of?: string | null;
  retry_mode?: RetryMode;
  error?: string | null;
};
export type InspectorData = {
  scope: VisibilityScope;
  world_id?: string;
  genre?: string;
  acc?: AccConfig;
  acc_runtime?: { counters?: Record<string, Record<string, number>> };
  last_acc?: {
    enabled?: boolean;
    mode?: string;
    profile_version?: number;
    cognition_tokens_est?: number;
    expression_tokens_est?: number;
    active_entry_ids?: string[];
    context_hash?: string;
  };
  knowledge_status?: KnowledgeStatus;
  last_knowledge?: LastKnowledge;
  branch_id: string;
  version: number;
  clock: string;
  inventory?: Actor[];
  room_items?: Actor[];
  memory_summaries?: number;
  characters: InspectorCharacter[];
  last_decision: InspectorDecision[];
  last_queue?: InspectorQueue;
  last_attempt?: InspectorAttempt;
  last_metrics: {
    elapsed_ms?: number;
    lifecycle?: {
      stages: string[];
      hooks: { name: string; stage: string; action_id?: string; kind?: string; outcome?: string }[];
    };
    cognition?: InspectorStageMetrics;
    expression?: InspectorStageMetrics;
    decision_provider?: InspectorDecisionMetrics;
    knowledge?: LastKnowledge;
    budget?: {
      cognition_tokens_est?: number;
      reference_tokens_est?: number;
      expression_tokens_est?: number;
      trimmed_layers?: number;
    };
  };
};

const safeErrors: Record<string, string> = {
  stale_version: "Phiên đã thay đổi. Hãy xem lại cảnh và hàng đợi trước khi gửi lại.",
  stale_branch: "Nhánh đang mở đã thay đổi. Hãy xem lại nhánh trước khi gửi lại.",
  branch_mismatch: "Nhánh đang mở đã thay đổi. Hãy xem lại nhánh trước khi gửi lại.",
  generation_in_progress: "Đã có một lượt đang xử lý. Hãy chờ lượt đó hoàn tất.",
  retry_unavailable: "Không thể thử lại lượt này từ trạng thái hiện tại.",
  session_not_found: "Không tìm thấy phiên đã lưu. Bạn có thể mở phiên mới.",
  generation_not_found: "Không tìm thấy lượt xử lý. Hãy tải lại trạng thái phiên.",
  branch_not_found: "Nhánh này không còn khả dụng. Hãy chọn lại nhánh.",
  idempotency_conflict: "Mã yêu cầu đã được dùng cho một thay đổi khác. Hãy tải lại phiên.",
  request_id_conflict: "Mã yêu cầu đã được dùng cho một thay đổi khác. Hãy tải lại phiên.",
  no_public_intent: "Thêm ít nhất một hành động ngoài suy nghĩ riêng để gửi lượt.",
  payload_too_large: "Lượt vượt quá kích thước cho phép. Hãy rút ngắn nội dung rồi gửi lại.",
  missing_item: "Bạn chưa có vật phẩm yêu cầu trong túi đồ.",
  unknown_world: "Không tìm thấy thế giới hoặc kịch bản đã chọn.",
  unknown_scenario: "Kịch bản không khớp với thế giới đã chọn.",
  unknown_genre: "Thể loại đã chọn không hợp lệ.",
  invalid_acc_entry: "Cấu hình ACC / Lorebook không hợp lệ hoặc chứa cú pháp không an toàn.",
  acc_cognition_invalidated: "Cấu hình Cognition ACC đã thay đổi; cần dùng chế độ Toàn lượt (S0) để thử lại.",
  builtin_world_protected: "Không thể chỉnh sửa hoặc xóa thế giới tích hợp sẵn.",
  invalid_world_pack: "Dữ liệu thế giới hoặc thẻ nhân vật chưa hợp lệ.",
  package_review_stale: "Nội dung thế giới đã thay đổi. Xem lại gói trước khi lưu.",
  package_version_exists: "Phiên bản này đã được lưu. Hãy chọn số phiên bản mới.",
  invalid_model_profile: "Model đã chọn không có trong danh sách của máy chủ.",
  scope_forbidden: "Quyền hiển thị yêu cầu vượt quá giới hạn máy chủ đang cấu hình.",
  unsafe_asset: "Tệp hình ảnh không hợp lệ, vượt quá 350 KB hoặc chứa mã nguy hiểm.",
  invalid_asset_id: "Mã tài nguyên phải dài 2–64 ký tự (chữ, số, _, ., -).",
  invalid_asset_type: "Loại tài nguyên hình ảnh không hợp lệ.",
  invalid_entity_id: "Mã đối tượng (entity ID) không hợp lệ.",
  invalid_asset_source: "Cần cung cấp tệp hình ảnh hợp lệ hoặc URL HTTPS an toàn.",
  asset_not_found: "Không tìm thấy tài nguyên được yêu cầu.",
  plugin_disabled: "Plugin phiêu lưu chưa được bật cho phiên hoặc mô-đun này.",
  insufficient_points: "Chưa đủ điểm kỹ năng để mở khóa kỹ năng này.",
  prerequisite_missing: "Cần mở khóa kỹ năng điều kiện tiên quyết trước.",
  insufficient_currency: "Chưa đủ Xu bạc để thực hiện chế tác.",
  unknown_recipe: "Công thức chế tác không tồn tại.",
  unknown_skill: "Kỹ năng không tồn tại.",
  already_unlocked: "Kỹ năng này đã được mở khóa trước đó.",
  invalid_plugin_action: "Thao tác plugin phiêu lưu không hợp lệ.",
  backend_unavailable: "Không kết nối được với RP Engine. Kiểm tra backend rồi thử lại.",
};

export class ApiError extends Error {
  constructor(
    public status: number,
    public code = ""
  ) {
    super("Yêu cầu RP Engine không thành công");
  }
}

export function errorCopy(error: unknown) {
  if (error instanceof ApiError) {
    if (Object.hasOwn(safeErrors, error.code)) return safeErrors[error.code];
    if (error.status === 409) return safeErrors.stale_version;
    if (error.status === 400 || error.status === 422)
      return "Yêu cầu chưa hợp lệ. Kiểm tra hành động, đối tượng và nội dung rồi thử lại.";
    if (error.status === 404) return "Không tìm thấy dữ liệu yêu cầu. Hãy tải lại phiên.";
    if (error.status >= 500) return safeErrors.backend_unavailable;
  }
  return "Không thể hoàn tất yêu cầu. Kiểm tra kết nối rồi thử lại.";
}

async function requestJson<T>(
  path: string,
  options: { method?: "GET" | "POST" | "DELETE"; body?: object; signal?: AbortSignal } = {}
): Promise<T> {
  const { method = options.body ? "POST" : "GET", body, signal } = options;
  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      method,
      cache: "no-store",
      signal: signal
        ? AbortSignal.any([signal, AbortSignal.timeout(20_000)])
        : AbortSignal.timeout(20_000),
      ...(body
        ? { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }
        : {}),
    });
  } catch {
    throw new ApiError(503, "backend_unavailable");
  }
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new ApiError(
      response.status,
      typeof result?.detail?.code === "string" ? result.detail.code : ""
    );
  }
  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError(502, "invalid_response");
  }
}

const generationErrors = new Set([
  "timeout",
  "cancelled",
  "interrupted",
  "invalid_intent",
  "invalid_expression",
  "writer_plan_mismatch",
  "invalid_cognition",
  "intent_reversal",
  "unpermitted_fact_leak",
  "private_thought_leak",
  "pronoun_mismatch",
  "retry_unavailable",
  "internal_error",
  "invalid_proposal",
  "unknown_speaker",
  "duplicate_speaker",
  "invalid_evidence",
  "invalid_fact",
  "missing_prerequisite",
  "cyclic_prerequisite",
  "provider_timeout",
  "provider_auth",
  "provider_rate_limited",
  "provider_unavailable",
  "provider_invalid_output",
  "provider_invalid_input",
  "provider_dependency_missing",
  "provider_config",
  "provider_missing_credentials",
]);

export function parseGeneration(value: unknown): Generation {
  if (typeof value !== "object" || !value) throw new ApiError(502, "invalid_response");
  const { id, status, stage, api_calls, can_retry, can_full_retry, elapsed_ms, error } = value as Partial<Generation> & {
    error?: unknown;
  };
  if (
    typeof id !== "string" ||
    !/^[\w-]{1,128}$/.test(id) ||
    (status !== "running" && status !== "committed" && status !== "failed") ||
    typeof stage !== "string" ||
    typeof api_calls !== "number" ||
    !Number.isFinite(api_calls) ||
    api_calls < 0 ||
    typeof can_retry !== "boolean"
  ) {
    throw new ApiError(502, "invalid_response");
  }
  return {
    id,
    status,
    stage,
    api_calls,
    can_retry,
    can_full_retry: can_full_retry === true,
    ...(typeof error === "string" && generationErrors.has(error) ? { errorCode: error } : {}),
    ...(typeof elapsed_ms === "number" && Number.isFinite(elapsed_ms) && elapsed_ms >= 0
      ? { elapsed_ms }
      : {}),
  };
}

function parseSession(data: Session): Session {
  if (
    !data ||
    typeof data.id !== "string" ||
    !/^[\w-]{1,128}$/.test(data.id) ||
    typeof data.branch_id !== "string" ||
    typeof data.version !== "number" ||
    typeof data.scenario !== "string" ||
    !data.scenario.length ||
    !data.scene ||
    !Array.isArray(data.scene.exits) ||
    !Array.isArray(data.scene.nearby) ||
    !Array.isArray(data.messages) ||
    !Array.isArray(data.branches)
  )
    throw new ApiError(502, "invalid_response");
  return {
    ...data,
    active_generation: data.active_generation ? parseGeneration(data.active_generation) : null,
    last_generation: data.last_generation ? parseGeneration(data.last_generation) : null,
    turn_history: Array.isArray(data.turn_history) ? data.turn_history : [],
  };
}

export type TurnRequest = {
  client_request_id: string;
  expected_state_version: number;
  branch_id: string;
} & ({ segments: Segment[] } | { raw_text: string; default_target?: string });
export type RetryRequest = {
  client_request_id: string;
  expected_state_version: number;
  branch_id: string;
  mode?: RetryMode;
  recompile_acc?: boolean;
};
export type EditTurnRequest = {
  client_request_id: string;
  expected_state_version: number;
  branch_id: string;
  raw_text?: string;
  segments?: Segment[];
  default_target?: string;
  recompile_acc?: boolean;
};
export type SwitchRequest = {
  branch_id: string;
  expected_branch_id: string;
  expected_state_version: number;
};
const sessionPath = (sid: string) => `sessions/${encodeURIComponent(sid)}`;
const generationPath = (sid: string, gid: string) =>
  `${sessionPath(sid)}/generations/${encodeURIComponent(gid)}`;

export const api = {
  health: (signal?: AbortSignal) =>
    requestJson<{ status: "ok"; mode: Mode }>("health", { signal }),
  knowledgeStatus: (signal?: AbortSignal) =>
    requestJson<KnowledgeStatus>("knowledge/status", { signal }),
  accPresets: (signal?: AbortSignal) =>
    requestJson<{ presets: AccPreset[] }>("acc/presets", { signal }),
  modelProfiles: (signal?: AbortSignal) => requestJson<ModelProfiles>("models/profiles", { signal }),
  updateModelProfiles: (body: ModelSelection) => requestJson<ModelProfiles>("models/profiles", { body }),
  worlds: (signal?: AbortSignal) => requestJson<{ worlds: WorldInfo[] }>("worlds", { signal }),
  createWorld: (body: WorldCreatePayload) =>
    requestJson<{ world: Record<string, unknown> }>("worlds", { body }),
  importWorld: (payload: Record<string, unknown>) =>
    requestJson<{ world: Record<string, unknown> }>("worlds/import", { body: { payload } }),
  exportWorld: (id: string, version = "1.0.0") =>
    requestJson<WorldPackage>(`worlds/${encodeURIComponent(id)}/export?version=${encodeURIComponent(version)}`),
  deleteWorld: (id: string) =>
    requestJson<{ deleted: boolean; id: string }>(`worlds/${encodeURIComponent(id)}`, { method: "DELETE" }),
  sessions: (signal?: AbortSignal) =>
    requestJson<{ sessions: SessionSummary[] }>("sessions", { signal }),
  create: (scenario: Scenario, worldId?: string) =>
    requestJson<Session>("sessions", {
      body: worldId ? { scenario, world_id: worldId } : { scenario },
    }).then(parseSession),
  deleteSession: (id: string) =>
    requestJson<{ deleted: boolean; id: string }>(sessionPath(id), { method: "DELETE" }),
  exportSession: (id: string, scope: VisibilityScope = "author") =>
    requestJson<Record<string, unknown>>(
      `${sessionPath(id)}/export?scope=${encodeURIComponent(scope)}`
    ),
  importSession: (payload: Record<string, unknown>) =>
    requestJson<Session>("sessions/import", { body: payload }).then(parseSession),
  session: (id: string, signal?: AbortSignal) =>
    requestJson<Session>(sessionPath(id), { signal }).then(parseSession),
  renameSession: (id: string, title: string) =>
    requestJson<Session>(`${sessionPath(id)}/rename`, { body: { title } }).then(parseSession),
  inspector: (id: string, scope: VisibilityScope = "debug", signal?: AbortSignal) =>
    requestJson<InspectorData>(`${sessionPath(id)}/inspector?scope=${encodeURIComponent(scope)}`, {
      signal,
    }),
  presentation: (id: string, scope: VisibilityScope = "player", signal?: AbortSignal) =>
    requestJson<PresentationView>(
      `${sessionPath(id)}/presentation?scope=${encodeURIComponent(scope)}`,
      { signal }
    ),
  turn: (id: string, body: TurnRequest) =>
    requestJson(`${sessionPath(id)}/turns`, { body }).then(parseGeneration),
  retry: (id: string, gen: string, body: RetryRequest) =>
    requestJson(`${generationPath(id, gen)}/retry`, { body }).then(parseGeneration),
  editTurn: (id: string, gen: string, body: EditTurnRequest) =>
    requestJson(`${generationPath(id, gen)}/edit`, { body }).then(parseGeneration),
  cancelGeneration: (id: string, gen: string) =>
    requestJson(`${generationPath(id, gen)}/cancel`, { body: {} }).then(parseGeneration),
  switch: (id: string, body: SwitchRequest) =>
    requestJson<Session>(`${sessionPath(id)}/branches/switch`, { body }).then(parseSession),
  setGenre: (
    id: string,
    body: { genre: string; expected_branch_id: string; expected_state_version: number }
  ) => requestJson<Session>(`${sessionPath(id)}/genre`, { body }).then(parseSession),
  getAcc: (id: string, signal?: AbortSignal) =>
    requestJson<{ acc: AccConfig; acc_runtime: Record<string, unknown>; branch_id: string; version: number }>(
      `${sessionPath(id)}/acc`,
      { signal }
    ),
  updateAcc: (
    id: string,
    body: {
      enabled: boolean;
      mode: AccMode;
      entries: AccEntry[];
      limits?: Record<string, number>;
      expected_branch_id: string;
      expected_state_version: number;
    }
  ) => requestJson<Session>(`${sessionPath(id)}/acc`, { body }).then(parseSession),
  previewAcc: (id: string, body: { draft_text?: string; view_scope?: VisibilityScope }) =>
    requestJson<AccPreview>(`${sessionPath(id)}/acc/preview`, { body }),
  assets: (params?: { world_id?: string; entity_id?: string }, signal?: AbortSignal) => {
    const query = new URLSearchParams();
    if (params?.world_id) query.set("world_id", params.world_id);
    if (params?.entity_id) query.set("entity_id", params.entity_id);
    const qs = query.toString();
    return requestJson<{ assets: AssetRecord[] }>(`assets${qs ? `?${qs}` : ""}`, { signal });
  },
  createAsset: (body: AssetCreatePayload) =>
    requestJson<{ asset: AssetRecord }>("assets", { body }),
  deleteAsset: (assetId: string) =>
    requestJson<{ deleted: boolean; id: string }>(`assets/${encodeURIComponent(assetId)}`, {
      method: "DELETE",
    }),
  updatePlugins: (
    id: string,
    body: {
      enabled: boolean;
      modules?: Record<string, boolean>;
      expected_branch_id: string;
      expected_state_version: number;
    }
  ) => requestJson<Session>(`${sessionPath(id)}/plugins`, { body }).then(parseSession),
  pluginAction: (
    id: string,
    body: {
      action: "unlock_skill" | "craft_item" | "equip_item";
      target_id: string;
      expected_branch_id: string;
      expected_state_version: number;
    }
  ) => requestJson<Session>(`${sessionPath(id)}/plugins/action`, { body }).then(parseSession),
  replay: (id: string, scope: VisibilityScope = "player", signal?: AbortSignal) =>
    requestJson<ReplayResponse>(`${sessionPath(id)}/replay?scope=${encodeURIComponent(scope)}`, {
      signal,
    }),
  communityWorlds: (signal?: AbortSignal) =>
    requestJson<{ packages: CommunityWorldPackage[] }>("community/worlds", { signal }),
  publishWorld: (
    worldId: string,
    body: WorldPackagePublish
  ) =>
    requestJson<{ package: Record<string, unknown> }>(
      `worlds/${encodeURIComponent(worldId)}/publish`,
      { body }
    ),
  installCommunityWorld: (packageId: string, customId?: string) =>
    requestJson<{ world: Record<string, unknown> }>(
      `community/worlds/${encodeURIComponent(packageId)}/install`,
      { body: customId ? { custom_id: customId } : {} }
    ),
  generation: (id: string, gen: string, signal?: AbortSignal) =>
    requestJson(generationPath(id, gen), { signal }).then(parseGeneration),
  stream: (id: string, gen: string) => `/api/v1/${generationPath(id, gen)}/stream`,
};
