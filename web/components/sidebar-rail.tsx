import {
  ArrowRight,
  Download,
  Eye,
  EyeOff,
  FolderOpen,
  GitBranch,
  Plus,
  RefreshCw,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";
import { useEffect, useState } from "react";
import type {
  GenreInfo,
  Scenario,
  Session,
  SessionSummary,
  VisibilityScope,
} from "../lib/api";
import { scenarios } from "../lib/copy";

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
        <p className="field-hint">Nhánh khác sẽ hiện sau khi viết lại phản hồi.</p>
      )}
    </form>
  );
}

export type ScenarioOption = {
  value: string;
  worldId: string;
  label: string;
  shortLabel: string;
};

export function SidebarRail({
  session,
  scenario,
  scenarioOptions,
  onScenarioChange,
  onRequestCreate,
  onRefresh,
  refreshDisabled,
  restorable,
  writesLocked,
  genres,
  onChangeGenre,
  sessionsList,
  onSelectSession,
  onRenameSession,
  onDeleteSession,
  onExportSession,
  onImportSession,
  onSwitchBranch,
  inspectorScope,
  onScopeChange,
  onOpenStudio,
}: {
  session: Session | null;
  scenario: Scenario;
  scenarioOptions: ScenarioOption[];
  onScenarioChange: (next: Scenario) => void;
  onRequestCreate: () => void;
  onRefresh: () => void;
  refreshDisabled: boolean;
  restorable: string | null;
  writesLocked: boolean;
  genres: GenreInfo[];
  onChangeGenre: (genre: string) => void;
  sessionsList: SessionSummary[];
  onSelectSession: (id: string) => void;
  onRenameSession: (title: string) => void;
  onDeleteSession: (id: string) => void;
  onExportSession: (id: string) => Promise<Record<string, unknown> | null>;
  onImportSession: (payload: Record<string, unknown>) => Promise<void>;
  onSwitchBranch: (branchId: string) => void;
  inspectorScope: VisibilityScope;
  onScopeChange: (scope: VisibilityScope) => void;
  onOpenStudio: () => void;
}) {
  const [selectedSessionId, setSelectedSessionId] = useState("");
  const [sessionFilter, setSessionFilter] = useState("");
  const [sessionTitleInput, setSessionTitleInput] = useState("");
  const [showImport, setShowImport] = useState(false);
  const [importText, setImportText] = useState("");
  const [importError, setImportError] = useState("");
  const [exportPreview, setExportPreview] = useState("");
  const [showSessionsManager, setShowSessionsManager] = useState(false);

  useEffect(() => {
    setSessionTitleInput(session?.title ?? "");
  }, [session?.id, session?.title]);

  const branch = session?.branches.find((item) => item.id === session.branch_id);
  const activeSavedId = sessionsList.some((item) => item.id === selectedSessionId)
    ? selectedSessionId
    : (session?.id ?? sessionsList[0]?.id ?? "");

  async function handleExport() {
    if (!session || writesLocked) return;
    const data = await onExportSession(session.id);
    if (!data) return;
    setExportPreview(JSON.stringify(data, null, 2));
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
    <div className="sidebar-rail-content">
      <section className="rail-section" aria-label="Thế giới và kịch bản">
        <form
          className="rail-form"
          onSubmit={(event) => {
            event.preventDefault();
            onRequestCreate();
          }}
        >
          <label className="field-label" htmlFor="scenario">
            Kịch bản
          </label>
          <select
            id="scenario"
            value={scenario}
            disabled={writesLocked}
            onChange={(event) => onScenarioChange(event.target.value as Scenario)}
          >
            {scenarioOptions.map((item) => (
              <option key={`${item.worldId}:${item.value}`} value={item.value}>
                {item.label}
              </option>
            ))}
          </select>
          <div className="rail-action-row">
            <button type="submit" className="button primary" disabled={writesLocked}>
              <Plus size={16} aria-hidden="true" />
              {session ? "Phiên mới" : "Mở phiên"}
            </button>
            <button
              type="button"
              className="icon-button reload"
              disabled={refreshDisabled}
              aria-label={session || restorable ? "Tải lại phiên" : "Kiểm tra lại kết nối"}
              title={session || restorable ? "Tải lại phiên" : "Kiểm tra lại kết nối"}
              onClick={onRefresh}
            >
              <RefreshCw size={17} aria-hidden="true" />
            </button>
          </div>
        </form>

        {session && genres.length > 0 && (
          <div className="rail-field">
            <label htmlFor="genre-select" className="field-label">
              {inspectorScope === "player" ? "Thể loại" : "Thể loại (L7)"}
            </label>
            <select
              id="genre-select"
              value={session.genre ?? "slice_of_life"}
              disabled={writesLocked}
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
      </section>

      <section className="rail-section" aria-labelledby="rail-branches-title">
        <div className="rail-section-head">
          <h2 id="rail-branches-title" className="rail-heading">
            <GitBranch size={15} aria-hidden="true" /> Nhánh câu chuyện
          </h2>
          {session && <span className="tag neutral">{session.branches.length} nhánh</span>}
        </div>
        {session && branch ? (
          <BranchPicker
            key={`${session.id}:${branch.id}`}
            session={session}
            locked={writesLocked}
            onSwitch={onSwitchBranch}
          />
        ) : (
          <p className="helper">Mở phiên để theo dõi các nhánh.</p>
        )}
      </section>

      <section className="rail-section" aria-labelledby="sessions-title">
        <div className="rail-section-head">
          <h2 id="sessions-title" className="rail-heading">
            <FolderOpen size={15} aria-hidden="true" /> Phiên đã lưu
          </h2>
          <span className="tag neutral">{sessionsList.length} phiên</span>
        </div>

        <div className="session-manager">
          {sessionsList.length > 0 && (
            <>
              <label className="field-label" htmlFor="saved-session-select">
                Chọn phiên đã lưu
              </label>
              <select
                id="saved-session-select"
                value={activeSavedId}
                disabled={writesLocked}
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
                      {item.title || scenarios[item.scenario] || item.scenario} ·{" "}
                      {inspectorScope === "player" ? `Lượt ${item.version}` : `v${item.version}`} ·{" "}
                      {item.clock}
                      {item.id === session?.id ? " (đang mở)" : ""}
                    </option>
                  ))}
              </select>
              <div className="session-actions">
                <button
                  type="button"
                  className="button secondary"
                  disabled={writesLocked || !activeSavedId || activeSavedId === session?.id}
                  onClick={() => onSelectSession(activeSavedId)}
                >
                  Mở phiên đã lưu
                </button>
                <button
                  type="button"
                  className="button secondary danger-button"
                  aria-label="Xóa phiên"
                  disabled={writesLocked || !activeSavedId}
                  onClick={() => onDeleteSession(activeSavedId)}
                >
                  <Trash2 size={15} aria-hidden="true" /> Xóa
                </button>
              </div>
            </>
          )}

          <button
            type="button"
            className="text-button rail-toggle-link"
            onClick={() => setShowSessionsManager((prev) => !prev)}
          >
            {showSessionsManager ? "Ẩn tùy chọn phiên" : "Tìm, đổi tên & xuất/nhập JSON"}
          </button>

          {showSessionsManager && (
            <div className="rail-subsection">
              {sessionsList.length > 0 && (
                <>
                  <input
                    aria-label="Tìm phiên đã lưu"
                    placeholder="Lọc theo tên hoặc kịch bản..."
                    value={sessionFilter}
                    disabled={writesLocked}
                    onChange={(event) => setSessionFilter(event.target.value)}
                  />
                  {session && (
                    <div className="session-actions">
                      <input
                        aria-label="Tên phiên nhập vai"
                        placeholder="Đặt tên phiên..."
                        value={sessionTitleInput}
                        disabled={writesLocked}
                        onChange={(event) => setSessionTitleInput(event.target.value)}
                      />
                      <button
                        type="button"
                        className="button secondary"
                        disabled={writesLocked || !sessionTitleInput.trim()}
                        onClick={() => onRenameSession(sessionTitleInput.trim())}
                      >
                        Đổi tên
                      </button>
                    </div>
                  )}
                </>
              )}
              <div className="session-actions">
                {session && (
                  <button
                    type="button"
                    className="button secondary"
                    disabled={writesLocked}
                    onClick={() => void handleExport()}
                  >
                    <Download size={15} aria-hidden="true" /> Xuất JSON
                  </button>
                )}
                <button
                  type="button"
                  className="button secondary"
                  disabled={writesLocked}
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
                  <textarea
                    aria-label="Dữ liệu xuất phiên"
                    readOnly
                    rows={4}
                    value={exportPreview}
                  />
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
                    disabled={writesLocked || !importText.trim()}
                    onClick={() => void handleImportSubmit()}
                  >
                    Nạp phiên JSON
                  </button>
                </div>
              )}
            </div>
          )}
        </div>
      </section>

      <section className="rail-section rail-scope-section" aria-label="Góc nhìn dữ liệu">
        <span className="field-label">Góc nhìn</span>
        <div className="scope-pills" role="group" aria-label="Góc nhìn dữ liệu">
          <button
            type="button"
            className={`tab-pill${inspectorScope === "player" ? " active" : ""}`}
            aria-pressed={inspectorScope === "player"}
            onClick={() => onScopeChange("player")}
          >
            <EyeOff size={14} aria-hidden="true" /> Người chơi
          </button>
          <button
            type="button"
            className={`tab-pill${inspectorScope === "author" ? " active" : ""}`}
            aria-pressed={inspectorScope === "author"}
            onClick={() => onScopeChange("author")}
          >
            <Sparkles size={14} aria-hidden="true" /> Tác giả
          </button>
          <button
            type="button"
            className={`tab-pill${inspectorScope === "debug" ? " active" : ""}`}
            aria-pressed={inspectorScope === "debug"}
            onClick={() => onScopeChange("debug")}
          >
            <Eye size={14} aria-hidden="true" /> Chẩn đoán
          </button>
        </div>
        <button
          type="button"
          className="button secondary rail-studio-btn"
          onClick={onOpenStudio}
        >
          <Sparkles size={15} aria-hidden="true" /> Creator Studio
        </button>
      </section>

      <footer className="rail-footer">
        <span>RP Engine / Workbench V0.9</span>
      </footer>
    </div>
  );
}
