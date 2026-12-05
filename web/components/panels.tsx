import { Activity, ArrowRight, BookOpen, Check, Clock3, DoorClosed, GitBranch, MapPin, Radio, ShieldCheck, TriangleAlert, UsersRound } from "lucide-react";
import { useEffect, useRef, type UIEvent } from "react";
import type { DoorExit, Generation, Session } from "../lib/api";
import { stageCopy, stageIndex, stages } from "../lib/copy";

const failureLabels: Record<string, string> = {
  timeout: "Lượt xử lý quá thời gian cho phép.",
  interrupted: "Lượt xử lý bị gián đoạn.",
  invalid_intent: "Không thể thực hiện hành động theo thứ tự đã gửi.",
  invalid_expression: "Phản hồi không qua kiểm tra.",
  writer_plan_mismatch: "Phản hồi không khớp với kế hoạch của lượt.",
  invalid_cognition: "Kết quả phân tích không qua kiểm tra.",
  intent_reversal: "Phản hồi đảo ngược ý định đã khóa trong kế hoạch.",
  retry_unavailable: "Không thể thử lại lượt này vì chưa có kế hoạch lưu sẵn.",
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

function Avatar({ speaker, id }: { speaker: string; id: string }) {
  const tone = id === "alice" ? "mint" : id === "bella" ? "rose" : id === "celine" ? "blue" : "gold";
  return <span className={`avatar ${tone}`} aria-hidden="true">{speaker.trim()[0]?.toLocaleUpperCase("vi") || "·"}</span>;
}

export function Timeline({ session, generation, tracking, polling, locked, onRetry }: {
  session: Session | null; generation: Generation | null; tracking: boolean; polling: boolean; locked: boolean; onRetry: () => void;
}) {
  const viewport = useRef<HTMLDivElement>(null);
  const atEnd = useRef(true);
  const messages = session?.messages.filter(({ kind }) => kind === "user" || kind === "npc" || kind === "system" || kind === "narration" || kind === "action" || kind === "speech") ?? [];
  const scope = `${session?.id}:${session?.branch_id}`;
  const lastScope = useRef(scope);

  function onScroll(event: UIEvent<HTMLDivElement>) {
    const target = event.currentTarget;
    atEnd.current = target.scrollHeight - target.scrollTop - target.clientHeight < 65;
  }
  useEffect(() => {
    const changed = lastScope.current !== scope;
    lastScope.current = scope;
    if (viewport.current && (changed || atEnd.current)) viewport.current.scrollTop = viewport.current.scrollHeight;
  }, [messages.length, scope]);

  const working = generation?.status === "running";
  const error = generation?.status === "failed" ? (generation.errorCode && failureLabels[generation.errorCode]) || "Lượt chưa qua kiểm tra hoặc bị gián đoạn." : "";
  const activeStage = generation ? stageIndex(generation.stage) : -1;
  return <section className="panel timeline" aria-labelledby="timeline-title">
    <header className="panel-header">
      <div className="panel-heading"><BookOpen className="section-icon" size={20} aria-hidden="true" /><h2 id="timeline-title">Nhật ký câu chuyện</h2></div>
      <span className="tag neutral">{messages.length.toString().padStart(2, "0")} mục</span>
    </header>
    <div ref={viewport} className="timeline-scroll" onScroll={onScroll} tabIndex={messages.length ? 0 : undefined} role="group" aria-label="Nhật ký đã ghi nhận">
      {messages.length > 0 ? <ol className="message-list" role="list">
        {messages.map((message, index) => {
          const narrative = message.kind === "system" || message.kind === "narration" || message.kind === "action";
          const own = message.kind === "user" || message.speaker_id === "user";
          const speaker = own ? "Bạn" : message.speaker;
          return <li key={`${scope}:${index}`} className={narrative ? "message narrative" : "message"}>
            {narrative ? <span className="event-icon"><MapPin size={15} aria-hidden="true" /></span> : <Avatar speaker={speaker} id={message.speaker_id} />}
            <div className="message-content"><p className="message-name">{narrative ? "Diễn biến" : speaker}</p><p className="message-text">{message.text}</p></div>
          </li>;
        })}
      </ol> : <div className="timeline-empty">
        <div className="empty-mark" aria-hidden="true"><BookOpen size={24} /></div>
        <h3>{session ? "Câu chuyện chưa có lời thoại" : "Chưa mở phiên nhập vai"}</h3>
        <p>{session ? "Soạn lượt đầu tiên hoặc nạp một lượt mẫu bên dưới." : "Chọn kịch bản và mở phiên để xem cảnh cùng lời thoại đã ghi nhận."}</p>
        {session && <a className="inline-link" href="#composer-title">Soạn lượt đầu <ArrowRight size={15} aria-hidden="true" /></a>}
      </div>}
    </div>
    <div className="timeline-status">
      <p className="status-line" role="status">
        {tracking ? <><Radio className={working ? "pulse-icon" : undefined} size={17} aria-hidden="true" /><span>{working && generation ? stageCopy(generation) : "Đang đồng bộ nhật ký và cảnh…"}{polling && <small>Kiểm tra trạng thái định kỳ</small>}</span></>
          : error ? <><TriangleAlert size={17} aria-hidden="true" /><span>{error} Cảnh và nhật ký trước đó vẫn được giữ.</span></>
          : <><ShieldCheck size={17} aria-hidden="true" /><span>{generation?.status === "committed" ? "Lượt đã ghi nhận. Nhật ký và cảnh đã đồng bộ." : "Nhật ký chỉ hiện nội dung đã ghi nhận."}</span></>}
      </p>
      {tracking && working && <ol className="stage-list" aria-label="Các bước của lượt" role="list">
        {stages.map(([key, label], index) => <li key={key} aria-current={index === activeStage ? "step" : undefined} className={index === activeStage ? "active" : undefined}>
          {index < activeStage && <Check size={11} aria-hidden="true" />}{label}</li>)}
      </ol>}
      {generation?.can_retry && !tracking && <div className="retry-row">
        <button type="button" className="button secondary" onClick={onRetry} disabled={locked}>{error ? "Thử lại lượt" : "Viết phản hồi khác"}</button>
        <small>Nếu thành công, phản hồi mới sẽ nằm ở nhánh riêng.</small>
      </div>}
    </div>
  </section>;
}

function doorState(exit: DoorExit) {
  if (exit.door_state === "locked") return { label: "Đã khóa", tone: "danger" };
  if (exit.door_state === "closed") return { label: "Đang đóng", tone: "warm" };
  if (exit.door_state === "open") return { label: "Đang mở", tone: "green" };
  if (!exit.door_id) return { label: "Lối thông", tone: "neutral" };
  return { label: "Chưa rõ", tone: "neutral" };
}

export function Inspector({ session, generation, locked, onSwitch }: {
  session: Session | null; generation: Generation | null; locked: boolean; onSwitch: (id: string) => void;
}) {
  const scene = session?.scene;
  const branch = session?.branches.find((item) => item.id === session.branch_id);
  return <aside className="inspector" aria-label="Cảnh và trạng thái">
    <section className="panel scene" aria-labelledby="scene-title">
      <header className="panel-header">
        <div className="panel-heading"><MapPin size={20} className="section-icon" aria-hidden="true" /><h2 id="scene-title" tabIndex={-1}>Cảnh hiện tại</h2></div>
      </header>
      <div className="scene-body">
        <div className="location-card">
          <span className="eyebrow">Vị trí của bạn</span>
          <h3>{scene?.location ?? "Chưa vào cảnh"}</h3>
          <p><Clock3 size={15} aria-hidden="true" /> {scene ? <time dateTime={scene.clock}>{scene.clock}</time> : "Chưa có giờ trong cảnh"}</p>
          <span className="location-mark" aria-hidden="true"><MapPin size={54} strokeWidth={1} /></span>
        </div>
        <div className="scene-group">
          <h3><DoorClosed size={17} aria-hidden="true" /> Lối ra</h3>
          {scene?.exits.length ? <ul className="scene-list" role="list">
            {scene.exits.map((exit) => {
              const state = doorState(exit);
              return <li key={exit.id}><div><span>{exit.label}</span><small>{exit.door_id || exit.id}</small></div><span className={`tag ${state.tone}`}>{state.label}</span></li>;
            })}
          </ul> : <p className="helper">{scene ? "Không có lối ra quan sát được." : "Lối ra sẽ hiện khi mở phiên."}</p>}
        </div>
        <div className="scene-group">
          <h3><UsersRound size={17} aria-hidden="true" /> Nhân vật ở gần</h3>
          {scene?.nearby.length ? <ul className="actors" role="list">
            {scene.nearby.map((actor) => <li key={actor.id}><Avatar id={actor.id} speaker={actor.name} /> <span>{actor.name}</span></li>)}
          </ul> : <p className="helper">{scene ? "Không có nhân vật ở gần." : "Chưa có nhân vật trong cảnh."}</p>}
        </div>
      </div>
    </section>
    <section className="panel" aria-labelledby="branch-title">
      <header className="panel-header">
        <div className="panel-heading"><GitBranch size={20} className="section-icon" aria-hidden="true" /><h2 id="branch-title">Nhánh câu chuyện</h2></div>
        {session && <span className="tag neutral">{session.branches.length} nhánh</span>}
      </header>
      <div className="inspector-body">
        {session && branch ? <BranchPicker key={`${session.id}:${branch.id}`} session={session} locked={locked} onSwitch={onSwitch} /> : <p className="helper">Mở phiên để xem nhánh câu chuyện.</p>}
      </div>
    </section>
    <section className="panel" aria-labelledby="diagnostics-title">
      <header className="panel-header"><div className="panel-heading"><Activity size={20} className="section-icon" aria-hidden="true" /><h2 id="diagnostics-title">Chẩn đoán lượt</h2></div></header>
      <div className="inspector-body">
        <dl className="metrics">
          <div><dt>Phiên bản cảnh</dt><dd>{session ? `v${session.version}` : "—"}</dd></div>
          <div><dt>Trạng thái lượt</dt><dd>{generation ? stageCopy(generation) : "Chưa chạy"}</dd></div>
          <div><dt>Lần gọi mô hình</dt><dd>{generation?.api_calls ?? "—"}</dd></div>
          <div><dt>Thời gian xử lý</dt><dd>{generation?.elapsed_ms !== undefined ? `${new Intl.NumberFormat("vi-VN").format(generation.elapsed_ms)} ms` : "—"}</dd></div>
        </dl>
      </div>
    </section>
  </aside>;
}

function branchLabel(label: string) {
  if (/^(main|root|original)$/i.test(label)) return "Nhánh gốc";
  if (/^Retry \d+$/i.test(label)) return `Lần thử ${label.split(" ")[1]}`;
  return label;
}

function BranchPicker({ session, locked, onSwitch }: { session: Session; locked: boolean; onSwitch: (id: string) => void }) {
  return <form className="branch-form" onSubmit={(event) => {
    event.preventDefault();
    const target = new FormData(event.currentTarget).get("branch");
    if (!locked && typeof target === "string" && target !== session.branch_id) onSwitch(target);
  }}>
    <label className="field-label" htmlFor="branch-select">Chọn nhánh</label>
    <select id="branch-select" name="branch" defaultValue={session.branch_id} disabled={locked || session.branches.length < 2}>
      {session.branches.map((branch) => <option key={branch.id} value={branch.id}>{branchLabel(branch.label)} · v{branch.version}{branch.id === session.branch_id ? " (đang mở)" : ""}</option>)}
    </select>
    {session.branches.length >= 2 ? <button type="submit" className="button secondary" disabled={locked}>Mở nhánh đã chọn <ArrowRight size={15} aria-hidden="true" /></button>
      : <p className="field-hint">Nhánh khác sẽ hiện sau khi thử lại thành công.</p>}
  </form>;
}
