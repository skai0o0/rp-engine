import {
  ArrowDown,
  ArrowRight,
  ArrowUp,
  DoorClosed,
  DoorOpen,
  Eye,
  Footprints,
  Hand,
  Handshake,
  Hourglass,
  KeyRound,
  ListOrdered,
  LockKeyhole,
  MessageCircle,
  Mic,
  MicOff,
  PackageMinus,
  PackagePlus,
  Plus,
  Send,
  Sparkles,
  UserPlus,
  X,
} from "lucide-react";
import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from "react";
import type { Intent, Segment, Session, Volume } from "../lib/api";
import { examples, intentLabels } from "../lib/copy";

export type QueueItem = { id: string; segment: Segment; targetLabel?: string };
const actions: Record<Intent, typeof MessageCircle> = {
  say: MessageCircle,
  open: DoorOpen,
  close: DoorClosed,
  move: Footprints,
  emote: Hand,
  take: PackagePlus,
  drop: PackageMinus,
  use: KeyRound,
  interact: Handshake,
  thought: LockKeyhole,
  wait: Hourglass,
  invite: UserPlus,
  look: Eye,
};
const kinds = Object.keys(actions) as Intent[];
const sampleNames: Record<string, string> = {
  alice: "Alice",
  bella: "Bella",
  celine: "Celine",
  minh: "Minh",
  linh: "Linh",
  khanh: "Khánh",
  minh_thu: "Minh Thư",
  ngoc_anh: "Ngọc Ánh",
  truc_vy: "Trúc Vy",
  kitchen_door: "Cửa bếp",
  kitchen: "Nhà bếp",
  storage_door: "Cửa kho",
  storage_key: "Chìa khóa kho",
  kitchen_key: "Chìa khóa bếp",
};
const needsTarget = (kind: Intent) =>
  kind === "open" ||
  kind === "close" ||
  kind === "move" ||
  kind === "invite" ||
  kind === "take" ||
  kind === "drop" ||
  kind === "use" ||
  kind === "interact";

function getTargets(session: Session | null, kind: Intent) {
  if (!session) return [];
  if (kind === "move") return session.scene.exits.map((exit) => ({ id: exit.id, label: exit.label }));
  if (kind === "open" || kind === "close")
    return session.scene.exits.flatMap((exit) =>
      exit.door_id ? [{ id: exit.door_id, label: sampleNames[exit.door_id] ?? `Cửa ${exit.label}` }] : []
    );
  if (kind === "take")
    return (session.room_items ?? []).map((item) => ({ id: item.id, label: item.name }));
  if (kind === "drop" || kind === "use")
    return (session.inventory ?? []).map((item) => ({ id: item.id, label: item.name }));
  if (kind === "say" || kind === "emote" || kind === "invite" || kind === "interact")
    return session.scene.nearby.map((actor) => ({ id: actor.id, label: actor.name }));
  return [];
}

export function Composer({
  session,
  queue,
  onQueue,
  onSend,
  onSendFreeText,
  clearFreeSignal,
  insertTokenSignal,
  disabled,
}: {
  session: Session | null;
  queue: QueueItem[];
  onQueue: (next: QueueItem[]) => void;
  onSend: () => void;
  onSendFreeText: (rawText: string, defaultTarget?: string) => void;
  clearFreeSignal: number;
  insertTokenSignal?: { id: number; token: string } | null;
  disabled: boolean;
}) {
  const [mode, setMode] = useState<"free" | "structured">("free");
  const [kind, setKind] = useState<Intent>("say");
  const [target, setTarget] = useState("");
  const [volume, setVolume] = useState<Volume>("normal");
  const [text, setText] = useState("");
  const [manual, setManual] = useState(false);
  const [problem, setProblem] = useState("");
  const [announcement, setAnnouncement] = useState("");
  const [sample, setSample] = useState("");
  const [freeText, setFreeText] = useState("");
  const [freeTarget, setFreeTarget] = useState("");
  const [speechSupported, setSpeechSupported] = useState(false);
  const [listening, setListening] = useState(false);

  const recognitionRef = useRef<{ stop: () => void; abort: () => void } | null>(null);
  const addButton = useRef<HTMLButtonElement>(null);
  const targetField = useRef<HTMLSelectElement>(null);
  const manualField = useRef<HTMLInputElement>(null);
  const textField = useRef<HTMLTextAreaElement>(null);
  const freeField = useRef<HTMLTextAreaElement>(null);
  const removeButtons = useRef(new Map<string, HTMLButtonElement>());

  const targetAllowed = needsTarget(kind) || kind === "say" || kind === "emote";
  const textAllowed = kind === "say" || kind === "emote" || kind === "thought" || kind === "interact";
  const presets = session ? (examples[session.scenario] ?? []) : [];
  const targets = getTargets(session, kind);
  const canAdd = !disabled && queue.length < 12;
  const hasPublicIntent = queue.some((item) => item.segment.kind !== "thought");
  const thoughtCount = (freeText.match(/\([^()]*\)/g) ?? []).length;
  const hasPublicFreeText = freeText.replace(/\([^()]*\)/g, "").trim().length > 0;

  useEffect(() => {
    if (clearFreeSignal > 0) {
      setFreeText("");
      if (freeField.current) freeField.current.style.height = "auto";
    }
  }, [clearFreeSignal]);

  // Auto-resize free-text textarea smoothly up to 160px
  useEffect(() => {
    const el = freeField.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(160, Math.max(48, el.scrollHeight))}px`;
  }, [freeText, mode]);

  function insertIntoFreeText(snippet: string, wrapPair?: [string, string]) {
    setMode("free");
    const el = freeField.current;
    if (!el) {
      setFreeText((prev) => {
        if (wrapPair) return `${prev}${prev && !prev.endsWith(" ") ? " " : ""}${wrapPair[0]}${wrapPair[1]}`;
        return `${prev}${prev && !prev.endsWith(" ") ? " " : ""}${snippet}`;
      });
      return;
    }
    const start = el.selectionStart ?? freeText.length;
    const end = el.selectionEnd ?? freeText.length;
    const selected = freeText.slice(start, end);
    let inserted = snippet;
    let cursorPos = start + inserted.length;
    if (wrapPair) {
      inserted = selected ? `${wrapPair[0]}${selected}${wrapPair[1]}` : `${wrapPair[0]}${wrapPair[1]}`;
      cursorPos = selected ? start + inserted.length : start + wrapPair[0].length;
    } else if (start > 0 && !/\s/.test(freeText[start - 1])) {
      inserted = ` ${snippet}`;
      cursorPos = start + inserted.length;
    }
    const nextValue = `${freeText.slice(0, start)}${inserted}${freeText.slice(end)}`;
    setFreeText(nextValue);
    requestAnimationFrame(() => {
      if (!freeField.current) return;
      freeField.current.focus();
      freeField.current.setSelectionRange(cursorPos, cursorPos);
    });
  }

  useEffect(() => {
    if (!insertTokenSignal?.id || !insertTokenSignal.token) return;
    insertIntoFreeText(insertTokenSignal.token);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [insertTokenSignal?.id]);

  useEffect(() => {
    const win = window as unknown as {
      SpeechRecognition?: unknown;
      webkitSpeechRecognition?: unknown;
    };
    setSpeechSupported(Boolean(win.SpeechRecognition || win.webkitSpeechRecognition));
    return () => {
      try {
        recognitionRef.current?.abort();
      } catch {
        /* Ignore speech recognition cleanup failures. */
      }
      recognitionRef.current = null;
    };
  }, []);

  function toggleVoiceInput() {
    if (!speechSupported || disabled) return;
    if (listening) {
      try {
        recognitionRef.current?.stop();
      } catch {
        /* Ignore stop failures. */
      }
      setListening(false);
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        continuous: boolean;
        onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
        onerror: (() => void) | null;
        onend: (() => void) | null;
        start: () => void;
        stop: () => void;
        abort: () => void;
      };
      webkitSpeechRecognition?: new () => {
        lang: string;
        interimResults: boolean;
        continuous: boolean;
        onresult: ((ev: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
        onerror: (() => void) | null;
        onend: (() => void) | null;
        start: () => void;
        stop: () => void;
        abort: () => void;
      };
    };
    const Ctor = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!Ctor) return;
    try {
      const rec = new Ctor();
      rec.lang = "vi-VN";
      rec.interimResults = false;
      rec.continuous = false;
      rec.onresult = (ev) => {
        const lastIdx = ev.results.length - 1;
        const transcript = lastIdx >= 0 ? ev.results[lastIdx]?.[0]?.transcript?.trim() : "";
        if (transcript) {
          setFreeText((prev) => (prev.trim() ? `${prev.trim()} "${transcript}"` : `"${transcript}"`));
        }
      };
      rec.onerror = () => setListening(false);
      rec.onend = () => setListening(false);
      recognitionRef.current = rec;
      rec.start();
      setListening(true);
    } catch {
      setListening(false);
    }
  }

  function handleFreeKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      if (!disabled && hasPublicFreeText) {
        onSendFreeText(freeText, freeTarget || undefined);
      }
    }
  }

  function add(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!canAdd || !session) return;
    const chosen = target.trim();
    const line = text.trim();
    if (targetAllowed && !chosen && needsTarget(kind)) {
      setProblem("Chọn đối tượng hoặc nhập ID để thêm hành động.");
      (manual ? manualField.current : targetField.current)?.focus();
      return;
    }
    if (targetAllowed && chosen && !/^[a-zA-Z0-9_.:-]{1,80}$/.test(chosen)) {
      setProblem("ID chỉ gồm chữ không dấu, số và các dấu _ . : -.");
      (manual ? manualField.current : targetField.current)?.focus();
      return;
    }
    if (textAllowed && !line) {
      setProblem(
        kind === "thought"
          ? "Nhập suy nghĩ trước khi thêm."
          : kind === "emote"
            ? "Nhập cử chỉ trước khi thêm."
            : kind === "interact"
              ? "Nhập mô tả tương tác với nhân vật."
              : "Nhập lời nói trước khi thêm."
      );
      textField.current?.focus();
      return;
    }
    const segment: Segment = {
      kind,
      ...(targetAllowed && chosen ? { target: chosen } : {}),
      ...(kind === "say" && volume !== "normal" ? { volume } : {}),
      ...(textAllowed ? { text: line } : {}),
    };
    onQueue([
      ...queue,
      {
        id: crypto.randomUUID(),
        segment,
        targetLabel: chosen ? targets.find((item) => item.id === chosen)?.label : undefined,
      },
    ]);
    setAnnouncement(
      `Đã thêm ${intentLabels[kind].toLocaleLowerCase("vi")} ở vị trí ${queue.length + 1}.`
    );
    setText("");
    setVolume("normal");
    setProblem("");
  }

  function remove(index: number) {
    const next = queue.filter((_, position) => position !== index);
    const nextFocus = next[index] ?? next[index - 1];
    setAnnouncement(`Đã xóa hành động ở vị trí ${index + 1}.`);
    onQueue(next);
    if (nextFocus) removeButtons.current.get(nextFocus.id)?.focus();
    else addButton.current?.focus();
  }

  function reorder(index: number, direction: number) {
    const next = [...queue];
    const destination = index + direction;
    [next[index], next[destination]] = [next[destination], next[index]];
    onQueue(next);
    setAnnouncement(
      `Đã chuyển ${intentLabels[queue[index].segment.kind].toLocaleLowerCase("vi")} đến vị trí ${destination + 1}.`
    );
    if (destination === 0 || destination === queue.length - 1)
      removeButtons.current.get(queue[index].id)?.focus();
  }

  function loadSample() {
    const preset = presets[Number(sample)];
    if (sample === "" || disabled || !preset || queue.length) return;
    onQueue(
      preset.segments.map((segment) => ({
        id: crypto.randomUUID(),
        segment,
        targetLabel: segment.target ? sampleNames[segment.target] : undefined,
      }))
    );
    setSample("");
    setAnnouncement(`Đã nạp mẫu gồm ${preset.segments.length} hành động.`);
  }

  return (
    <section
      id="composer"
      className={`composer${mode === "structured" ? " is-structured" : ""}`}
      aria-labelledby="composer-title"
    >
      <div className="chat-column composer-shell">
        <header className="composer-bar composer-head">
          <div className="panel-heading">
            <ListOrdered className="section-icon" size={18} aria-hidden="true" />
            <h2 id="composer-title" tabIndex={-1}>
              Soạn lượt
            </h2>
          </div>
          <div
            className="mode-tabs"
            role="tablist"
            aria-label="Chế độ nhập liệu"
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft" || e.key === "ArrowRight") {
                e.preventDefault();
                setMode((m) => (m === "free" ? "structured" : "free"));
              }
            }}
          >
            <button
              id="composer-tab-free"
              type="button"
              role="tab"
              aria-controls={mode === "free" ? "composer-panel-free" : undefined}
              aria-selected={mode === "free"}
              className={`tab-pill${mode === "free" ? " active" : ""}`}
              onClick={() => setMode("free")}
            >
              Nhập tự do
            </button>
            <button
              id="composer-tab-structured"
              type="button"
              role="tab"
              aria-controls={mode === "structured" ? "composer-panel-structured" : undefined}
              aria-selected={mode === "structured"}
              className={`tab-pill${mode === "structured" ? " active" : ""}`}
              onClick={() => setMode("structured")}
            >
              Có cấu trúc
            </button>
          </div>
        </header>

        {mode === "free" ? (
          <form
            id="composer-panel-free"
            role="tabpanel"
            aria-labelledby="composer-tab-free"
            className="composer-free-form"
            onSubmit={(event) => {
              event.preventDefault();
              if (!disabled && hasPublicFreeText) onSendFreeText(freeText, freeTarget || undefined);
            }}
          >
            <div className="syntax-chip-bar" role="group" aria-label="Chèn nhanh cú pháp nhập vai">
              <button
                type="button"
                className="suggested-chip"
                disabled={disabled}
                onClick={() => insertIntoFreeText("", ["*", "*"])}
              >
                *Hành động*
              </button>
              <button
                type="button"
                className="suggested-chip"
                disabled={disabled}
                onClick={() => insertIntoFreeText("", ["(", ")"])}
              >
                (Suy nghĩ)
              </button>
              {(session?.scene.nearby ?? []).map((actor) => (
                <button
                  key={actor.id}
                  type="button"
                  className="suggested-chip desktop-npc-chip"
                  disabled={disabled}
                  onClick={() => insertIntoFreeText(`@${actor.name} `)}
                >
                  @{actor.name}
                </button>
              ))}
            </div>

            <div className="free-input-row">
              <label htmlFor="free-text" className="sr-only">
                Nội dung tự do
              </label>
              <textarea
                id="free-text"
                ref={freeField}
                value={freeText}
                disabled={disabled}
                onChange={(event) => setFreeText(event.target.value)}
                onKeyDown={handleFreeKeyDown}
                rows={1}
                maxLength={1600}
                placeholder='Nhập lời nói hoặc *cử chỉ*… (Enter gửi, Shift+Enter xuống dòng)'
              />
            </div>

            {thoughtCount > 0 && (
              <p className="field-hint">
                <LockKeyhole size={13} aria-hidden="true" /> Phát hiện {thoughtCount} suy nghĩ trong
                ngoặc đơn — được giữ riêng tư và lọc trước khi gửi tới nhân vật.
              </p>
            )}
            {freeText.trim().length > 0 && !hasPublicFreeText && (
              <p className="inline-error" role="alert">
                Thêm ít nhất một hành động hoặc lời nói ngoài suy nghĩ riêng để gửi lượt.
              </p>
            )}

            <div className="composer-footer free-footer">
              <div className="free-meta-controls">
                <label htmlFor="free-target" className="sr-only">
                  Hướng tới
                </label>
                <select
                  id="free-target"
                  className="free-target-select"
                  value={freeTarget}
                  disabled={disabled}
                  onChange={(event) => setFreeTarget(event.target.value)}
                >
                  <option value="">Tự động theo câu nói</option>
                  {(session?.scene.nearby ?? []).map((actor) => (
                    <option key={actor.id} value={actor.id}>
                      Hướng tới: {actor.name}
                    </option>
                  ))}
                </select>
                {speechSupported && (
                  <button
                    type="button"
                    className="icon-button"
                    disabled={disabled}
                    aria-label={listening ? "Dừng ghi âm" : "Nhập bằng giọng nói"}
                    title={listening ? "Dừng ghi âm" : "Nhập bằng giọng nói"}
                    onClick={toggleVoiceInput}
                  >
                    {listening ? (
                      <MicOff size={17} aria-hidden="true" />
                    ) : (
                      <Mic size={17} aria-hidden="true" />
                    )}
                  </button>
                )}
                <span className="char-counter" aria-hidden="true">
                  {freeText.length}/1600
                </span>
              </div>
              <button
                type="submit"
                className="button primary send-button"
                disabled={disabled || !hasPublicFreeText}
              >
                <Send size={16} aria-hidden="true" /> Gửi lượt
              </button>
            </div>
          </form>
        ) : (
          <div
            id="composer-panel-structured"
            role="tabpanel"
            aria-labelledby="composer-tab-structured"
            className="composer-structured-body"
          >
            <p className="helper">
              Xếp hành động theo thứ tự bạn muốn thực hiện, rồi gửi cả lượt (
              {queue.length.toString().padStart(2, "0")} hành động).
            </p>
            <form noValidate onSubmit={add}>
              <fieldset disabled={!canAdd}>
                <legend className="field-label">Loại hành động</legend>
                <div className="intent-picker">
                  {kinds.map((item) => {
                    const Icon = actions[item];
                    return (
                      <button
                        className="intent-button"
                        type="button"
                        aria-pressed={kind === item}
                        key={item}
                        onClick={() => {
                          if (kind !== item) {
                            setKind(item);
                            setTarget("");
                            setVolume("normal");
                            setText("");
                            setManual(false);
                            setProblem("");
                          }
                        }}
                      >
                        <Icon size={16} aria-hidden="true" />
                        {intentLabels[item]}
                      </button>
                    );
                  })}
                </div>
                {targetAllowed && (
                  <div className="form-field">
                    <div className="field-top">
                      <label htmlFor="intent-target" className="field-label">
                        {kind === "open" || kind === "close"
                          ? "Cửa"
                          : kind === "move"
                            ? "Nơi đến"
                            : kind === "take" || kind === "drop" || kind === "use"
                              ? "Vật phẩm"
                              : "Nhân vật"}
                        {(kind === "say" || kind === "emote") && <small>Không bắt buộc</small>}
                      </label>
                      <button
                        className="text-button"
                        type="button"
                        onClick={() => {
                          setManual(!manual);
                          setTarget("");
                          setProblem("");
                        }}
                      >
                        {manual ? "Chọn trong cảnh" : "Nhập ID"}
                      </button>
                    </div>
                    {manual ? (
                      <input
                        id="intent-target"
                        ref={manualField}
                        value={target}
                        onChange={(event) => {
                          setTarget(event.target.value);
                          setProblem("");
                        }}
                        maxLength={80}
                        required={needsTarget(kind)}
                        autoComplete="off"
                        spellCheck={false}
                        aria-describedby="intent-hint"
                      />
                    ) : (
                      <select
                        id="intent-target"
                        ref={targetField}
                        value={target}
                        onChange={(event) => {
                          setTarget(event.target.value);
                          setProblem("");
                        }}
                        required={needsTarget(kind)}
                        aria-describedby="intent-hint"
                      >
                        <option value="">
                          {needsTarget(kind)
                            ? targets.length
                              ? "Chọn đối tượng"
                              : "Không có đối tượng trong cảnh"
                            : kind === "emote"
                              ? "Thực hiện chung trong cảnh"
                              : "Nói với mọi người trong cảnh"}
                        </option>
                        {targets.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.label}
                          </option>
                        ))}
                      </select>
                    )}
                    <p id="intent-hint" className="field-hint">
                      {manual
                        ? "Dùng ID nếu đối tượng chỉ xuất hiện sau một hành động đã xếp trước."
                        : "Danh sách lấy từ cảnh đã ghi nhận gần nhất."}
                    </p>
                  </div>
                )}
                {kind === "say" && (
                  <div className="form-field">
                    <label htmlFor="intent-volume" className="field-label">
                      Âm lượng
                    </label>
                    <select
                      id="intent-volume"
                      value={volume}
                      onChange={(event) => setVolume(event.target.value as Volume)}
                    >
                      <option value="normal">Bình thường</option>
                      <option value="whisper">Thì thầm</option>
                      <option value="shout">Gọi lớn</option>
                    </select>
                  </div>
                )}
                {textAllowed && (
                  <div className="form-field">
                    <label htmlFor="intent-text" className="field-label">
                      {kind === "thought"
                        ? "Suy nghĩ riêng"
                        : kind === "emote"
                          ? "Cử chỉ"
                          : kind === "interact"
                            ? "Hành động tương tác"
                            : "Lời nói"}
                    </label>
                    <textarea
                      id="intent-text"
                      ref={textField}
                      value={text}
                      onChange={(event) => {
                        setText(event.target.value);
                        setProblem("");
                      }}
                      rows={2}
                      maxLength={1600}
                      required
                      placeholder={
                        kind === "thought"
                          ? "Nhập điều nhân vật chỉ nghĩ trong đầu…"
                          : kind === "emote"
                            ? "Mô tả cử chỉ hoặc hành động bề mặt…"
                            : kind === "interact"
                              ? "Ví dụ: Tôi nắm lấy tay Bella…"
                              : "Nhân vật của bạn sẽ nói gì?"
                      }
                      aria-describedby={kind === "thought" ? "thought-hint" : undefined}
                    />
                    {kind === "thought" && (
                      <p id="thought-hint" className="field-hint">
                        <LockKeyhole size={13} aria-hidden="true" /> Không phải lời thoại; không hiện
                        ra công khai.
                      </p>
                    )}
                  </div>
                )}
                {problem && (
                  <p className="inline-error" role="alert">
                    {problem}
                  </p>
                )}
                <button className="button secondary add-button" type="submit" ref={addButton}>
                  <Plus size={17} aria-hidden="true" /> Thêm vào hàng đợi
                </button>
                {queue.length === 12 && (
                  <p className="field-hint">Mỗi lượt tối đa 12 hành động.</p>
                )}
              </fieldset>
            </form>

            <div className="queue">
              <div className="field-label queue-heading">Hàng đợi theo thứ tự</div>
              {queue.length ? (
                <ol className="queue-list" role="list">
                  {queue.map(({ id, segment, targetLabel }, index) => {
                    const Icon = actions[segment.kind];
                    return (
                      <li key={id} className="queue-row">
                        <span className="queue-index" aria-hidden="true">
                          {String(index + 1).padStart(2, "0")}
                        </span>
                        <div className="queue-content">
                          <span className="queue-intent">
                            <Icon size={15} aria-hidden="true" /> {intentLabels[segment.kind]}
                            {segment.target && (
                              <>
                                <ArrowRight size={13} aria-hidden="true" />
                                {targetLabel ?? segment.target}
                              </>
                            )}
                            {segment.volume && segment.volume !== "normal" && (
                              <small>
                                {" "}
                                ({segment.volume === "whisper" ? "thì thầm" : "gọi lớn"})
                              </small>
                            )}
                          </span>
                          {segment.text && <p>{segment.text}</p>}
                        </div>
                        <div className="queue-controls">
                          <button
                            type="button"
                            className="icon-button"
                            disabled={disabled || index === 0}
                            aria-label={`Đưa hành động ${index + 1} lên`}
                            onClick={() => reorder(index, -1)}
                          >
                            <ArrowUp size={17} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            className="icon-button"
                            disabled={disabled || index === queue.length - 1}
                            aria-label={`Đưa hành động ${index + 1} xuống`}
                            onClick={() => reorder(index, 1)}
                          >
                            <ArrowDown size={17} aria-hidden="true" />
                          </button>
                          <button
                            type="button"
                            className="icon-button danger-button"
                            disabled={disabled}
                            aria-label={`Xóa hành động ${index + 1}`}
                            ref={(node) => {
                              if (node) removeButtons.current.set(id, node);
                              else removeButtons.current.delete(id);
                            }}
                            onClick={() => remove(index)}
                          >
                            <X size={17} aria-hidden="true" />
                          </button>
                        </div>
                      </li>
                    );
                  })}
                </ol>
              ) : (
                <p className="queue-empty">Chưa có hành động nào trong lượt này.</p>
              )}
              {queue.length > 0 && !hasPublicIntent && (
                <p className="field-hint">Thêm một hành động ngoài suy nghĩ riêng để gửi lượt.</p>
              )}
              <p className="sr-only" role="status">
                {announcement}
              </p>
            </div>

            <div className="composer-footer">
              {presets.length > 0 ? (
                <div className="preset">
                  <label htmlFor="demo-preset" className="sr-only">
                    Lượt mẫu
                  </label>
                  <select
                    id="demo-preset"
                    value={sample}
                    disabled={disabled || queue.length > 0}
                    onChange={(event) => setSample(event.target.value)}
                  >
                    <option value="">Chọn lượt mẫu</option>
                    {presets.map((preset, index) => (
                      <option key={preset.label} value={index}>
                        {preset.label}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="button secondary sample-button"
                    disabled={disabled || sample === "" || queue.length > 0}
                    onClick={loadSample}
                  >
                    <Sparkles size={15} aria-hidden="true" /> Nạp mẫu
                  </button>
                </div>
              ) : (
                <p className="helper">Mở một phiên hoặc chọn Nhập tự do để bắt đầu.</p>
              )}
              <button
                type="button"
                className="button primary send-button"
                disabled={disabled || !hasPublicIntent}
                onClick={onSend}
              >
                <Send size={16} aria-hidden="true" /> Gửi lượt
              </button>
            </div>
          </div>
        )}
      </div>
    </section>
  );
}
