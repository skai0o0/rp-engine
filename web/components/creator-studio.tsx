import { Globe, Sparkles, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ModelProfiles, WorldCreatePayload, WorldInfo } from "../lib/api";

export function CreatorStudioDialog({
  open,
  onClose,
  worlds,
  modelProfiles,
  onCreateWorld,
  onImportWorld,
  onDeleteWorld,
  onSelectCustomWorld,
}: {
  open: boolean;
  onClose: () => void;
  worlds: WorldInfo[];
  modelProfiles: ModelProfiles | null;
  onCreateWorld: (payload: WorldCreatePayload) => Promise<void>;
  onImportWorld: (payload: Record<string, unknown>) => Promise<void>;
  onDeleteWorld: (worldId: string) => Promise<void>;
  onSelectCustomWorld: (worldId: string, scenarioId: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState<"world" | "import" | "models">("world");
  const [worldId, setWorldId] = useState("tea_garden");
  const [worldName, setWorldName] = useState("Vườn trà buổi sớm");
  const [genre, setGenre] = useState("slice_of_life");
  const [room1Name, setRoom1Name] = useState("Hiên gỗ");
  const [room2Name, setRoom2Name] = useState("Vườn trúc");
  const [npcId, setNpcId] = useState("mai");
  const [npcName, setNpcName] = useState("Mai");
  const [npcVoice, setNpcVoice] = useState("Nhẹ nhàng, điềm tĩnh và thích pha trà.");
  const [npcBoundary, setNpcBoundary] = useState("Không ép trả lời vội vàng");
  const [npcGoal, setNpcGoal] = useState("Pha ấm trà sen đón khách quen");
  const [importJson, setImportJson] = useState("");
  const [feedback, setFeedback] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    const el = dialogRef.current;
    if (!el) return;
    if (open && !el.open) {
      el.showModal();
    } else if (!open && el.open) {
      el.close();
    }
  }, [open]);

  async function submitWorld() {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      const scenId = `${worldId.trim()}_default`;
      await onCreateWorld({
        id: worldId.trim(),
        name: worldName.trim(),
        default_genre: genre,
        scenario_id: scenId,
        scenario_label: `${worldName.trim()} · Khởi đầu`,
        locations: {
          room_1: { name: room1Name.trim() || "Phòng chính" },
          room_2: { name: room2Name.trim() || "Phòng phụ" },
        },
        edges: [{ ends: ["room_1", "room_2"] }],
        doors: {},
        items: {},
        positions: { user: "room_1", [npcId.trim()]: "room_1" },
        actors: {
          [npcId.trim()]: {
            name: npcName.trim() || npcId.trim(),
            voice: npcVoice.trim() || "Tự nhiên.",
            accepts_invites: true,
            pronouns: { user: ["tôi", "bạn"], default: ["tôi", "bạn"] },
            personality: { autonomy: 0.65, agreeableness: 0.75, empathy: 0.7, curiosity: 0.6 },
            boundaries: npcBoundary.trim() ? [npcBoundary.trim()] : [],
            initial_goals: npcGoal.trim()
              ? [{ id: `g_${npcId.trim()}_1`, text: npcGoal.trim(), status: "active" }]
              : [],
          },
        },
      });
      setFeedback(`Đã lưu thế giới "${worldName.trim()}".`);
    } catch {
      setError("Không thể lưu thế giới. Kiểm tra mã thế giới (chỉ chữ, số, _, -) và dữ liệu.");
    } finally {
      setBusy(false);
    }
  }

  async function submitImport() {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      const parsed = JSON.parse(importJson) as Record<string, unknown>;
      await onImportWorld(parsed);
      setImportJson("");
      setFeedback("Đã nhập gói thế giới / nhân vật thành công.");
    } catch {
      setError("JSON chưa hợp lệ hoặc thiếu trường bắt buộc.");
    } finally {
      setBusy(false);
    }
  }

  const customWorlds = worlds.filter((w) => !w.builtin);

  return (
    <dialog
      ref={dialogRef}
      className="studio-dialog"
      aria-labelledby="studio-title"
      onClose={onClose}
    >
      <div className="studio-head">
        <div className="panel-heading">
          <Sparkles size={20} className="section-icon" aria-hidden="true" />
          <h1 id="studio-title" className="studio-title">
            Creator Studio
          </h1>
        </div>
        <button type="button" className="button secondary" onClick={onClose}>
          <X size={15} aria-hidden="true" /> Đóng
        </button>
      </div>

      <div className="mode-tabs" role="tablist" aria-label="Công cụ sáng tạo">
        <button
          type="button"
          role="tab"
          aria-selected={tab === "world"}
          className={`tab-pill${tab === "world" ? " active" : ""}`}
          onClick={() => setTab("world")}
        >
          <Globe size={14} aria-hidden="true" /> Tạo thế giới
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "import"}
          className={`tab-pill${tab === "import" ? " active" : ""}`}
          onClick={() => setTab("import")}
        >
          <Upload size={14} aria-hidden="true" /> Nhập Card / World
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={tab === "models"}
          className={`tab-pill${tab === "models" ? " active" : ""}`}
          onClick={() => setTab("models")}
        >
          Cấu hình Model
        </button>
      </div>

      {error && (
        <p className="inline-error" role="alert">
          {error}
        </p>
      )}
      {feedback && (
        <p className="helper" role="status">
          {feedback}
        </p>
      )}

      {tab === "world" ? (
        <div className="studio-form-grid">
          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-world-id" className="field-label">
                Mã thế giới (ID)
              </label>
              <input
                id="studio-world-id"
                value={worldId}
                onChange={(e) => setWorldId(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-world-name" className="field-label">
                Tên thế giới
              </label>
              <input
                id="studio-world-name"
                value={worldName}
                onChange={(e) => setWorldName(e.target.value)}
              />
            </div>
          </div>

          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-room1" className="field-label">
                Phòng khởi đầu
              </label>
              <input
                id="studio-room1"
                value={room1Name}
                onChange={(e) => setRoom1Name(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-room2" className="field-label">
                Phòng liền kề
              </label>
              <input
                id="studio-room2"
                value={room2Name}
                onChange={(e) => setRoom2Name(e.target.value)}
              />
            </div>
          </div>

          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-npc-id" className="field-label">
                Mã NPC
              </label>
              <input
                id="studio-npc-id"
                value={npcId}
                onChange={(e) => setNpcId(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-npc-name" className="field-label">
                Tên NPC
              </label>
              <input
                id="studio-npc-name"
                value={npcName}
                onChange={(e) => setNpcName(e.target.value)}
              />
            </div>
          </div>

          <div>
            <label htmlFor="studio-npc-voice" className="field-label">
              Giọng điệu &amp; Tính cách NPC
            </label>
            <input
              id="studio-npc-voice"
              value={npcVoice}
              onChange={(e) => setNpcVoice(e.target.value)}
            />
          </div>

          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-npc-boundary" className="field-label">
                Ranh giới nhân vật
              </label>
              <input
                id="studio-npc-boundary"
                value={npcBoundary}
                onChange={(e) => setNpcBoundary(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-npc-goal" className="field-label">
                Mục tiêu ban đầu
              </label>
              <input
                id="studio-npc-goal"
                value={npcGoal}
                onChange={(e) => setNpcGoal(e.target.value)}
              />
            </div>
          </div>

          <div>
            <label htmlFor="studio-world-genre" className="field-label">
              Thể loại mặc định
            </label>
            <select
              id="studio-world-genre"
              value={genre}
              onChange={(e) => setGenre(e.target.value)}
            >
              <option value="slice_of_life">Đời thường</option>
              <option value="romance_slice_of_life">Lãng mạn đời thường</option>
              <option value="drama">Tâm lý kịch tính</option>
              <option value="mystery">Trinh thám / Bí ẩn</option>
              <option value="fantasy">Kỳ ảo</option>
            </select>
          </div>

          <button
            type="button"
            className="button primary"
            disabled={busy || !worldId.trim() || !worldName.trim() || !npcId.trim()}
            onClick={() => void submitWorld()}
          >
            Lưu &amp; Thêm thế giới
          </button>

          {customWorlds.length > 0 && (
            <div className="inspector-sub">
              <span className="sub-label">Thế giới tự tạo ({customWorlds.length})</span>
              <ul className="mini-list" role="list">
                {customWorlds.map((w) => (
                  <li key={w.id}>
                    <span>
                      <strong>{w.name}</strong> (<code>{w.id}</code>)
                    </span>
                    <div className="session-actions">
                      {w.scenarios[0] && (
                        <button
                          type="button"
                          className="button secondary"
                          onClick={() => {
                            onSelectCustomWorld(w.id, w.scenarios[0].id);
                            onClose();
                          }}
                        >
                          Chơi ngay
                        </button>
                      )}
                      <button
                        type="button"
                        className="button secondary danger-button"
                        aria-label={`Xóa thế giới ${w.name}`}
                        onClick={() => void onDeleteWorld(w.id)}
                      >
                        <Trash2 size={14} aria-hidden="true" /> Xóa
                      </button>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      ) : tab === "import" ? (
        <div className="studio-form-grid">
          <label htmlFor="studio-import-json" className="field-label">
            Dán JSON (`rp-engine-world`, `world-v2`, hoặc `char-v2`)
          </label>
          <textarea
            id="studio-import-json"
            rows={7}
            placeholder='{"name":"Linh","voice":"Trầm tĩnh","goal":"Hoàn thành bản thảo"}'
            value={importJson}
            onChange={(e) => setImportJson(e.target.value)}
          />
          <button
            type="button"
            className="button primary"
            disabled={busy || !importJson.trim()}
            onClick={() => void submitImport()}
          >
            Nhập gói thế giới / nhân vật
          </button>
        </div>
      ) : (
        <div className="studio-form-grid">
          {modelProfiles ? (
            <>
              <div className="stage-metric-card">
                <div className="stage-metric-top">
                  <strong>Cognition (Stage 1)</strong>
                  <code>{modelProfiles.cognition.active_model}</code>
                </div>
                <p className="helper">
                  Reasoning: {modelProfiles.cognition.reasoning} · Output:{" "}
                  {modelProfiles.cognition.output_mode} · API Key:{" "}
                  {modelProfiles.cognition.api_key_configured ? "Đã cấu hình ở máy chủ" : "Chưa có"}
                </p>
                <div className="pill-wrap">
                  {modelProfiles.cognition.models.map((m) => (
                    <span key={m} className="tag neutral">
                      {m}
                    </span>
                  ))}
                </div>
              </div>
              <div className="stage-metric-card">
                <div className="stage-metric-top">
                  <strong>Expression (Stage 2)</strong>
                  <code>{modelProfiles.expression.active_model}</code>
                </div>
                <p className="helper">
                  Output: {modelProfiles.expression.output_mode} · API Key:{" "}
                  {modelProfiles.expression.api_key_configured ? "Đã cấu hình ở máy chủ" : "Chưa có"}
                </p>
                <div className="pill-wrap">
                  {modelProfiles.expression.models.map((m) => (
                    <span key={m} className="tag neutral">
                      {m}
                    </span>
                  ))}
                </div>
              </div>
              <p className="helper">
                BYOK an toàn: Khóa API chỉ lưu trong <code>.env</code> phía máy chủ cục bộ, không
                bao giờ gửi xuống trình duyệt.
              </p>
            </>
          ) : (
            <p className="helper">Đang tải thông tin cấu hình model…</p>
          )}
        </div>
      )}
    </dialog>
  );
}
