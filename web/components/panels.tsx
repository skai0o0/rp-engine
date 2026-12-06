import {
  Activity,
  ArrowRight,
  Backpack,
  BookOpen,
  Brain,
  Check,
  Clock3,
  DoorClosed,
  Download,
  Eye,
  EyeOff,
  FolderOpen,
  GitBranch,
  MapPin,
  Radio,
  ShieldCheck,
  Sparkles,
  Trash2,
  TriangleAlert,
  Upload,
  UsersRound,
  Volume2,
} from "lucide-react";
import { useEffect, useRef, useState, type UIEvent } from "react";
import type {
  AccEntry,
  AccMode,
  AccPreset,
  AccPreview,
  Branch,
  DoorExit,
  Generation,
  GenreInfo,
  InspectorData,
  PresentationMode,
  PresentationView,
  RetryMode,
  Session,
  SessionSummary,
  VisibilityScope,
} from "../lib/api";
import { scenarios, stageCopy, stageIndex, stages } from "../lib/copy";
import { GameplayPluginsPanel } from "./gameplay-panel";
import {
  CharacterPortrait,
  LocationMapPanel,
  RelationshipAndJournalPanel,
} from "./world-views";

const failureLabels: Record<string, string> = {
  timeout: "Lượt xử lý quá thời gian cho phép.",
  cancelled: "Lượt xử lý đã được hủy theo yêu cầu.",
  interrupted: "Lượt xử lý bị gián đoạn.",
  invalid_intent: "Không thể thực hiện hành động theo thứ tự đã gửi.",
  invalid_expression: "Phản hồi không qua kiểm tra.",
  writer_plan_mismatch: "Phản hồi không khớp với kế hoạch của lượt.",
  invalid_cognition: "Kết quả phân tích không qua kiểm tra.",
  intent_reversal: "Phản hồi đảo ngược ý định đã khóa trong kế hoạch.",
  unpermitted_fact_leak: "Phản hồi làm rò rỉ dữ kiện ngoài phạm vi nhân vật được biết.",
  private_thought_leak: "Phản hồi làm rò rỉ suy nghĩ riêng tư của người chơi.",
  pronoun_mismatch: "Phản hồi vi phạm quy tắc xưng hô tiếng Việt của nhân vật.",
  retry_unavailable: "Không thể thử lại lượt này vì chưa có dữ liệu lưu sẵn.",
  internal_error: "Lỗi nội bộ trong quá trình xử lý lượt.",
  invalid_proposal: "Đề xuất hành động không hợp lệ.",
  unknown_speaker: "Đề xuất chọn nhân vật không có quyền nói trong cảnh.",
  duplicate_speaker: "Đề xuất lặp nhân vật nói trong cùng một bước.",
  invalid_evidence: "Đề xuất viện dẫn bằng chứng ngoài phạm vi nhận thức.",
  invalid_fact: "Đề xuất dùng dữ kiện không khớp với lựa chọn hợp lệ.",
  missing_prerequisite: "Đề xuất thiếu bước điều kiện tiên quyết.",
  cyclic_prerequisite: "Đề xuất có phụ thuộc vòng giữa các nhân vật.",
  provider_timeout: "Nhà cung cấp mô hình phản hồi quá hạn.",
  provider_auth: "Xác thực với nhà cung cấp mô hình thất bại. Kiểm tra API key phía máy chủ.",
  provider_rate_limited: "Nhà cung cấp mô hình đang giới hạn tần suất gọi.",
  provider_unavailable: "Dịch vụ mô hình tạm thời không khả dụng.",
  provider_invalid_output: "Mô hình trả về dữ liệu không đúng định dạng yêu cầu.",
  provider_invalid_input: "Ngữ cảnh gửi tới mô hình không hợp lệ.",
  provider_dependency_missing: "Máy chủ thiếu thư viện SDK để gọi mô hình thật.",
  provider_config: "Cấu hình mô hình phía máy chủ không hợp lệ.",
  provider_missing_credentials: "Thiếu API key cho chế độ mô hình thật ở máy chủ.",
};

function speakVi(text: string) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(text);
    utter.lang = "vi-VN";
    window.speechSynthesis.speak(utter);
  } catch {
    /* Optional browser TTS fails silently when unsupported. */
  }
}

export function Timeline({
  session,
  presentationMode,
  presentation,
  ttsEnabled,
  generation,
  tracking,
  polling,
  locked,
  onRetry,
  onEditTurn,
  onCancel,
  cancelDisabled,
  onSwitchBranch,
}: {
  session: Session | null;
  presentationMode: PresentationMode;
  presentation: PresentationView | null;
  ttsEnabled: boolean;
  generation: Generation | null;
  tracking: boolean;
  polling: boolean;
  locked: boolean;
  onRetry: (genId?: string, mode?: RetryMode, recompileAcc?: boolean) => void;
  onEditTurn: (genId: string, rawText: string, recompileAcc?: boolean) => void;
  onCancel: () => void;
  cancelDisabled: boolean;
  onSwitchBranch: (branchId: string) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const messages =
    session?.messages.filter(
      ({ kind }) =>
        kind === "user" ||
        kind === "npc" ||
        kind === "system" ||
        kind === "narration" ||
        kind === "action" ||
        kind === "speech"
    ) ?? [];
  let latestNpcIdx = -1;
  for (let i = messages.length - 1; i >= 0; i -= 1) {
    if (messages[i].kind === "npc") {
      latestNpcIdx = i;
      break;
    }
  }
  const retryableHistory = (session?.turn_history ?? []).filter(
    (item) => item.can_retry || item.can_full_retry
  );
  const branches = session?.branches ?? [];
  const currentBranch = branches.find((b) => b.id === session?.branch_id);
  let swipeSiblings: Branch[] = [];
  if (currentBranch) {
    if (currentBranch.parent_branch_id != null && currentBranch.parent_version != null) {
      const pId = currentBranch.parent_branch_id;
      const pVer = currentBranch.parent_version;
      const parent = branches.find((b) => b.id === pId);
      const children = branches.filter(
        (b) => b.parent_branch_id === pId && b.parent_version === pVer
      );
      swipeSiblings = parent && parent.version > pVer ? [parent, ...children] : children;
    } else if (currentBranch.version > 0) {
      const childVer = currentBranch.version - 1;
      const children = branches.filter(
        (b) => b.parent_branch_id === currentBranch.id && b.parent_version === childVer
      );
      if (children.length > 0) swipeSiblings = [currentBranch, ...children];
    }
  }
  const swipeIdx = swipeSiblings.findIndex((b) => b.id === session?.branch_id);
  const [historyGenId, setHistoryGenId] = useState("");
  const [retryMode, setRetryMode] = useState<RetryMode>("expression");
  const [recompileAcc, setRecompileAcc] = useState(false);
  const [showEditTurn, setShowEditTurn] = useState(false);
  const [editDraft, setEditDraft] = useState("");
  const scope = `${session?.id}:${session?.branch_id}`;
  const lastScope = useRef(scope);

  useEffect(() => {
    setHistoryGenId(retryableHistory[0]?.id ?? "");
  }, [scope, retryableHistory.length]);

  function onScroll(event: UIEvent<HTMLDivElement>) {
    const target = event.currentTarget;
    atEnd.current = target.scrollHeight - target.scrollTop - target.clientHeight < 65;
  }
  useEffect(() => {
    const changed = lastScope.current !== scope;
    lastScope.current = scope;
    if (viewport.current && (changed || atEnd.current))
      viewport.current.scrollTop = viewport.current.scrollHeight;
  }, [messages.length, scope]);

  const working = generation?.status === "running";
  const error =
    generation?.status === "failed"
      ? (generation.errorCode && failureLabels[generation.errorCode]) ||
        "Lượt chưa qua kiểm tra hoặc bị gián đoạn."
      : "";
  const latestRetryMode = generation?.can_retry
    ? "expression"
    : generation?.status === "failed" && generation.can_full_retry
      ? "full"
      : null;
  const activeStage = generation ? stageIndex(generation.stage) : -1;
  const activeHistory = retryableHistory.find((item) => item.id === historyGenId) ?? retryableHistory[0];
  const activeHistoryId = activeHistory?.id ?? "";
  const activeRetryMode = retryMode === "expression" && !activeHistory?.can_retry ? "full" : retryMode;
  return (
    <section className="panel timeline" aria-labelledby="timeline-title">
      <header className="panel-header">
        <div className="panel-heading">
          <BookOpen className="section-icon" size={20} aria-hidden="true" />
          <h2 id="timeline-title">Nhật ký câu chuyện</h2>
        </div>
        <span className="tag neutral">{messages.length.toString().padStart(2, "0")} mục</span>
      </header>
      {presentationMode === "story" && session && (
        <div className="story-chapter" aria-label="Tiêu đề chương truyện">
          <span className="story-chapter-num">
            CHƯƠNG {presentation?.chapter.number ?? 1}
          </span>
          <span className="story-chapter-title">
            {presentation?.chapter.title ?? session.scenario} · {session.scene.location} ·{" "}
            {session.scene.clock}
          </span>
        </div>
      )}
      <div
        ref={viewport}
        className="timeline-scroll"
        onScroll={onScroll}
        tabIndex={messages.length ? 0 : undefined}
        role="group"
        aria-label="Nhật ký đã ghi nhận"
      >
        {messages.length > 0 ? (
          <ol className="message-list" role="list">
            {messages.map((message, index) => {
              const narrative =
                message.kind === "system" ||
                message.kind === "narration" ||
                message.kind === "action";
              const own = message.kind === "user" || message.speaker_id === "user";
              const speaker = own ? "Bạn" : message.speaker;
              const heading =
                message.kind === "action"
                  ? `${speaker} · Cử chỉ`
                  : narrative
                    ? "Diễn biến"
                    : speaker;
              return (
                <li
                  key={`${scope}:${index}`}
                  className={`${narrative ? "message narrative" : "message"}${index === latestNpcIdx ? " latest-npc" : ""}`}
                >
                  {narrative ? (
                    <span className="event-icon">
                      <MapPin size={15} aria-hidden="true" />
                    </span>
                  ) : (
                    <CharacterPortrait
                      url={
                        presentation?.characters.find((c) => c.id === message.speaker_id)?.avatar
                          ?.url ?? null
                      }
                      initial={speaker.trim()[0]?.toLocaleUpperCase("vi") || "·"}
                      name={speaker}
                      id={message.speaker_id}
                    />
                  )}
                  <div className="message-content">
                    <div className="field-top">
                      <p className="message-name">{heading}</p>
                      {ttsEnabled && message.kind === "npc" && (
                        <button
                          type="button"
                          className="text-button"
                          aria-label={`Đọc thoại ${speaker}`}
                          onClick={() => speakVi(message.text)}
                        >
                          <Volume2 size={14} aria-hidden="true" />
                        </button>
                      )}
                    </div>
                    <p className="message-text">{message.text}</p>
                  </div>
                </li>
              );
            })}
          </ol>
        ) : (
          <div className="timeline-empty">
            <div className="empty-mark" aria-hidden="true">
              <BookOpen size={24} />
            </div>
            <h3>{session ? "Câu chuyện chưa có lời thoại" : "Chưa mở phiên nhập vai"}</h3>
            <p>
              {session
                ? "Soạn lượt đầu tiên hoặc nạp một lượt mẫu bên dưới."
                : "Chọn kịch bản và mở phiên để xem cảnh cùng lời thoại đã ghi nhận."}
            </p>
            {session && (
              <a className="inline-link" href="#composer-title">
                Soạn lượt đầu <ArrowRight size={15} aria-hidden="true" />
              </a>
            )}
          </div>
        )}
      </div>
      <div className="timeline-status">
        <p className="status-line" role="status">
          {tracking ? (
            <>
              <Radio className={working ? "pulse-icon" : undefined} size={17} aria-hidden="true" />
              <span>
                {working && generation ? stageCopy(generation) : "Đang đồng bộ nhật ký và cảnh…"}
                {polling && <small>Kiểm tra trạng thái định kỳ</small>}
              </span>
            </>
          ) : error ? (
            <>
              <TriangleAlert size={17} aria-hidden="true" />
              <span>{error} Cảnh và nhật ký trước đó vẫn được giữ.</span>
            </>
          ) : (
            <>
              <ShieldCheck size={17} aria-hidden="true" />
              <span>
                {generation?.status === "committed"
                  ? "Lượt đã ghi nhận. Nhật ký và cảnh đã đồng bộ."
                  : "Nhật ký chỉ hiện nội dung đã ghi nhận."}
              </span>
            </>
          )}
        </p>
        {tracking && working && (
          <div className="field-top">
            <ol className="stage-list" aria-label="Các bước của lượt" role="list">
              {stages.map(([key, label], index) => (
                <li
                  key={key}
                  aria-current={index === activeStage ? "step" : undefined}
                  className={index === activeStage ? "active" : undefined}
                >
                  {index < activeStage && <Check size={11} aria-hidden="true" />}
                  {label}
                </li>
              ))}
            </ol>
            <button
              type="button"
              className="button secondary danger-button"
              disabled={cancelDisabled}
              onClick={onCancel}
            >
              Hủy lượt
            </button>
          </div>
        )}
        {!tracking && (latestRetryMode || retryableHistory.length > 0) && (
          <div className="retry-row">
            {latestRetryMode && (
              <>
                <button
                  type="button"
                  className="button secondary"
                  onClick={() => onRetry(undefined, latestRetryMode, recompileAcc)}
                  disabled={locked}
                >
                  {latestRetryMode === "full" ? "Thử lại toàn bộ lượt" : error ? "Thử lại lượt" : "Viết phản hồi khác"}
                </button>
                <small>Nếu thành công, phản hồi mới sẽ nằm ở nhánh riêng.</small>
              </>
            )}
            {swipeSiblings.length >= 2 && swipeIdx >= 0 && (
              <div className="swipe-bar" role="group" aria-label="Chuyển biến thể phản hồi">
                <button
                  type="button"
                  className="button secondary"
                  disabled={locked}
                  aria-label="Phản hồi trước"
                  onClick={() =>
                    onSwitchBranch(
                      swipeSiblings[(swipeIdx - 1 + swipeSiblings.length) % swipeSiblings.length].id
                    )
                  }
                >
                  ◀
                </button>
                <span className="tag neutral">
                  Phản hồi {swipeIdx + 1}/{swipeSiblings.length}
                </span>
                <button
                  type="button"
                  className="button secondary"
                  disabled={locked}
                  aria-label="Phản hồi sau"
                  onClick={() =>
                    onSwitchBranch(swipeSiblings[(swipeIdx + 1) % swipeSiblings.length].id)
                  }
                >
                  ▶
                </button>
              </div>
            )}
            {retryableHistory.length > 0 && activeHistoryId && (
              <div className="history-retry">
                <label htmlFor="retry-history-select" className="sr-only">
                  Chọn lượt để thử lại
                </label>
                <select
                  id="retry-history-select"
                  value={activeHistoryId}
                  disabled={locked}
                  onChange={(event) => setHistoryGenId(event.target.value)}
                >
                  {retryableHistory.map((item) => (
                    <option key={item.id} value={item.id}>
                      Lượt v{item.version} ({item.api_calls} call)
                    </option>
                  ))}
                </select>
                <label htmlFor="retry-mode-select" className="sr-only">
                  Chế độ thử lại
                </label>
                <select
                  id="retry-mode-select"
                  value={activeRetryMode}
                  disabled={locked}
                  onChange={(event) => setRetryMode(event.target.value as RetryMode)}
                >
                  <option value="expression" disabled={!activeHistory?.can_retry}>Viết lại (S2)</option>
                  <option value="decision">Quyết định (S1)</option>
                  <option value="full">Toàn lượt (S0)</option>
                </select>
                <label htmlFor="retry-recompile-acc" className="helper">
                  <input
                    id="retry-recompile-acc"
                    type="checkbox"
                    checked={recompileAcc}
                    disabled={locked}
                    onChange={(event) => setRecompileAcc(event.target.checked)}
                  />{" "}
                  Biên dịch lại ACC
                </label>
                <button
                  type="button"
                  className="button secondary"
                  disabled={locked}
                  onClick={() => onRetry(activeHistoryId, activeRetryMode, recompileAcc)}
                >
                  Thử lại lượt đã chọn
                </button>
                <button
                  type="button"
                  className="button secondary"
                  disabled={locked}
                  onClick={() => setShowEditTurn((prev) => !prev)}
                >
                  Sửa lượt
                </button>
              </div>
            )}
            {showEditTurn && activeHistoryId && (
              <div className="inspector-sub" style={{ width: "100%" }}>
                <label htmlFor="edit-turn-draft" className="field-label">
                  Nội dung lượt đã sửa (tạo nhánh mới từ trước lượt này)
                </label>
                <textarea
                  id="edit-turn-draft"
                  aria-label="Nội dung lượt đã sửa"
                  rows={2}
                  disabled={locked}
                  placeholder='*mở cửa bếp* "Chào Bella..."'
                  value={editDraft}
                  onChange={(event) => setEditDraft(event.target.value)}
                />
                <div className="session-actions">
                  <button
                    type="button"
                    className="button primary"
                    disabled={locked || !editDraft.replace(/\([^()]*\)/g, "").trim()}
                    onClick={() => {
                      onEditTurn(activeHistoryId, editDraft, recompileAcc);
                      setShowEditTurn(false);
                      setEditDraft("");
                    }}
                  >
                    Tạo nhánh từ lượt đã sửa
                  </button>
                  <button
                    type="button"
                    className="button secondary"
                    onClick={() => setShowEditTurn(false)}
                  >
                    Đóng
                  </button>
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}

function doorState(exit: DoorExit) {
  if (exit.door_state === "locked") return { label: "Đã khóa", tone: "danger" };
  if (exit.door_state === "closed") return { label: "Đang đóng", tone: "warm" };
  if (exit.door_state === "open") return { label: "Đang mở", tone: "green" };
  if (!exit.door_id) return { label: "Lối thông", tone: "neutral" };
  return { label: "Chưa rõ", tone: "neutral" };
}

const metricLabels: Record<string, string> = {
  anger: "Giận",
  trust: "Tin cậy",
  concern: "Lo lắng",
  curiosity: "Tò mò",
  belief_uncaring: "Nghi ngờ",
};

const statusLabels: Record<string, { label: string; tone: string }> = {
  awake: { label: "Thức", tone: "green" },
  busy: { label: "Đang bận", tone: "warm" },
  sleeping: { label: "Đang ngủ", tone: "neutral" },
};

function StageMetricsRow({ label, data }: { label: string; data: Record<string, unknown> }) {
  const model =
    typeof data.model === "string"
      ? data.model
      : typeof data.model_id === "string"
        ? data.model_id
        : "—";
  const inTok = typeof data.input_tokens === "number" ? data.input_tokens : null;
  const outTok = typeof data.output_tokens === "number" ? data.output_tokens : null;
  const cached = typeof data.cached_input_tokens === "number" ? data.cached_input_tokens : null;
  const latency = typeof data.latency_ms === "number" ? data.latency_ms : null;
  const cost = typeof data.cost === "number" ? data.cost : null;
  return (
    <div className="stage-metric-card">
      <div className="stage-metric-top">
        <strong>{label}</strong>
        <code>{model}</code>
      </div>
      <p className="helper">
        {inTok !== null && `in ${inTok}`}
        {outTok !== null && ` · out ${outTok}`}
        {cached !== null && cached > 0 && ` · cache ${cached}`}
        {latency !== null && ` · ${latency} ms`}
        {cost !== null && ` · $${cost.toFixed(6)}`}
      </p>
    </div>
  );
}

export function Inspector({
  session,
  presentation,
  showHud,
  sessionsList,
  generation,
  inspector,
  genres,
  onChangeGenre,
  accPresets,
  accPreview,
  onSaveAcc,
  onPreviewAcc,
  inspectorScope,
  onScopeChange,
  locked,
  onSwitch,
  onSelectSession,
  onRenameSession,
  onDeleteSession,
  onExportSession,
  onImportSession,
  onMapNavigate,
  onUpdatePlugins,
  onPluginAction,
}: {
  session: Session | null;
  presentation: PresentationView | null;
  showHud: boolean;
  sessionsList: SessionSummary[];
  generation: Generation | null;
  inspector: InspectorData | null;
  genres: GenreInfo[];
  onChangeGenre: (genre: string) => void;
  accPresets: AccPreset[];
  accPreview: AccPreview | null;
  onSaveAcc: (next: {
    enabled: boolean;
    mode: AccMode;
    entries: AccEntry[];
    limits?: Record<string, number>;
  }) => void;
  onPreviewAcc: (draftText?: string) => Promise<void>;
  inspectorScope: VisibilityScope;
  onScopeChange: (scope: VisibilityScope) => void;
  locked: boolean;
  onSwitch: (id: string) => void;
  onSelectSession: (id: string) => void;
  onRenameSession: (title: string) => void;
  onDeleteSession: (id: string) => void;
  onExportSession: (id: string) => Promise<Record<string, unknown> | null>;
  onImportSession: (payload: Record<string, unknown>) => Promise<void>;
  onMapNavigate: (destinationId: string, doorId: string | null, doorState: string | null) => void;
  onUpdatePlugins: (enabled: boolean, modules: Record<string, boolean>) => void;
  onPluginAction: (action: "unlock_skill" | "craft_item" | "equip_item", targetId: string) => void;
}) {
  const [tab, setTab] = useState<"characters" | "decision" | "acc">("characters");
  const [selectedSessionId, setSelectedSessionId] = useState("");
  const [sessionFilter, setSessionFilter] = useState("");
  const [sessionTitleInput, setSessionTitleInput] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [importText, setImportText] = useState("");
  const [importError, setImportError] = useState("");
  const [exportPreview, setExportPreview] = useState("");
  const [accEnabled, setAccEnabled] = useState(false);
  const [accMode, setAccMode] = useState<AccMode>("automatic");
  const [accEntries, setAccEntries] = useState<AccEntry[]>([]);
  const [selectedPresetId, setSelectedPresetId] = useState("house_lore_pack");
  const [newEntryId, setNewEntryId] = useState("");
  const [newEntryKind, setNewEntryKind] = useState<AccEntry["kind"]>("knowledge");
  const [newEntryTriggerType, setNewEntryTriggerType] = useState<
    "keyword" | "always" | "regex" | "location" | "entity"
  >("keyword");
  const [newEntryKeyword, setNewEntryKeyword] = useState("");
  const [newEntryTargetCog, setNewEntryTargetCog] = useState(true);
  const [newEntryTargetExp, setNewEntryTargetExp] = useState(true);
  const [newEntrySection, setNewEntrySection] = useState("world_lore");
  const [newEntryPriority, setNewEntryPriority] = useState(70);
  const [newEntrySticky, setNewEntrySticky] = useState(0);
  const [newEntryCooldown, setNewEntryCooldown] = useState(0);
  const [newEntryContent, setNewEntryContent] = useState("");
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null);
  const [changedEntryTrigger, setChangedEntryTrigger] = useState(false);
  const [accCogLimit, setAccCogLimit] = useState(1000);
  const [accExpLimit, setAccExpLimit] = useState(800);
  const [previewDraft, setPreviewDraft] = useState("");

  useEffect(() => {
    setSessionTitleInput(session?.title ?? "");
  }, [session?.id, session?.title]);

  useEffect(() => {
    if (inspector?.acc) {
      setAccEnabled(inspector.acc.enabled);
      setAccMode(inspector.acc.mode);
      setAccEntries(inspector.acc.entries ?? []);
      setAccCogLimit(Number(inspector.acc.limits?.cognition_optional_budget_tokens ?? 1000));
      setAccExpLimit(Number(inspector.acc.limits?.expression_optional_budget_tokens ?? 800));
    }
  }, [session?.id, session?.branch_id, inspector?.acc?.profile_version]);
  const scene = session?.scene;
  const branch = session?.branches.find((item) => item.id === session.branch_id);
  const inventory = session?.inventory ?? [];
  const roomItems = session?.room_items ?? [];
  const activeSavedId = sessionsList.some((item) => item.id === selectedSessionId)
    ? selectedSessionId
    : (session?.id ?? sessionsList[0]?.id ?? "");

  async function handleExport() {
    if (!session || locked) return;
    const data = await onExportSession(session.id);
    if (!data) return;
    const formatted = JSON.stringify(data, null, 2);
    setExportPreview(formatted);
  }

  async function handleImportSubmit() {
    setImportError("");
    try {
      const parsed = JSON.parse(importText) as Record<string, unknown>;
      await onImportSession(parsed);
      setImportText("");
      setShowImport(false);
    } catch {
      setImportError("JSON không hợp lệ hoặc thiếu trường bắt buộc.");
    }
  }

  return (
    <aside className="inspector" aria-label="Cảnh và trạng thái">
      <section className="panel scene" aria-labelledby="scene-title">
        <header className="panel-header">
          <div className="panel-heading">
            <MapPin size={20} className="section-icon" aria-hidden="true" />
            <h2 id="scene-title" tabIndex={-1}>
              Cảnh hiện tại
            </h2>
          </div>
        </header>
        <div className="scene-body">
          <div className="location-card">
            <span className="eyebrow">Vị trí của bạn</span>
            <h3>{scene?.location ?? "Chưa vào cảnh"}</h3>
            <p>
              <Clock3 size={15} aria-hidden="true" />{" "}
              {scene ? <time dateTime={scene.clock}>{scene.clock}</time> : "Chưa có giờ trong cảnh"}
            </p>
            <span className="location-mark" aria-hidden="true">
              <MapPin size={54} strokeWidth={1} />
            </span>
          </div>
          <div className="scene-group">
            <h3>
              <DoorClosed size={17} aria-hidden="true" /> Lối ra
            </h3>
            {scene?.exits.length ? (
              <ul className="scene-list" role="list">
                {scene.exits.map((exit) => {
                  const state = doorState(exit);
                  return (
                    <li key={exit.id}>
                      <div>
                        <span>{exit.label}</span>
                        <small>{exit.door_id || exit.id}</small>
                      </div>
                      <span className={`tag ${state.tone}`}>{state.label}</span>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <p className="helper">
                {scene ? "Không có lối ra quan sát được." : "Lối ra sẽ hiện khi mở phiên."}
              </p>
            )}
          </div>
          <div className="scene-group">
            <h3>
              <UsersRound size={17} aria-hidden="true" /> Nhân vật ở gần
            </h3>
            {scene?.nearby.length ? (
              <ul className="actors" role="list">
                {scene.nearby.map((actor) => (
                  <li key={actor.id}>
                    <CharacterPortrait
                      url={
                        presentation?.characters.find((c) => c.id === actor.id)?.avatar?.url ?? null
                      }
                      initial={actor.name[0]?.toLocaleUpperCase("vi") || "·"}
                      name={actor.name}
                      id={actor.id}
                    />{" "}
                    <span>{actor.name}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="helper">
                {scene ? "Không có nhân vật ở gần." : "Chưa có nhân vật trong cảnh."}
              </p>
            )}
          </div>
          {(inventory.length > 0 || roomItems.length > 0) && (
            <div className="scene-group">
              <h3>
                <Backpack size={17} aria-hidden="true" /> Vật phẩm &amp; Túi đồ
              </h3>
              {inventory.length > 0 && (
                <div className="inspector-sub">
                  <span className="sub-label">Túi đồ</span>
                  <div className="pill-wrap">
                    {inventory.map((item) => (
                      <span key={item.id} className="tag green">
                        {item.name}
                      </span>
                    ))}
                  </div>
                </div>
              )}
              {roomItems.length > 0 && (
                <div className="inspector-sub">
                  <span className="sub-label">Có thể nhặt</span>
                  <div className="pill-wrap">
                    {roomItems.map((item) => (
                      <span key={item.id} className="tag warm">
                        {item.name}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
          {session && genres.length > 0 && (
            <div className="scene-group">
              <label htmlFor="genre-select" className="field-label">
                Thể loại (L7)
              </label>
              <select
                id="genre-select"
                value={session.genre ?? "slice_of_life"}
                disabled={locked}
                onChange={(event) => onChangeGenre(event.target.value)}
              >
                {genres.map((item) => (
                  <option key={item.id} value={item.id}>
                    {item.name_vi}
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>
      </section>

      <section className="panel" aria-labelledby="branch-title">
        <header className="panel-header">
          <div className="panel-heading">
            <GitBranch size={20} className="section-icon" aria-hidden="true" />
            <h2 id="branch-title">Nhánh câu chuyện</h2>
          </div>
          {session && <span className="tag neutral">{session.branches.length} nhánh</span>}
        </header>
        <div className="inspector-body">
          {session && branch ? (
            <BranchPicker
              key={`${session.id}:${branch.id}`}
              session={session}
              locked={locked}
              onSwitch={onSwitch}
            />
          ) : (
            <p className="helper">Mở phiên để xem nhánh câu chuyện.</p>
          )}
        </div>
      </section>

      <section className="panel" aria-labelledby="sessions-title">
        <header className="panel-header">
          <div className="panel-heading">
            <FolderOpen size={20} className="section-icon" aria-hidden="true" />
            <h2 id="sessions-title">Quản lý phiên</h2>
          </div>
          <span className="tag neutral">{sessionsList.length} phiên</span>
        </header>
        <div className="inspector-body session-manager">
          {sessionsList.length > 0 && (
            <>
              <input
                aria-label="Tìm phiên đã lưu"
                placeholder="Lọc phiên theo tên hoặc kịch bản..."
                value={sessionFilter}
                disabled={locked}
                onChange={(event) => setSessionFilter(event.target.value)}
              />
              <label className="field-label" htmlFor="saved-session-select">
                Chọn phiên đã lưu
              </label>
              <select
                id="saved-session-select"
                value={activeSavedId}
                disabled={locked}
                onChange={(event) => setSelectedSessionId(event.target.value)}
              >
                {sessionsList
                  .filter((item) => {
                    const q = sessionFilter.trim().toLocaleLowerCase("vi");
                    if (!q) return true;
                    const text = `${item.title ?? ""} ${scenarios[item.scenario] ?? item.scenario}`.toLocaleLowerCase("vi");
                    return text.includes(q);
                  })
                  .map((item) => (
                    <option key={item.id} value={item.id}>
                      {(item.title || scenarios[item.scenario] || item.scenario)} · v{item.version} · {item.clock}
                      {item.id === session?.id ? " (đang mở)" : ""}
                    </option>
                  ))}
              </select>
              {session && (
                <div className="session-actions">
                  <input
                    aria-label="Tên phiên nhập vai"
                    placeholder="Đặt tên phiên..."
                    value={sessionTitleInput}
                    disabled={locked}
                    onChange={(event) => setSessionTitleInput(event.target.value)}
                  />
                  <button
                    type="button"
                    className="button secondary"
                    disabled={locked || !sessionTitleInput.trim()}
                    onClick={() => onRenameSession(sessionTitleInput.trim())}
                  >
                    Đổi tên
                  </button>
                </div>
              )}
              <div className="session-actions">
                <button
                  type="button"
                  className="button secondary"
                  disabled={locked || !activeSavedId || activeSavedId === session?.id}
                  onClick={() => onSelectSession(activeSavedId)}
                >
                  Mở phiên đã lưu
                </button>
                <button
                  type="button"
                  className="button secondary danger-button"
                  disabled={locked || !activeSavedId}
                  onClick={() => onDeleteSession(activeSavedId)}
                >
                  <Trash2 size={15} aria-hidden="true" /> Xóa phiên
                </button>
              </div>
            </>
          )}
          <div className="session-actions">
            {session && (
              <button
                type="button"
                className="button secondary"
                disabled={locked}
                onClick={() => void handleExport()}
              >
                <Download size={15} aria-hidden="true" /> Xuất JSON
              </button>
            )}
            <button
              type="button"
              className="button secondary"
              disabled={locked}
              onClick={() => {
                setShowImport(!showImport);
                setImportError("");
              }}
            >
              <Upload size={15} aria-hidden="true" /> Nhập JSON
            </button>
          </div>
          {exportPreview && (
            <div className="inspector-sub">
              <div className="field-top">
                <span className="sub-label">Bản xuất phiên</span>
                <div className="session-actions">
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => {
                      const blob = new Blob([exportPreview], { type: "application/json" });
                      const url = URL.createObjectURL(blob);
                      const a = document.createElement("a");
                      a.href = url;
                      a.download = `rp-session-${session?.id ?? "export"}.json`;
                      a.click();
                      URL.revokeObjectURL(url);
                    }}
                  >
                    Tải tệp JSON
                  </button>
                  <button
                    type="button"
                    className="text-button"
                    onClick={() => setExportPreview("")}
                  >
                    Đóng
                  </button>
                </div>
              </div>
              <textarea aria-label="Dữ liệu xuất phiên" readOnly rows={4} value={exportPreview} />
            </div>
          )}
          {showImport && (
            <div className="inspector-sub">
              <label htmlFor="import-json-file" className="field-label">
                Chọn tệp JSON từ máy hoặc dán bên dưới
              </label>
              <input
                id="import-json-file"
                type="file"
                accept=".json,application/json"
                onChange={(event) => {
                  const file = event.target.files?.[0];
                  if (!file) return;
                  void file.text().then(setImportText).catch(() => {});
                }}
              />
              <label htmlFor="import-json-input" className="field-label">
                Dán JSON phiên đã xuất
              </label>
              <textarea
                id="import-json-input"
                rows={4}
                value={importText}
                onChange={(event) => setImportText(event.target.value)}
                placeholder='{"scenario":"golden","state":...,"messages":[]}'
              />
              {importError && (
                <p className="inline-error" role="alert">
                  {importError}
                </p>
              )}
              <button
                type="button"
                className="button primary"
                disabled={locked || !importText.trim()}
                onClick={() => void handleImportSubmit()}
              >
                Nạp phiên JSON
              </button>
            </div>
          )}
        </div>
      </section>

      <LocationMapPanel presentation={presentation} locked={locked} onNavigate={onMapNavigate} />
      <RelationshipAndJournalPanel presentation={presentation} showHud={showHud} />
      <GameplayPluginsPanel
        plugins={presentation?.plugins ?? null}
        locked={locked}
        onUpdatePlugins={onUpdatePlugins}
        onPluginAction={onPluginAction}
      />

      <section className="panel" aria-labelledby="diagnostics-title">
        <header className="panel-header">
          <div className="panel-heading">
            <Activity size={20} className="section-icon" aria-hidden="true" />
            <h2 id="diagnostics-title">Chẩn đoán lượt</h2>
          </div>
        </header>
        <div className="inspector-body">
          <dl className="metrics">
            <div>
              <dt>Phiên bản cảnh</dt>
              <dd>{session ? `v${session.version}` : "—"}</dd>
            </div>
            <div>
              <dt>Trạng thái lượt</dt>
              <dd>{generation ? stageCopy(generation) : "Chưa chạy"}</dd>
            </div>
            <div>
              <dt>Lần gọi mô hình</dt>
              <dd>{generation?.api_calls ?? "—"}</dd>
            </div>
            <div>
              <dt>Thời gian xử lý</dt>
              <dd>
                {generation?.elapsed_ms !== undefined
                  ? `${new Intl.NumberFormat("vi-VN").format(generation.elapsed_ms)} ms`
                  : "—"}
              </dd>
            </div>
          </dl>
        </div>
      </section>

      <section className="panel" aria-labelledby="live-inspector-title">
        <header className="panel-header">
          <div className="panel-heading">
            <Brain size={20} className="section-icon" aria-hidden="true" />
            <h2 id="live-inspector-title">Live Inspector</h2>
          </div>
          <div className="mode-tabs" role="group" aria-label="Góc nhìn dữ liệu">
            <button
              type="button"
              className={`tab-pill${inspectorScope === "debug" ? " active" : ""}`}
              aria-pressed={inspectorScope === "debug"}
              onClick={() => onScopeChange("debug")}
            >
              <Eye size={13} aria-hidden="true" /> Chẩn đoán
            </button>
            <button
              type="button"
              className={`tab-pill${inspectorScope === "author" ? " active" : ""}`}
              aria-pressed={inspectorScope === "author"}
              onClick={() => onScopeChange("author")}
            >
              <Sparkles size={13} aria-hidden="true" /> Tác giả
            </button>
            <button
              type="button"
              className={`tab-pill${inspectorScope === "player" ? " active" : ""}`}
              aria-pressed={inspectorScope === "player"}
              onClick={() => onScopeChange("player")}
            >
              <EyeOff size={13} aria-hidden="true" /> Người chơi
            </button>
          </div>
        </header>
        <div className="inspector-body">
          {inspectorScope === "player" ? (
            <p className="helper">
              Chế độ Người chơi: ẩn vị trí ngoài tầm nhìn, cảm xúc, niềm tin và quyết định nội bộ
              của NPC.
            </p>
          ) : !session ? (
            <p className="helper">Mở phiên để theo dõi tâm lý, ký ức và quyết định NPC.</p>
          ) : !inspector ? (
            <p className="helper">Đang tải dữ liệu inspector…</p>
          ) : (
            <>
              <div
                className="mode-tabs inspector-tabs"
                role="tablist"
                aria-label="Mục kiểm tra"
                onKeyDown={(e) => {
                  const order: ("characters" | "decision" | "acc")[] = [
                    "characters",
                    "decision",
                    "acc",
                  ];
                  const idx = order.indexOf(tab);
                  const indices: Record<string, number> = {
                    ArrowRight: (idx + 1) % order.length,
                    ArrowLeft: (idx - 1 + order.length) % order.length,
                    Home: 0,
                    End: order.length - 1,
                  };
                  const index = indices[e.key];
                  if (index === undefined) return;
                  e.preventDefault();
                  setTab(order[index]);
                  e.currentTarget.querySelector<HTMLElement>(`#inspector-tab-${order[index]}`)?.focus();
                }}
              >
                <button
                  id="inspector-tab-characters"
                  type="button"
                  role="tab"
                  tabIndex={tab === "characters" ? 0 : -1}
                  aria-controls={tab === "characters" ? "inspector-panel-characters" : undefined}
                  aria-selected={tab === "characters"}
                  className={`tab-pill${tab === "characters" ? " active" : ""}`}
                  onClick={() => setTab("characters")}
                >
                  Nhân vật
                </button>
                <button
                  id="inspector-tab-decision"
                  type="button"
                  role="tab"
                  tabIndex={tab === "decision" ? 0 : -1}
                  aria-controls={tab === "decision" ? "inspector-panel-decision" : undefined}
                  aria-selected={tab === "decision"}
                  className={`tab-pill${tab === "decision" ? " active" : ""}`}
                  onClick={() => setTab("decision")}
                >
                  Quyết định
                </button>
                <button
                  id="inspector-tab-acc"
                  type="button"
                  role="tab"
                  tabIndex={tab === "acc" ? 0 : -1}
                  aria-controls={tab === "acc" ? "inspector-panel-acc" : undefined}
                  aria-selected={tab === "acc"}
                  className={`tab-pill${tab === "acc" ? " active" : ""}`}
                  onClick={() => setTab("acc")}
                >
                  ACC / Lore
                </button>
              </div>
              {tab === "characters" ? (
                <div
                  id="inspector-panel-characters"
                  role="tabpanel"
                  aria-labelledby="inspector-tab-characters"
                  className="inspector-stack"
                >
                  {inspector.characters.map((char) => {
                    const st = statusLabels[char.status ?? "awake"] ?? statusLabels.awake;
                    return (
                      <article key={char.id} className="inspector-card">
                        <div className="inspector-card-head">
                          <div className="inspector-actor">
                            <CharacterPortrait
                              url={
                                presentation?.characters.find((c) => c.id === char.id)?.avatar
                                  ?.url ?? null
                              }
                              initial={char.name[0]?.toLocaleUpperCase("vi") || "·"}
                              name={char.name}
                              id={char.id}
                            />
                            <strong>{char.name}</strong>
                          </div>
                          <div className="pill-wrap">
                            <span className={`tag ${st.tone}`}>{st.label}</span>
                            <span className="tag neutral">{char.location}</span>
                          </div>
                        </div>
                        {char.activity && (
                          <p className="helper">
                            Hoạt động: <code>{char.activity}</code>
                          </p>
                        )}
                        <div className="meter-grid">
                          {Object.entries(char.relationships).map(([metric, val]) => (
                            <div key={metric} className="meter-row">
                              <div className="meter-label">
                                <span>{metricLabels[metric] ?? metric}</span>
                                <span>{val.toFixed(2)}</span>
                              </div>
                              <div className="meter-track">
                                <div className="meter-fill" style={{ width: `${Math.round(val * 100)}%` }} />
                              </div>
                            </div>
                          ))}
                        </div>
                        {char.goals && char.goals.length > 0 && (
                          <div className="inspector-sub">
                            <span className="sub-label">Mục tiêu ({char.goals.length})</span>
                            <ul className="mini-list" role="list">
                              {char.goals.map((g) => (
                                <li key={g.id}>
                                  <span>{g.text}</span>
                                  <span className={`tag ${g.status === "completed" ? "green" : "neutral"}`}>
                                    {g.status === "completed" ? "Hoàn thành" : "Đang theo đuổi"}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {char.knowledge.length > 0 && (
                          <div className="inspector-sub">
                            <span className="sub-label">Tri thức ({char.knowledge.length})</span>
                            <div className="pill-wrap">
                              {char.knowledge.map((k) => (
                                <span key={k.id} className="tag green" title={k.text}>
                                  {k.id}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                        {char.beliefs.length > 0 && (
                          <div className="inspector-sub">
                            <span className="sub-label">Niềm tin ({char.beliefs.length})</span>
                            <ul className="mini-list" role="list">
                              {char.beliefs.map((b) => (
                                <li key={b.id}>
                                  <span>
                                    {b.proposition} ({b.confidence.toFixed(2)})
                                    {b.source_chain && b.source_chain.length > 0 && (
                                      <small> · nguồn: {b.source_chain.join(" → ")}</small>
                                    )}
                                  </span>
                                  <span
                                    className={`tag ${
                                      b.truth_status === "verified_true"
                                        ? "green"
                                        : b.truth_status === "verified_false"
                                          ? "danger"
                                          : "warm"
                                    }`}
                                  >
                                    {b.truth_status === "verified_true"
                                      ? "Đã xác nhận"
                                      : b.truth_status === "verified_false"
                                        ? "Đã bác bỏ"
                                        : "Chưa xác minh"}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        {char.open_questions.length > 0 && (
                          <div className="inspector-sub">
                            <span className="sub-label">
                              Câu hỏi mở ({char.open_questions.length})
                            </span>
                            <ul className="mini-list" role="list">
                              {char.open_questions.map((q) => (
                                <li key={q.id}>
                                  <span>{q.text}</span>
                                  <span
                                    className={`tag ${q.status === "resolved" ? "green" : "neutral"}`}
                                  >
                                    {q.status === "resolved" ? "Đã giải đáp" : "Đang mở"}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          </div>
                        )}
                        <div className="inspector-sub">
                          <span className="sub-label">Ký ức ({char.memory_count})</span>
                          {char.recent_memories.length > 0 ? (
                            <ul className="mini-list" role="list">
                              {char.recent_memories.slice(0, 3).map((mem) => (
                                <li key={mem.id}>
                                  <span>
                                    {mem.turn > 0 ? `L${mem.turn}` : "Gốc"}: {mem.content}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          ) : (
                            <p className="helper">Chưa có ký ức được chứng kiến.</p>
                          )}
                        </div>
                      </article>
                    );
                  })}
                </div>
              ) : tab === "acc" ? (
                <div
                  id="inspector-panel-acc"
                  role="tabpanel"
                  aria-labelledby="inspector-tab-acc"
                  className="inspector-stack"
                >
                  <div className="inspector-card">
                    <div className="inspector-card-head">
                      <strong>Điều khiển ngữ cảnh (ACC)</strong>
                      <span className={`tag ${accEnabled ? "green" : "neutral"}`}>
                        p{inspector.acc?.profile_version ?? 1} · {accEntries.length} mục
                      </span>
                    </div>
                    <div className="session-actions">
                      <label htmlFor="acc-enabled-toggle" className="field-label">
                        <input
                          id="acc-enabled-toggle"
                          type="checkbox"
                          checked={accEnabled}
                          disabled={locked}
                          onChange={(event) => setAccEnabled(event.target.checked)}
                        />{" "}
                        Bật ACC
                      </label>
                      <select
                        id="acc-mode-select"
                        aria-label="Chế độ ACC"
                        value={accMode}
                        disabled={locked}
                        onChange={(event) => setAccMode(event.target.value as AccMode)}
                      >
                        <option value="automatic">Tự động</option>
                        <option value="advanced">Nâng cao</option>
                        <option value="expert">Chuyên gia</option>
                      </select>
                    </div>
                    {accPresets.length > 0 && (
                      <div className="inspector-sub">
                        <label htmlFor="acc-preset-select" className="field-label">
                          Gói mẫu / Lorebook sẵn có
                        </label>
                        <div className="session-actions">
                          <select
                            id="acc-preset-select"
                            value={selectedPresetId}
                            disabled={locked}
                            onChange={(event) => setSelectedPresetId(event.target.value)}
                          >
                            {accPresets.map((preset) => (
                              <option key={preset.id} value={preset.id}>
                                {preset.name}
                              </option>
                            ))}
                          </select>
                          <button
                            type="button"
                            className="button secondary"
                            disabled={locked}
                            onClick={() => {
                              const found = accPresets.find((p) => p.id === selectedPresetId);
                              if (!found) return;
                              setAccEnabled(found.enabled);
                              setAccMode(found.mode);
                              setAccEntries(found.entries);
                            }}
                          >
                            Nạp gói mẫu
                          </button>
                        </div>
                      </div>
                    )}
                    <div className="inspector-sub">
                      <span className="sub-label">Thêm / Sửa mục Lore &amp; Prompt</span>
                      <div className="session-actions">
                        <input
                          aria-label="Mã mục ACC"
                          placeholder="vd: note_01"
                          value={newEntryId}
                          disabled={locked}
                          onChange={(event) => setNewEntryId(event.target.value)}
                        />
                        <select
                          aria-label="Loại mục ACC"
                          value={newEntryKind}
                          disabled={locked}
                          onChange={(event) => {
                            const kind = event.target.value as AccEntry["kind"];
                            setNewEntryKind(kind);
                            if (kind === "instruction") setNewEntrySection("author_note");
                            if (kind === "knowledge") setNewEntrySection("world_lore");
                          }}
                        >
                          <option value="knowledge">Lorebook</option>
                          <option value="instruction">Author Note</option>
                          <option value="style">Style</option>
                          <option value="example">Example</option>
                          <option value="scene_context">Ngữ cảnh phòng</option>
                          <option value="character_context">Nhân vật</option>
                        </select>
                      </div>
                      <div className="session-actions">
                        <select
                          aria-label="Kiểu kích hoạt"
                          value={newEntryTriggerType}
                          disabled={locked}
                          onChange={(event) => {
                            setChangedEntryTrigger(true);
                            setNewEntryTriggerType(
                              event.target.value as
                                | "keyword"
                                | "always"
                                | "regex"
                                | "location"
                                | "entity"
                            );
                          }}
                        >
                          <option value="keyword">Từ khóa</option>
                          <option value="always">Luôn bật</option>
                          <option value="regex">Regex</option>
                          <option value="location">Vị trí phòng</option>
                          <option value="entity">Thực thể</option>
                        </select>
                        <select
                          aria-label="Mục đích chèn (Section)"
                          value={newEntrySection}
                          disabled={locked}
                          onChange={(event) => setNewEntrySection(event.target.value)}
                        >
                          <option value="world_lore">World Lore</option>
                          <option value="character">Character</option>
                          <option value="history">History</option>
                          <option value="examples">Examples</option>
                          <option value="author_note">Author Note</option>
                          <option value="style">Style</option>
                          <option value="instruction">Instruction</option>
                        </select>
                      </div>
                      {newEntryTriggerType !== "always" && (
                        <input
                          aria-label="Từ khóa kích hoạt"
                          placeholder={
                            newEntryTriggerType === "keyword"
                              ? "Từ khóa (trống = luôn bật)"
                              : newEntryTriggerType === "regex"
                                ? "Biểu thức regex (vd: (sinh nhật|quà))"
                                : newEntryTriggerType === "location"
                                  ? "Mã phòng (vd: living_room)"
                                  : "Mã thực thể (vd: bella)"
                          }
                          value={newEntryKeyword}
                          disabled={locked}
                          onChange={(event) => {
                            setChangedEntryTrigger(true);
                            setNewEntryKeyword(event.target.value);
                          }}
                        />
                      )}
                      <div className="session-actions">
                        <label className="helper">
                          <input
                            type="checkbox"
                            checked={newEntryTargetCog}
                            disabled={locked}
                            onChange={(e) => setNewEntryTargetCog(e.target.checked)}
                          />{" "}
                          Cognition
                        </label>
                        <label className="helper">
                          <input
                            type="checkbox"
                            checked={newEntryTargetExp}
                            disabled={locked}
                            onChange={(e) => setNewEntryTargetExp(e.target.checked)}
                          />{" "}
                          Expression
                        </label>
                        <label className="helper">
                          Ưu tiên
                          <input
                            aria-label="Độ ưu tiên ACC"
                            type="number"
                            min={1}
                            max={100}
                            value={newEntryPriority}
                            disabled={locked}
                            onChange={(e) => setNewEntryPriority(Number(e.target.value) || 70)}
                          />
                        </label>
                      </div>
                      {accMode === "expert" && (
                        <div className="session-actions">
                          <label className="helper">
                            Sticky
                            <input
                              aria-label="Số lượt giữ (Sticky)"
                              type="number"
                              min={0}
                              max={20}
                              value={newEntrySticky}
                              disabled={locked}
                              onChange={(e) => setNewEntrySticky(Number(e.target.value) || 0)}
                            />
                          </label>
                          <label className="helper">
                            Cooldown
                            <input
                              aria-label="Số lượt nghỉ (Cooldown)"
                              type="number"
                              min={0}
                              max={20}
                              value={newEntryCooldown}
                              disabled={locked}
                              onChange={(e) => setNewEntryCooldown(Number(e.target.value) || 0)}
                            />
                          </label>
                        </div>
                      )}
                      <textarea
                        aria-label="Nội dung mục ACC"
                        rows={2}
                        placeholder="Nhập dữ kiện hoặc gợi ý văn phong..."
                        value={newEntryContent}
                        disabled={locked}
                        onChange={(event) => setNewEntryContent(event.target.value)}
                      />
                      {accMode === "expert" && (
                        <div className="session-actions">
                          <label className="helper">
                            Budget Cog
                            <input
                              aria-label="Giới hạn token Cognition ACC"
                              type="number"
                              min={100}
                              max={2000}
                              value={accCogLimit}
                              disabled={locked}
                              onChange={(e) => setAccCogLimit(Number(e.target.value) || 1000)}
                            />
                          </label>
                          <label className="helper">
                            Budget Exp
                            <input
                              aria-label="Giới hạn token Expression ACC"
                              type="number"
                              min={100}
                              max={1600}
                              value={accExpLimit}
                              disabled={locked}
                              onChange={(e) => setAccExpLimit(Number(e.target.value) || 800)}
                            />
                          </label>
                        </div>
                      )}
                      <div className="session-actions">
                        <button
                          type="button"
                          className="button secondary"
                          disabled={locked || !newEntryId.trim() || !newEntryContent.trim()}
                          onClick={() => {
                            const previous = accEntries.find(
                              (entry) => entry.id === editingEntryId && entry.id === newEntryId.trim()
                            );
                            const val = newEntryKeyword.trim();
                            const targets: ("cognition" | "expression")[] = [
                              ...(newEntryTargetCog ? ["cognition" as const] : []),
                              ...(newEntryTargetExp ? ["expression" as const] : []),
                            ];
                            const activation: Record<string, unknown> =
                              newEntryTriggerType === "always" || !val
                                ? { type: "always" }
                                : newEntryTriggerType === "regex"
                                  ? { type: "regex", pattern: val }
                                  : newEntryTriggerType === "location"
                                    ? { type: "location", location_ids: [val] }
                                    : newEntryTriggerType === "entity"
                                      ? { type: "entity", entity_ids: [val] }
                                      : { type: "keyword", keywords: [val] };
                            const entry: AccEntry = {
                              ...previous,
                              id: newEntryId.trim(),
                              enabled: previous?.enabled ?? true,
                              kind: newEntryKind,
                              content: newEntryContent.trim(),
                              target_models: targets.length ? targets : ["cognition"],
                              access_policy: previous?.access_policy ?? "perception_or_known",
                              activation: previous && !changedEntryTrigger ? previous.activation : activation,
                              placement: { ...previous?.placement, section: newEntrySection, priority: newEntryPriority },
                              ...(accMode === "expert"
                                ? {
                                    lifetime: {
                                      ...previous?.lifetime,
                                      sticky_turns: newEntrySticky,
                                      cooldown_turns: newEntryCooldown,
                                    },
                                  }
                                : {}),
                            };
                            setAccEntries((prev) => [
                              ...prev.filter((e) => e.id !== entry.id),
                              entry,
                            ]);
                            setNewEntryId("");
                            setNewEntryKeyword("");
                            setNewEntryContent("");
                            setNewEntrySticky(0);
                            setNewEntryCooldown(0);
                            setEditingEntryId(null);
                            setChangedEntryTrigger(false);
                          }}
                        >
                          {editingEntryId ? "Cập nhật mục ACC" : "Thêm mục ACC"}
                        </button>
                        <button
                          type="button"
                          className="button primary"
                          disabled={locked}
                          onClick={() =>
                            onSaveAcc({
                              enabled: accEnabled,
                              mode: accMode,
                              entries: accEntries,
                              ...(accMode === "expert"
                                ? {
                                    limits: {
                                      cognition_optional_budget_tokens: accCogLimit,
                                      expression_optional_budget_tokens: accExpLimit,
                                    },
                                  }
                                : {}),
                            })
                          }
                        >
                          Lưu ACC
                        </button>
                      </div>
                    </div>
                    {accEntries.length > 0 && (
                      <div className="inspector-sub">
                        <span className="sub-label">Danh sách mục ({accEntries.length})</span>
                        <ul className="mini-list" role="list">
                          {accEntries.map((entry) => (
                            <li key={entry.id}>
                              <span>
                                <code>{entry.id}</code> ({entry.kind})
                                {!entry.enabled && <small> · tắt</small>}
                              </span>
                              <div className="session-actions">
                                <button
                                  type="button"
                                  className="text-button"
                                  disabled={locked}
                                  onClick={() =>
                                    setAccEntries((prev) =>
                                      prev.map((item) =>
                                        item.id === entry.id
                                          ? { ...item, enabled: !item.enabled }
                                          : item
                                      )
                                    )
                                  }
                                >
                                  {entry.enabled ? "Tắt" : "Bật"}
                                </button>
                                <button
                                  type="button"
                                  className="text-button"
                                  disabled={locked}
                                  onClick={() => {
                                    setEditingEntryId(entry.id);
                                    setChangedEntryTrigger(false);
                                    setNewEntryId(entry.id);
                                    setNewEntryKind(entry.kind);
                                    setNewEntryContent(entry.content);
                                    setNewEntrySection(entry.placement?.section ?? "world_lore");
                                    setNewEntryPriority(entry.placement?.priority ?? 70);
                                    setNewEntryTargetCog(entry.target_models.includes("cognition"));
                                    setNewEntryTargetExp(entry.target_models.includes("expression"));
                                    setNewEntrySticky(entry.lifetime?.sticky_turns ?? 0);
                                    setNewEntryCooldown(entry.lifetime?.cooldown_turns ?? 0);
                                    const act = entry.activation ?? {};
                                    if (act.type === "regex" && typeof act.pattern === "string") {
                                      setNewEntryTriggerType("regex");
                                      setNewEntryKeyword(act.pattern);
                                    } else if (Array.isArray(act.keywords) && act.keywords[0]) {
                                      setNewEntryTriggerType("keyword");
                                      setNewEntryKeyword(String(act.keywords[0]));
                                    } else if (act.type === "location" && Array.isArray(act.location_ids)) {
                                      setNewEntryTriggerType("location");
                                      setNewEntryKeyword(String(act.location_ids[0] ?? ""));
                                    } else if (act.type === "entity" && Array.isArray(act.entity_ids)) {
                                      setNewEntryTriggerType("entity");
                                      setNewEntryKeyword(String(act.entity_ids[0] ?? ""));
                                    } else {
                                      setNewEntryTriggerType("always");
                                      setNewEntryKeyword("");
                                    }
                                  }}
                                >
                                  Sửa
                                </button>
                                <button
                                  type="button"
                                  className="text-button"
                                  disabled={locked}
                                  onClick={() =>
                                    setAccEntries((prev) => prev.filter((item) => item.id !== entry.id))
                                  }
                                >
                                  Xóa
                                </button>
                              </div>
                            </li>
                          ))}
                        </ul>
                      </div>
                    )}
                    <div className="inspector-sub">
                      <label htmlFor="acc-preview-draft" className="field-label">
                        Kiểm tra Prompt Inspector (0 call)
                      </label>
                      <div className="session-actions">
                        <input
                          id="acc-preview-draft"
                          placeholder="Câu nháp tùy chọn để thử trigger..."
                          value={previewDraft}
                          onChange={(event) => setPreviewDraft(event.target.value)}
                        />
                        <button
                          type="button"
                          className="button secondary"
                          onClick={() => void onPreviewAcc(previewDraft)}
                        >
                          Xem trước ngữ cảnh (0 call)
                        </button>
                      </div>
                      {accPreview && (
                        <div className="stage-metric-card">
                          <div className="stage-metric-top">
                            <strong>Preview ACC (p{accPreview.profile_version})</strong>
                            <code>
                              cog ~{accPreview.cognition.tokens_est} tok · exp ~
                              {accPreview.expression.tokens_est} tok
                            </code>
                          </div>
                          <p className="helper">
                            Kích hoạt Cognition:{" "}
                            {accPreview.cognition.active_entry_ids.join(", ") || "không có"} ·
                            Expression:{" "}
                            {accPreview.expression.active_entry_ids.join(", ") || "không có"}
                          </p>
                          {(accPreview.cognition.trace.activated.length > 0 ||
                            accPreview.cognition.trace.rejected.length > 0) && (
                            <ul className="mini-list" role="list">
                              {accPreview.cognition.trace.activated.slice(0, 6).map((t, idx) => (
                                <li key={`act:${t.id}:${t.actor_id}:${idx}`}>
                                  <span>
                                    ✓ <code>{t.id}</code> → {t.actor_id} ({t.reason})
                                  </span>
                                  <span>{t.tokens_est ?? 0} tok</span>
                                </li>
                              ))}
                              {accPreview.cognition.trace.rejected.slice(0, 6).map((t, idx) => (
                                <li key={`rej:${t.id}:${t.actor_id}:${idx}`}>
                                  <span>
                                    ✕ <code>{t.id}</code> → {t.actor_id}: {t.reason}
                                  </span>
                                </li>
                              ))}
                            </ul>
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                </div>
              ) : (
                <div
                  id="inspector-panel-decision"
                  role="tabpanel"
                  aria-labelledby="inspector-tab-decision"
                  className="inspector-stack"
                >
                  {inspector.last_decision.length > 0 ? (
                    inspector.last_decision.map((item) => (
                      <article key={`${item.npc_id}:${item.intent}`} className="inspector-card">
                        <div className="inspector-card-head">
                          <strong>
                            {item.npc_id} · {item.intent} → {item.target_id}
                          </strong>
                          <span className={`tag ${item.selected ? "green" : "neutral"}`}>
                            {item.selected ? "Đã chọn" : "Bỏ qua"}
                          </span>
                        </div>
                        <p className="helper">
                          Utility {item.utility_score.toFixed(2)} · Arbiter{" "}
                          {item.speaker_score.toFixed(2)} ·{" "}
                          {item.is_preset ? "Kịch bản" : "Tự do"}
                        </p>
                        {!!item.evidence_ids?.length && (
                          <p className="helper">Bằng chứng <code>{item.evidence_ids.join(", ")}</code></p>
                        )}
                        {item.memory_ids.length > 0 && (
                          <p className="helper">
                            Ký ức truy xuất: <code>{item.memory_ids.join(", ")}</code>
                          </p>
                        )}
                        {item.reference_ids && item.reference_ids.length > 0 && (
                          <p className="helper">
                            Tham chiếu L7: <code>{item.reference_ids.join(", ")}</code>
                          </p>
                        )}
                        {Object.keys(item.applied_emotion_deltas).length > 0 && (
                          <p className="helper">
                            Biến thiên cảm xúc:{" "}
                            {Object.entries(item.applied_emotion_deltas)
                              .map(([k, v]) => `${metricLabels[k] ?? k} ${v >= 0 ? `+${v}` : v}`)
                              .join(", ")}
                          </p>
                        )}
                      </article>
                    ))
                  ) : (
                    <p className="helper">Chưa có dấu vết quyết định ở lượt gần nhất.</p>
                  )}
                  {inspector.last_metrics.lifecycle?.stages.length ? (
                    <div className="stage-metric-card">
                      <strong>Dấu vết vòng đời lượt</strong>
                      <ol className="mini-list trace-stage-list">
                        {inspector.last_metrics.lifecycle.stages.map((stage, index) => (
                          <li key={`${stage}:${index}`}><code>{stage}</code></li>
                        ))}
                      </ol>
                      <details>
                        <summary>Móc xử lý và kết quả hành động</summary>
                        <ul className="mini-list">
                          {inspector.last_metrics.lifecycle.hooks.map((hook, index) => (
                            <li key={`${hook.name}:${index}`}>
                              <code>{hook.name}</code> · {hook.stage}
                              {hook.action_id && ` · ${hook.action_id} ${hook.kind ?? ""}`}
                              {hook.outcome && ` · ${hook.outcome}`}
                            </li>
                          ))}
                        </ul>
                      </details>
                    </div>
                  ) : null}
                  {inspector.last_metrics.cognition && (
                    <StageMetricsRow label="Cognition" data={inspector.last_metrics.cognition} />
                  )}
                  {inspector.last_metrics.expression && (
                    <StageMetricsRow label="Expression" data={inspector.last_metrics.expression} />
                  )}
                  {inspector.last_metrics.budget && (
                    <div className="stage-metric-card">
                      <div className="stage-metric-top">
                        <strong>Budget</strong>
                        <code>
                          cog ~{inspector.last_metrics.budget.cognition_tokens_est ?? 0} tok · exp ~
                          {inspector.last_metrics.budget.expression_tokens_est ?? 0} tok
                        </code>
                      </div>
                      <p className="helper">
                        Tầng đã cắt: {inspector.last_metrics.budget.trimmed_layers ?? 0} · Tóm tắt
                        dài hạn: {inspector.memory_summaries ?? 0}
                      </p>
                    </div>
                  )}
                  {(inspector.last_knowledge?.knowledge_version || inspector.knowledge_status) && (
                    <div className="stage-metric-card">
                      <div className="stage-metric-top">
                        <strong>Tri thức nhận thức (L7)</strong>
                        <code>
                          v
                          {inspector.last_knowledge?.knowledge_version ??
                            inspector.knowledge_status?.knowledge_version ??
                            "—"}{" "}
                          ·{" "}
                          {inspector.last_knowledge?.policy_version ??
                            inspector.knowledge_status?.policy_version ??
                            "epistemic_and_agency_v1"}
                        </code>
                      </div>
                      <p className="helper">
                        Thể loại: {inspector.last_knowledge?.genre ?? inspector.genre ?? "slice_of_life"}{" "}
                        · ~
                        {inspector.last_knowledge?.reference_tokens_est ??
                          inspector.last_metrics.budget?.reference_tokens_est ??
                          0}{" "}
                        tok
                        {inspector.knowledge_status?.approved_count !== undefined &&
                          ` · ${inspector.knowledge_status.approved_count} bản ghi`}
                      </p>
                      {(inspector.last_knowledge?.retrieved_reference_ids?.length ?? 0) > 0 && (
                        <div className="pill-wrap">
                          {inspector.last_knowledge?.retrieved_reference_ids?.map((rid) => (
                            <span key={rid} className="tag neutral">
                              {rid}
                            </span>
                          ))}
                        </div>
                      )}
                      {inspector.last_knowledge?.appraisals &&
                        Object.keys(inspector.last_knowledge.appraisals).length > 0 && (
                          <ul className="mini-list" role="list">
                            {Object.entries(inspector.last_knowledge.appraisals).map(
                              ([actorId, app]) => (
                                <li key={actorId}>
                                  <span>
                                    Appraisal <strong>{actorId}</strong>: {app.status ?? "unknown"}
                                    {app.winner ? ` → ${app.winner}` : ""}
                                  </span>
                                  {typeof app.score === "number" && (
                                    <span>{app.score.toFixed(2)}</span>
                                  )}
                                </li>
                              )
                            )}
                          </ul>
                        )}
                    </div>
                  )}
                  {inspector.last_acc?.enabled && (
                    <div className="stage-metric-card">
                      <div className="stage-metric-top">
                        <strong>ACC (L8)</strong>
                        <code>
                          p{inspector.last_acc.profile_version ?? 1} · {inspector.last_acc.mode ?? "advanced"}
                        </code>
                      </div>
                      <p className="helper">
                        cog ~{inspector.last_acc.cognition_tokens_est ?? 0} tok · exp ~
                        {inspector.last_acc.expression_tokens_est ?? 0} tok · mục:{" "}
                        {(inspector.last_acc.active_entry_ids ?? []).join(", ") || "—"}
                      </p>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </div>
      </section>
    </aside>
  );
}

function branchLabel(label: string) {
  if (/^(main|root|original)$/i.test(label)) return "Nhánh gốc";
  if (/^Retry \d+$/i.test(label)) return `Lần thử ${label.split(" ")[1]}`;
  return label;
}

function BranchPicker({
  session,
  locked,
  onSwitch,
}: {
  session: Session;
  locked: boolean;
  onSwitch: (id: string) => void;
}) {
  return (
    <form
      className="branch-form"
      onSubmit={(event) => {
        event.preventDefault();
        const target = new FormData(event.currentTarget).get("branch");
        if (!locked && typeof target === "string" && target !== session.branch_id)
          onSwitch(target);
      }}
    >
      <label className="field-label" htmlFor="branch-select">
        Chọn nhánh
      </label>
      <select
        id="branch-select"
        name="branch"
        defaultValue={session.branch_id}
        disabled={locked || session.branches.length < 2}
      >
        {session.branches.map((branch) => (
          <option key={branch.id} value={branch.id}>
            {branchLabel(branch.label)} · v{branch.version}
            {branch.id === session.branch_id ? " (đang mở)" : ""}
          </option>
        ))}
      </select>
      {session.branches.length >= 2 ? (
        <>
          <button type="submit" className="button secondary" disabled={locked}>
            Mở nhánh đã chọn <ArrowRight size={15} aria-hidden="true" />
          </button>
          <ul className="branch-tree" aria-label="Cây nhánh câu chuyện" role="list">
            {session.branches.map((branch) => {
              let depth = 0;
              let cursor = branch.parent_branch_id;
              const seen = new Set<string>([branch.id]);
              while (cursor && !seen.has(cursor)) {
                seen.add(cursor);
                depth += 1;
                cursor = session.branches.find((b) => b.id === cursor)?.parent_branch_id ?? null;
              }
              return (
                <li
                  key={branch.id}
                  className={branch.id === session.branch_id ? "active" : undefined}
                  style={{ marginInlineStart: `${Math.min(depth, 3) * 12}px` }}
                >
                  <span>
                    {depth > 0 ? "↳ " : ""}
                    {branchLabel(branch.label)} (v{branch.version})
                  </span>
                  {branch.id !== session.branch_id && (
                    <button
                      type="button"
                      className="text-button"
                      disabled={locked}
                      onClick={() => onSwitch(branch.id)}
                    >
                      Chuyển
                    </button>
                  )}
                </li>
              );
            })}
          </ul>
        </>
      ) : (
        <p className="field-hint">Nhánh khác sẽ hiện sau khi thử lại thành công.</p>
      )}
    </form>
  );
}
