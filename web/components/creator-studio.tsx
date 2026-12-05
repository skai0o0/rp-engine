import { Download, Globe, Plus, Sparkles, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { ModelProfiles, WorldCreatePayload, WorldInfo } from "../lib/api";

type RoomDraft = { id: string; name: string; doorState: "open" | "closed" | "locked" };
type ActorDraft = {
  id: string;
  name: string;
  location: string;
  voice: string;
  boundary: string;
  goal: string;
  avatarUrl: string;
};

export function CreatorStudioDialog({
  open,
  onClose,
  worlds,
  modelProfiles,
  onCreateWorld,
  onExportWorld,
  onImportWorld,
  onDeleteWorld,
  onSelectCustomWorld,
}: {
  open: boolean;
  onClose: () => void;
  worlds: WorldInfo[];
  modelProfiles: ModelProfiles | null;
  onCreateWorld: (payload: WorldCreatePayload) => Promise<void>;
  onExportWorld: (worldId: string) => Promise<Record<string, unknown>>;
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
  const [extraRooms, setExtraRooms] = useState<RoomDraft[]>([]);
  const [npcId, setNpcId] = useState("mai");
  const [npcName, setNpcName] = useState("Mai");
  const [npcVoice, setNpcVoice] = useState("Nhẹ nhàng, điềm tĩnh và thích pha trà.");
  const [npcBoundary, setNpcBoundary] = useState("Không ép trả lời vội vàng");
  const [npcGoal, setNpcGoal] = useState("Pha ấm trà sen đón khách quen");
  const [npcAvatarUrl, setNpcAvatarUrl] = useState("");
  const [extraActors, setExtraActors] = useState<ActorDraft[]>([]);
  const [exportJson, setExportJson] = useState("");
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
      const locations: Record<string, { name: string }> = {
        room_1: { name: room1Name.trim() || "Phòng chính" },
        room_2: { name: room2Name.trim() || "Phòng phụ" },
      };
      const edges: { ends: [string, string]; door_id?: string }[] = [
        { ends: ["room_1", "room_2"] },
      ];
      const doors: Record<string, { name: string }> = {};
      extraRooms.forEach((rm, idx) => {
        const rid = rm.id.trim() || `room_${idx + 3}`;
        locations[rid] = { name: rm.name.trim() || rid };
        if (rm.doorState === "closed" || rm.doorState === "locked") {
          const did = `door_${rid}`;
          doors[did] = { name: `Cửa ${locations[rid].name}` };
          edges.push({ ends: ["room_1", rid], door_id: did });
        } else {
          edges.push({ ends: ["room_1", rid] });
        }
      });

      const primaryId = npcId.trim();
      const positions: Record<string, string> = { user: "room_1", [primaryId]: "room_1" };
      const actors: WorldCreatePayload["actors"] = {
        [primaryId]: {
          name: npcName.trim() || primaryId,
          voice: npcVoice.trim() || "Tự nhiên.",
          accepts_invites: true,
          pronouns: { user: ["tôi", "bạn"], default: ["tôi", "bạn"] },
          personality: { autonomy: 0.65, agreeableness: 0.75, empathy: 0.7, curiosity: 0.6 },
          boundaries: npcBoundary.trim() ? [npcBoundary.trim()] : [],
          initial_goals: npcGoal.trim()
            ? [{ id: `g_${primaryId}_1`, text: npcGoal.trim(), status: "active" }]
            : [],
        },
      };
      const portraits: Record<string, string> = {};
      if (npcAvatarUrl.trim()) portraits[primaryId] = npcAvatarUrl.trim();

      extraActors.forEach((act, idx) => {
        const aid = act.id.trim() || `npc_${idx + 2}`;
        const loc = act.location in locations ? act.location : "room_1";
        positions[aid] = loc;
        actors[aid] = {
          name: act.name.trim() || aid,
          voice: act.voice.trim() || "Tự nhiên.",
          accepts_invites: true,
          pronouns: { user: ["tôi", "bạn"], default: ["tôi", "bạn"] },
          personality: { autonomy: 0.6, agreeableness: 0.7, empathy: 0.65, curiosity: 0.6 },
          boundaries: act.boundary.trim() ? [act.boundary.trim()] : [],
          initial_goals: act.goal.trim()
            ? [{ id: `g_${aid}_1`, text: act.goal.trim(), status: "active" }]
            : [],
        };
        if (act.avatarUrl.trim()) portraits[aid] = act.avatarUrl.trim();
      });

      await onCreateWorld({
        id: worldId.trim(),
        name: worldName.trim(),
        default_genre: genre,
        scenario_id: scenId,
        scenario_label: `${worldName.trim()} · Khởi đầu`,
        locations,
        edges,
        doors,
        items: {},
        positions,
        actors,
        ...(Object.keys(portraits).length > 0 ? { assets: { portraits } } : {}),
      });
      setFeedback(`Đã lưu thế giới "${worldName.trim()}".`);
    } catch {
      setError("Không thể lưu thế giới. Kiểm tra mã thế giới (chỉ chữ, số, _, -) và dữ liệu.");
    } finally {
      setBusy(false);
    }
  }

  async function handleExportWorld(id: string) {
    setError("");
    setBusy(true);
    try {
      const pack = await onExportWorld(id);
      const encoded = JSON.stringify(pack, null, 2);
      setExportJson(encoded);
      const blob = new Blob([encoded], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${id}.world.json`;
      a.click();
      URL.revokeObjectURL(url);
      setFeedback(`Đã xuất thế giới "${id}".`);
    } catch {
      setError("Không thể xuất gói thế giới.");
    } finally {
      setBusy(false);
    }
  }

  async function handleEditWorld(id: string) {
    setError("");
    setBusy(true);
    try {
      const pack = await onExportWorld(id);
      setWorldId(String(pack.id ?? id));
      setWorldName(String(pack.name ?? id));
      setGenre(String(pack.default_genre ?? "slice_of_life"));
      const locs = Object.entries(
        (pack.locations as Record<string, { name?: string }> | undefined) ?? {}
      );
      setRoom1Name(String(locs[0]?.[1]?.name ?? "Hiên gỗ"));
      setRoom2Name(String(locs[1]?.[1]?.name ?? "Vườn trúc"));
      setExtraRooms(
        locs.slice(2).map(([rid, cfg]) => ({
          id: rid,
          name: String(cfg?.name ?? rid),
          doorState: "open",
        }))
      );
      const actorEntries = Object.entries(
        (pack.actors as Record<string, Record<string, unknown>> | undefined) ?? {}
      );
      const positions = (pack.positions as Record<string, string> | undefined) ?? {};
      const portraits =
        ((pack.assets as { portraits?: Record<string, string> } | undefined)?.portraits) ?? {};
      if (actorEntries[0]) {
        const [aid, acfg] = actorEntries[0];
        setNpcId(aid);
        setNpcName(String(acfg.name ?? aid));
        setNpcVoice(String(acfg.voice ?? ""));
        setNpcBoundary(
          Array.isArray(acfg.boundaries) && acfg.boundaries[0] ? String(acfg.boundaries[0]) : ""
        );
        const goals = acfg.initial_goals as { text?: string }[] | undefined;
        setNpcGoal(goals?.[0]?.text ? String(goals[0].text) : "");
        setNpcAvatarUrl(String(portraits[aid] ?? acfg.avatar_url ?? ""));
      }
      setExtraActors(
        actorEntries.slice(1).map(([aid, acfg]) => {
          const goals = acfg.initial_goals as { text?: string }[] | undefined;
          return {
            id: aid,
            name: String(acfg.name ?? aid),
            location: positions[aid] ?? "room_1",
            voice: String(acfg.voice ?? ""),
            boundary:
              Array.isArray(acfg.boundaries) && acfg.boundaries[0]
                ? String(acfg.boundaries[0])
                : "",
            goal: goals?.[0]?.text ? String(goals[0].text) : "",
            avatarUrl: String(portraits[aid] ?? acfg.avatar_url ?? ""),
          };
        })
      );
      setTab("world");
      setFeedback(`Đã nạp thế giới "${String(pack.name ?? id)}" để chỉnh sửa.`);
    } catch {
      setError("Không thể tải dữ liệu thế giới để chỉnh sửa.");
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
  const allRoomIds = ["room_1", "room_2", ...extraRooms.map((r, i) => r.id.trim() || `room_${i + 3}`)];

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

      <div
        className="mode-tabs"
        role="tablist"
        aria-label="Công cụ sáng tạo"
        onKeyDown={(e) => {
          const order: ("world" | "import" | "models")[] = ["world", "import", "models"];
          const idx = order.indexOf(tab);
          if (e.key === "ArrowRight") {
            e.preventDefault();
            setTab(order[(idx + 1) % order.length]);
          } else if (e.key === "ArrowLeft") {
            e.preventDefault();
            setTab(order[(idx - 1 + order.length) % order.length]);
          }
        }}
      >
        <button
          id="studio-tab-world"
          type="button"
          role="tab"
          aria-controls={tab === "world" ? "studio-panel-world" : undefined}
          aria-selected={tab === "world"}
          className={`tab-pill${tab === "world" ? " active" : ""}`}
          onClick={() => setTab("world")}
        >
          <Globe size={14} aria-hidden="true" /> Tạo thế giới
        </button>
        <button
          id="studio-tab-import"
          type="button"
          role="tab"
          aria-controls={tab === "import" ? "studio-panel-import" : undefined}
          aria-selected={tab === "import"}
          className={`tab-pill${tab === "import" ? " active" : ""}`}
          onClick={() => setTab("import")}
        >
          <Upload size={14} aria-hidden="true" /> Nhập Card / World
        </button>
        <button
          id="studio-tab-models"
          type="button"
          role="tab"
          aria-controls={tab === "models" ? "studio-panel-models" : undefined}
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
        <div
          id="studio-panel-world"
          role="tabpanel"
          aria-labelledby="studio-tab-world"
          className="studio-form-grid"
        >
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

          {extraRooms.map((rm, idx) => (
            <div key={`extra-room-${idx}`} className="studio-sub-card">
              <div className="studio-two-col">
                <input
                  aria-label={`Mã phòng ${idx + 3}`}
                  placeholder={`room_${idx + 3}`}
                  value={rm.id}
                  onChange={(e) =>
                    setExtraRooms((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, id: e.target.value } : item))
                    )
                  }
                />
                <input
                  aria-label={`Tên phòng ${idx + 3}`}
                  placeholder={`Tên phòng ${idx + 3}`}
                  value={rm.name}
                  onChange={(e) =>
                    setExtraRooms((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, name: e.target.value } : item))
                    )
                  }
                />
              </div>
              <div className="session-actions">
                <select
                  aria-label={`Trạng thái cửa phòng ${idx + 3}`}
                  value={rm.doorState}
                  onChange={(e) =>
                    setExtraRooms((prev) =>
                      prev.map((item, i) =>
                        i === idx
                          ? { ...item, doorState: e.target.value as RoomDraft["doorState"] }
                          : item
                      )
                    )
                  }
                >
                  <option value="open">Lối mở</option>
                  <option value="closed">Cửa đóng</option>
                  <option value="locked">Cửa khóa</option>
                </select>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setExtraRooms((prev) => prev.filter((_, i) => i !== idx))}
                >
                  Xóa phòng
                </button>
              </div>
            </div>
          ))}

          <div className="session-actions">
            <button
              type="button"
              className="button secondary"
              onClick={() =>
                setExtraRooms((prev) => [
                  ...prev,
                  { id: `room_${prev.length + 3}`, name: `Phòng ${prev.length + 3}`, doorState: "open" },
                ])
              }
            >
              <Plus size={14} aria-hidden="true" /> Thêm phòng
            </button>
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
            <label htmlFor="studio-npc-avatar" className="field-label">
              URL ảnh đại diện NPC (tùy chọn `https://` hoặc `/...`)
            </label>
            <input
              id="studio-npc-avatar"
              placeholder="https://..."
              value={npcAvatarUrl}
              onChange={(e) => setNpcAvatarUrl(e.target.value)}
            />
          </div>

          {extraActors.map((act, idx) => (
            <div key={`extra-actor-${idx}`} className="studio-sub-card">
              <div className="studio-two-col">
                <input
                  aria-label={`Mã NPC ${idx + 2}`}
                  placeholder={`npc_${idx + 2}`}
                  value={act.id}
                  onChange={(e) =>
                    setExtraActors((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, id: e.target.value } : item))
                    )
                  }
                />
                <input
                  aria-label={`Tên NPC ${idx + 2}`}
                  placeholder={`Tên NPC ${idx + 2}`}
                  value={act.name}
                  onChange={(e) =>
                    setExtraActors((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, name: e.target.value } : item))
                    )
                  }
                />
              </div>
              <div className="studio-two-col">
                <input
                  aria-label={`Giọng điệu NPC ${idx + 2}`}
                  placeholder="Giọng điệu NPC..."
                  value={act.voice}
                  onChange={(e) =>
                    setExtraActors((prev) =>
                      prev.map((item, i) => (i === idx ? { ...item, voice: e.target.value } : item))
                    )
                  }
                />
                <select
                  aria-label={`Phòng đứng NPC ${idx + 2}`}
                  value={act.location}
                  onChange={(e) =>
                    setExtraActors((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, location: e.target.value } : item
                      )
                    )
                  }
                >
                  {allRoomIds.map((rid) => (
                    <option key={rid} value={rid}>
                      {rid}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="button"
                className="text-button"
                onClick={() => setExtraActors((prev) => prev.filter((_, i) => i !== idx))}
              >
                Xóa NPC
              </button>
            </div>
          ))}

          <div className="session-actions">
            <button
              type="button"
              className="button secondary"
              onClick={() =>
                setExtraActors((prev) => [
                  ...prev,
                  {
                    id: `npc_${prev.length + 2}`,
                    name: `Nhân vật ${prev.length + 2}`,
                    location: "room_2",
                    voice: "Tự nhiên, hòa nhã.",
                    boundary: "",
                    goal: "",
                    avatarUrl: "",
                  },
                ])
              }
            >
              <Plus size={14} aria-hidden="true" /> Thêm NPC
            </button>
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
                        className="button secondary"
                        aria-label={`Sửa thế giới ${w.name}`}
                        onClick={() => void handleEditWorld(w.id)}
                      >
                        Sửa
                      </button>
                      <button
                        type="button"
                        className="button secondary"
                        aria-label={`Xuất JSON thế giới ${w.name}`}
                        onClick={() => void handleExportWorld(w.id)}
                      >
                        <Download size={14} aria-hidden="true" /> Xuất JSON
                      </button>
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

          {exportJson && (
            <div className="inspector-sub">
              <div className="field-top">
                <span className="sub-label">JSON thế giới đã xuất</span>
                <button type="button" className="text-button" onClick={() => setExportJson("")}>
                  Ẩn bản xuất
                </button>
              </div>
              <textarea aria-label="Bản xuất thế giới" readOnly rows={4} value={exportJson} />
            </div>
          )}
        </div>
      ) : tab === "import" ? (
        <div
          id="studio-panel-import"
          role="tabpanel"
          aria-labelledby="studio-tab-import"
          className="studio-form-grid"
        >
          <label htmlFor="studio-import-file" className="field-label">
            Chọn tệp JSON (`rp-engine-world`, `world-v2`, hoặc `char-v2`)
          </label>
          <input
            id="studio-import-file"
            type="file"
            accept=".json,application/json"
            onChange={(e) => {
              const file = e.target.files?.[0];
              if (!file) return;
              void file.text().then(setImportJson).catch(() => {});
            }}
          />
          <label htmlFor="studio-import-json" className="field-label">
            Hoặc dán JSON trực tiếp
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
        <div
          id="studio-panel-models"
          role="tabpanel"
          aria-labelledby="studio-tab-models"
          className="studio-form-grid"
        >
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
