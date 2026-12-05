export type Scenario = "golden" | "locked";
export type Mode = "mock" | "live";
export type Intent = "open" | "close" | "move" | "say" | "emote" | "thought" | "wait" | "invite" | "look";
export type Segment = { kind: Intent; target?: string; text?: string; topic?: string };
export type DoorExit = { id: string; label: string; door_id: string | null; door_state: string | null };
export type Actor = { id: string; name: string };
export type Scene = { location: string; clock: string; exits: DoorExit[]; nearby: Actor[] };
export type Message = { speaker_id: string; speaker: string; text: string; kind: string };
export type Branch = { id: string; label: string; version: number };
export type TurnHistoryItem = { id: string; version: number; api_calls: number; can_retry: boolean; retry_of: string | null };
export type Generation = {
  id: string;
  status: "running" | "committed" | "failed";
  stage: string;
  api_calls: number;
  can_retry: boolean;
  elapsed_ms?: number;
  errorCode?: string;
};
export type Session = {
  id: string;
  scenario: Scenario;
  branch_id: string;
  version: number;
  scene: Scene;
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
  relationships: Record<string, number>;
  knowledge: { id: string; text: string; truth_status: string; acquisition: string }[];
  beliefs: { id: string; proposition: string; confidence: number; truth_status: string; source?: string }[];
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
  applied_emotion_deltas: Record<string, number>;
};
export type InspectorData = {
  branch_id: string;
  version: number;
  clock: string;
  characters: InspectorCharacter[];
  last_decision: InspectorDecision[];
  last_metrics: {
    elapsed_ms?: number;
    cognition?: Record<string, unknown>;
    expression?: Record<string, unknown>;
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
  backend_unavailable: "Không kết nối được với RP Engine. Kiểm tra backend rồi thử lại.",
};

export class ApiError extends Error {
  constructor(public status: number, public code = "") { super("Yêu cầu RP Engine không thành công"); }
}

export function errorCopy(error: unknown) {
  if (error instanceof ApiError) {
    if (Object.hasOwn(safeErrors, error.code)) return safeErrors[error.code];
    if (error.status === 409) return safeErrors.stale_version;
    if (error.status === 400 || error.status === 422) return "Yêu cầu chưa hợp lệ. Kiểm tra hành động, đối tượng và nội dung rồi thử lại.";
    if (error.status === 404) return "Không tìm thấy dữ liệu yêu cầu. Hãy tải lại phiên.";
    if (error.status >= 500) return safeErrors.backend_unavailable;
  }
  return "Không thể hoàn tất yêu cầu. Kiểm tra kết nối rồi thử lại.";
}

async function json<T>(path: string, body?: object, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`/api/v1/${path}`, {
      cache: "no-store",
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(20_000)]) : AbortSignal.timeout(20_000),
      ...(body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {}),
    });
  } catch {
    throw new ApiError(503, "backend_unavailable");
  }
  if (!response.ok) {
    const result = await response.json().catch(() => null);
    throw new ApiError(response.status, typeof result?.detail?.code === "string" ? result.detail.code : "");
  }
  try { return await response.json() as T; }
  catch { throw new ApiError(502, "invalid_response"); }
}

const generationErrors = new Set([
  "timeout", "interrupted", "invalid_intent", "invalid_expression", "writer_plan_mismatch",
  "invalid_cognition", "intent_reversal", "retry_unavailable", "internal_error",
  "invalid_proposal", "unknown_speaker", "duplicate_speaker", "invalid_evidence",
  "invalid_fact", "missing_prerequisite", "cyclic_prerequisite",
  "provider_timeout", "provider_auth", "provider_rate_limited", "provider_unavailable",
  "provider_invalid_output", "provider_invalid_input", "provider_dependency_missing",
  "provider_config", "provider_missing_credentials",
]);

export function parseGeneration(value: unknown): Generation {
  if (typeof value !== "object" || !value) throw new ApiError(502, "invalid_response");
  const { id, status, stage, api_calls, can_retry, elapsed_ms, error } = value as Partial<Generation> & { error?: unknown };
  if (typeof id !== "string" || !/^[\w-]{1,128}$/.test(id) ||
      (status !== "running" && status !== "committed" && status !== "failed") || typeof stage !== "string" ||
      typeof api_calls !== "number" || !Number.isFinite(api_calls) || api_calls < 0 || typeof can_retry !== "boolean") {
    throw new ApiError(502, "invalid_response");
  }
  return { id, status, stage, api_calls, can_retry,
    ...(typeof error === "string" && generationErrors.has(error) ? { errorCode: error } : {}),
    ...(typeof elapsed_ms === "number" && Number.isFinite(elapsed_ms) && elapsed_ms >= 0 ? { elapsed_ms } : {}) };
}

function parseSession(data: Session): Session {
  if (!data || typeof data.id !== "string" || !/^[\w-]{1,128}$/.test(data.id) ||
      typeof data.branch_id !== "string" || typeof data.version !== "number" ||
      (data.scenario !== "golden" && data.scenario !== "locked") ||
      !data.scene || !Array.isArray(data.scene.exits) || !Array.isArray(data.scene.nearby) ||
      !Array.isArray(data.messages) || !Array.isArray(data.branches)) throw new ApiError(502, "invalid_response");
  return { ...data, active_generation: data.active_generation ? parseGeneration(data.active_generation) : null,
    last_generation: data.last_generation ? parseGeneration(data.last_generation) : null,
    turn_history: Array.isArray(data.turn_history) ? data.turn_history : [] };
}

export type TurnRequest = { client_request_id: string; expected_state_version: number; branch_id: string } & (
  | { segments: Segment[] }
  | { raw_text: string; default_target?: string }
);
export type RetryRequest = { client_request_id: string; expected_state_version: number; branch_id: string };
export type SwitchRequest = { branch_id: string; expected_branch_id: string; expected_state_version: number };
const sessionPath = (sid: string) => `sessions/${encodeURIComponent(sid)}`;
const generationPath = (sid: string, gid: string) => `${sessionPath(sid)}/generations/${encodeURIComponent(gid)}`;

export const api = {
  health: (signal?: AbortSignal) => json<{ status: "ok"; mode: Mode }>("health", undefined, signal),
  create: (scenario: Scenario) => json<Session>("sessions", { scenario }).then(parseSession),
  session: (id: string, signal?: AbortSignal) => json<Session>(sessionPath(id), undefined, signal).then(parseSession),
  inspector: (id: string, signal?: AbortSignal) => json<InspectorData>(`${sessionPath(id)}/inspector`, undefined, signal),
  turn: (id: string, body: TurnRequest) => json(`${sessionPath(id)}/turns`, body).then(parseGeneration),
  retry: (id: string, gen: string, body: RetryRequest) => json(`${generationPath(id, gen)}/retry`, body).then(parseGeneration),
  switch: (id: string, body: SwitchRequest) => json<Session>(`${sessionPath(id)}/branches/switch`, body).then(parseSession),
  generation: (id: string, gen: string, signal?: AbortSignal) => json(generationPath(id, gen), undefined, signal).then(parseGeneration),
  stream: (id: string, gen: string) => `/api/v1/${generationPath(id, gen)}/stream`,
};
