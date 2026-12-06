import {
  ArrowRight,
  BookOpen,
  Check,
  MapPin,
  Play,
  Radio,
  ShieldCheck,
  TriangleAlert,
  Volume2,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode, type UIEvent } from "react";
import type {
  Branch,
  Generation,
  PresentationMode,
  PresentationView,
  RetryMode,
  Session,
  VisibilityScope,
} from "../lib/api";
import { stageCopy, stageIndex, stages } from "../lib/copy";
import { CharacterPortrait } from "./world-views";

export const failureLabels: Record<string, string> = {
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
  inspectorScope,
  ttsEnabled,
  generation,
  tracking,
  polling,
  locked,
  currentScenarioLabel,
  headerAddon,
  footerAddon,
  onQuickStart,
  onRetry,
  onEditTurn,
  onCancel,
  cancelDisabled,
  onSwitchBranch,
}: {
  session: Session | null;
  presentationMode: PresentationMode;
  presentation: PresentationView | null;
  inspectorScope: VisibilityScope;
  ttsEnabled: boolean;
  generation: Generation | null;
  tracking: boolean;
  polling: boolean;
  locked: boolean;
  currentScenarioLabel?: string;
  headerAddon?: ReactNode;
  footerAddon?: ReactNode;
  onQuickStart?: () => void;
  onRetry: (genId?: string, mode?: RetryMode, recompileAcc?: boolean) => void;
  onEditTurn: (genId: string, rawText: string, recompileAcc?: boolean) => void;
  onCancel: () => void;
  cancelDisabled: boolean;
  onSwitchBranch: (branchId: string) => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const isPlayerScope = inspectorScope === "player";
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
  const scopeKey = `${session?.id}:${session?.branch_id}`;
  const lastScope = useRef(scopeKey);

  useEffect(() => {
    setHistoryGenId(retryableHistory[0]?.id ?? "");
  }, [scopeKey, retryableHistory.length]);

  function onScroll(event: UIEvent<HTMLDivElement>) {
    const target = event.currentTarget;
    atEnd.current = target.scrollHeight - target.scrollTop - target.clientHeight < 65;
  }

  useEffect(() => {
    const changed = lastScope.current !== scopeKey;
    lastScope.current = scopeKey;
    if (viewport.current && (changed || atEnd.current)) {
      viewport.current.scrollTop = viewport.current.scrollHeight;
    }
  }, [messages.length, scopeKey, generation?.status, generation?.stage]);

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
  const activeHistory =
    retryableHistory.find((item) => item.id === historyGenId) ?? retryableHistory[0];
  const activeHistoryId = activeHistory?.id ?? "";
  const activeRetryMode =
    retryMode === "expression" && !activeHistory?.can_retry ? "full" : retryMode;

  return (
    <section className="chat-feed" aria-labelledby="timeline-title">
      <header className="chat-feed-header">
        <div className="chat-feed-heading">
          <BookOpen className="section-icon" size={18} aria-hidden="true" />
          <h2 id="timeline-title">Nhật ký câu chuyện</h2>
          {session && (
            <span className="chat-scene-pill">
              {session.scene.location} · {session.scene.clock}
            </span>
          )}
        </div>
        <span className="tag neutral">{messages.length.toString().padStart(2, "0")} mục</span>
      </header>

      <div
        ref={viewport}
        className="timeline-scroll"
        onScroll={onScroll}
        tabIndex={messages.length ? 0 : undefined}
      >
        <div className="chat-column">
          {presentationMode === "story" && session && (
            <div className="story-chapter" aria-label="Tiêu đề chương truyện">
              <span className="story-chapter-num">
                CHƯƠNG {presentation?.chapter.number ?? 1}
              </span>
              <span className="story-chapter-title">
                {presentation?.chapter.title ?? currentScenarioLabel ?? session.scenario} ·{" "}
                {session.scene.location} · {session.scene.clock}
              </span>
            </div>
          )}
          {headerAddon}
          <div role="group" aria-label="Nhật ký đã ghi nhận">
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
                    key={`${scopeKey}:${index}`}
                    className={`${narrative ? "message narrative" : "message"}${
                      own ? " own" : ""
                    }${index === latestNpcIdx ? " latest-npc" : ""}`}
                  >
                    {narrative ? (
                      <span className="event-icon" aria-hidden="true">
                        <MapPin size={15} />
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
                            className="icon-button tts-button"
                            aria-label={`Đọc thoại ${speaker}`}
                            onClick={() => speakVi(message.text)}
                          >
                            <Volume2 size={16} aria-hidden="true" />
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
              <h3>{session ? "Câu chuyện chưa có lời thoại" : "Sẵn sàng nhập vai"}</h3>
              <p>
                {session
                  ? "Viết lời nói hoặc *hành động* tự do ở khung bên dưới để bắt đầu lượt đầu tiên."
                  : "Chọn kịch bản ở thanh điều hướng bên trái hoặc bấm nút bên dưới để mở phiên ngay."}
              </p>
              {session ? (
                <a className="inline-link" href="#composer-title">
                  Soạn lượt đầu <ArrowRight size={15} aria-hidden="true" />
                </a>
              ) : (
                onQuickStart && (
                  <button
                    type="button"
                    className="button primary"
                    disabled={locked}
                    onClick={onQuickStart}
                  >
                    <Play size={16} aria-hidden="true" /> Mở phiên ngay
                  </button>
                )
              )}
            </div>
          )}
          </div>

          {footerAddon}

          <div className="timeline-status turn-actions-bar">
            <div className="timeline-status-inner">
              <p className="status-line" role="status">
                {tracking ? (
                  <>
                    <Radio
                      className={working ? "pulse-icon" : undefined}
                      size={17}
                      aria-hidden="true"
                    />
                    <span>
                      {working && generation
                        ? stageCopy(generation)
                        : "Đang đồng bộ nhật ký và cảnh…"}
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
                <div className="field-top stage-progress-bar">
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
                    <button
                      type="button"
                      className="button secondary"
                      onClick={() => onRetry(undefined, latestRetryMode, recompileAcc)}
                      disabled={locked}
                    >
                      {latestRetryMode === "full"
                        ? "Thử lại toàn bộ lượt"
                        : error
                          ? "Thử lại lượt"
                          : "Viết phản hồi khác"}
                    </button>
                  )}

                  {swipeSiblings.length >= 2 && swipeIdx >= 0 && (
                    <div className="swipe-bar" role="group" aria-label="Chuyển biến thể phản hồi">
                      <button
                        type="button"
                        className="button secondary icon-button"
                        disabled={locked}
                        aria-label="Phản hồi trước"
                        onClick={() =>
                          onSwitchBranch(
                            swipeSiblings[
                              (swipeIdx - 1 + swipeSiblings.length) % swipeSiblings.length
                            ].id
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
                        className="button secondary icon-button"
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
                      {!isPlayerScope ? (
                        <>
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
                            <option value="expression" disabled={!activeHistory?.can_retry}>
                              Viết lại (S2)
                            </option>
                            <option value="decision">Quyết định (S1)</option>
                            <option value="full">Toàn lượt (S0)</option>
                          </select>
                          <label htmlFor="retry-recompile-acc" className="checkbox-chip">
                            <input
                              id="retry-recompile-acc"
                              type="checkbox"
                              checked={recompileAcc}
                              disabled={locked}
                              onChange={(event) => setRecompileAcc(event.target.checked)}
                            />
                            <span>Biên dịch lại ACC</span>
                          </label>
                          <button
                            type="button"
                            className="button secondary"
                            disabled={locked}
                            onClick={() => onRetry(activeHistoryId, activeRetryMode, recompileAcc)}
                          >
                            Thử lại lượt đã chọn
                          </button>
                        </>
                      ) : (
                        <>
                          <label htmlFor="retry-history-select" className="sr-only">
                            Chọn lượt
                          </label>
                          <select
                            id="retry-history-select"
                            value={activeHistoryId}
                            disabled={locked}
                            onChange={(event) => setHistoryGenId(event.target.value)}
                          >
                            {retryableHistory.map((item) => (
                              <option key={item.id} value={item.id}>
                                Lượt {item.version}
                              </option>
                            ))}
                          </select>
                        </>
                      )}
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
                    <div className="inspector-sub edit-turn-box">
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
                            onEditTurn(
                              activeHistoryId,
                              editDraft,
                              isPlayerScope ? false : recompileAcc
                            );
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
          </div>
        </div>
      </div>
    </section>
  );
}
