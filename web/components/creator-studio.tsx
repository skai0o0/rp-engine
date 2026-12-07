import { Download, Globe, Image as ImageIcon, Package, Plus, Sparkles, Trash2, Upload, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, errorCopy } from "../lib/api";
import type {
  AssetCreatePayload,
  AssetRecord,
  AssetType,
  CommunityWorldPackage,
  ModelProfiles,
  ModelSelection,
  WorldCreatePayload,
  WorldInfo,
  WorldPackage,
  WorldPackagePublish,
} from "../lib/api";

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

function downloadWorldPackage(pack: WorldPackage) {
  const manifest = pack.package_manifest;
  const blob = new Blob([JSON.stringify(pack, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${manifest.id}.v${manifest.version}.world.json`;
  link.click();
  URL.revokeObjectURL(url);
}

function ModelProfileSettings() {
  const [profiles, setProfiles] = useState<ModelProfiles | null>(null);
  const [draft, setDraft] = useState<ModelSelection | null>(null);
  const [loadAttempt, setLoadAttempt] = useState(0);
  const [loadingError, setLoadingError] = useState("");
  const [saveError, setSaveError] = useState("");
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    void api.modelProfiles(controller.signal).then((data) => {
      if (controller.signal.aborted) return;
      setProfiles(data);
      setDraft({
        cognition_model: data.cognition.active_model,
        expression_model: data.expression.active_model,
        decision_model: data.decision.active_model,
      });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setLoadingError(errorCopy(error));
    });
    return () => controller.abort();
  }, [loadAttempt]);

  if (loadingError) return (
    <>
      <p className="inline-error" role="alert">{loadingError}</p>
      <button type="button" className="button secondary" onClick={() => {
        setLoadingError("");
        setLoadAttempt((attempt) => attempt + 1);
      }}>
        Tải lại cấu hình model
      </button>
    </>
  );
  if (!profiles || !draft) return <p className="helper" role="status">Đang tải cấu hình model…</p>;

  const changed = draft.cognition_model !== profiles.cognition.active_model ||
    draft.expression_model !== profiles.expression.active_model ||
    draft.decision_model !== profiles.decision.active_model;

  async function save(selection: ModelSelection) {
    setSaving(true);
    setSaveError("");
    setSaved(false);
    try {
      const data = await api.updateModelProfiles(selection);
      setProfiles(data);
      setDraft({
        cognition_model: data.cognition.active_model,
        expression_model: data.expression.active_model,
        decision_model: data.decision.active_model,
      });
      setSaved(true);
    } catch (error) {
      setSaveError(errorCopy(error));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form className="studio-form-grid" aria-busy={saving} onSubmit={(event) => {
      event.preventDefault();
      if (changed && !saving) void save(draft);
    }}>
      <p className="helper">
        Model đã lưu được dùng cho tất cả phiên trên máy chủ này từ lượt xử lý mới tiếp theo.
        Khóa API được cấu hình trong <code>.env</code> của máy chủ.
      </p>
      {profiles.mode === "mock" && (
        <p className="helper">Chế độ mô phỏng ghi model đã chọn vào số liệu lượt và chạy hoàn toàn cục bộ.</p>
      )}
      {([
        ["cognition", "Cognition"],
        ["expression", "Expression"],
        ["decision", "Decision"],
      ] as const).map(([role, label]) => {
        const profile = profiles[role];
        const field = `${role}_model` as const;
        return (
          <div className="stage-metric-card" key={role}>
            <label htmlFor={`studio-${field}`} className="field-label">Model {label}</label>
            <select id={`studio-${field}`} value={draft[field]} disabled={saving} onChange={(event) => {
              setDraft({ ...draft, [field]: event.target.value });
              setSaved(false);
              setSaveError("");
            }}>
              {profile.models.map((model) => <option key={model} value={model}>{model}</option>)}
            </select>
            <div className="stage-metric-top">
              <span>Đang dùng</span><code>{profile.active_model}</code>
            </div>
            <p className="helper">
              {role === "cognition" && `Reasoning ${profiles.cognition.reasoning} · `}
              {role === "decision" ? `Nhà cung cấp ${profiles.decision.provider} · ` : `Output ${profiles[role].output_mode} · `}
              Khóa API {profile.api_key_configured ? "đã cấu hình" : "chưa cấu hình"}
            </p>
          </div>
        );
      })}
      {saveError && <p className="inline-error" role="alert">{saveError}</p>}
      {saved && <p className="helper" role="status">Đã lưu cấu hình model.</p>}
      <button type="submit" className="button primary" disabled={!changed || saving}>
        {saving ? "Đang lưu cấu hình model…" : "Lưu cấu hình model"}
      </button>
    </form>
  );
}

export function CreatorStudioDialog({
  open,
  onClose,
  worlds,
  activeWorldId,
  assets,
  onCreateAsset,
  onDeleteAsset,
  communityWorlds,
  onPublishWorld,
  onInstallCommunityWorld,
  onCreateWorld,
  onExportWorld,
  onImportWorld,
  onDeleteWorld,
  onSelectCustomWorld,
}: {
  open: boolean;
  onClose: () => void;
  worlds: WorldInfo[];
  activeWorldId: string;
  assets: AssetRecord[];
  onCreateAsset: (payload: AssetCreatePayload) => Promise<void>;
  onDeleteAsset: (assetId: string) => Promise<void>;
  communityWorlds: CommunityWorldPackage[];
  onPublishWorld: (
    worldId: string,
    body: WorldPackagePublish
  ) => Promise<void>;
  onInstallCommunityWorld: (packageId: string, customId?: string) => Promise<void>;
  onCreateWorld: (payload: WorldCreatePayload) => Promise<void>;
  onExportWorld: (worldId: string, version?: string) => Promise<WorldPackage>;
  onImportWorld: (payload: Record<string, unknown>) => Promise<void>;
  onDeleteWorld: (worldId: string) => Promise<void>;
  onSelectCustomWorld: (worldId: string, scenarioId: string) => void;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [tab, setTab] = useState<"world" | "assets" | "community" | "import" | "models">("world");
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

  // Asset Studio state
  const [assetId, setAssetId] = useState("alice_portrait_custom");
  const [assetType, setAssetType] = useState<AssetType>("character_portrait");
  const [assetWorldId, setAssetWorldId] = useState("house");
  const [assetEntityId, setAssetEntityId] = useState("alice");
  const [assetExpression, setAssetExpression] = useState("neutral");
  const [assetTod, setAssetTod] = useState("");
  const [assetUrl, setAssetUrl] = useState("");
  const [assetBase64, setAssetBase64] = useState<string | null>(null);
  const [assetMime, setAssetMime] = useState<string | null>(null);
  const [assetFileName, setAssetFileName] = useState("");

  // Community & Publish state
  const [pubWorldId, setPubWorldId] = useState(activeWorldId || "house");
  const [pubAuthor, setPubAuthor] = useState("Tác giả nội bộ");
  const [pubDesc, setPubDesc] = useState("Gói thế giới chia sẻ từ Creator Studio");
  const [pubTags, setPubTags] = useState("vi-VN, slice_of_life");
  const [pubVersion, setPubVersion] = useState("1.0.0");
  const [reviewedPackage, setReviewedPackage] = useState<WorldPackage | null>(null);
  const review = reviewedPackage?.package_manifest.id === pubWorldId &&
    reviewedPackage.package_manifest.version === pubVersion.trim() ? reviewedPackage : null;

  useEffect(() => {
    if (activeWorldId) setPubWorldId(activeWorldId);
  }, [activeWorldId]);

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
      setExportJson(JSON.stringify(pack, null, 2));
      downloadWorldPackage(pack);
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

  async function submitAsset() {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      const cleanedId = assetId.trim();
      const payload: AssetCreatePayload = {
        id: cleanedId,
        type: assetType,
        world_id: assetWorldId.trim() || null,
        entity_id: assetEntityId.trim(),
        expression: assetExpression || "neutral",
        time_of_day: assetTod || null,
        ...(assetBase64 && assetMime
          ? { data_base64: assetBase64, mime_type: assetMime }
          : { url: assetUrl.trim() }),
      };
      await onCreateAsset(payload);
      setAssetBase64(null);
      setAssetMime(null);
      setAssetFileName("");
      setFeedback(`Đã lưu tài nguyên "${cleanedId}".`);
    } catch {
      setError("Không thể lưu tài nguyên. Kiểm tra mã tài nguyên, định dạng ảnh (<= 350 KB) hoặc URL.");
    } finally {
      setBusy(false);
    }
  }

  async function removeAsset(targetId: string) {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      await onDeleteAsset(targetId);
      setFeedback(`Đã xóa tài nguyên "${targetId}".`);
    } catch {
      setError("Không thể xóa tài nguyên.");
    } finally {
      setBusy(false);
    }
  }

  async function submitPublishWorld() {
    if (!review) return;
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      const tags = pubTags
        .split(",")
        .map((t) => t.trim())
        .filter(Boolean);
      await onPublishWorld(pubWorldId, {
        author: pubAuthor.trim() || "Tác giả nội bộ",
        description: pubDesc.trim(),
        tags,
        version: review.package_manifest.version,
        reviewed_hash: review.package_manifest.content_hash,
      });
      setFeedback(`Đã lưu gói "${pubWorldId}" phiên bản ${review.package_manifest.version}.`);
    } catch (cause) {
      setError(errorCopy(cause));
    } finally {
      setBusy(false);
    }
  }

  async function reviewWorldPackage() {
    setError("");
    setFeedback("");
    setBusy(true);
    setReviewedPackage(null);
    try {
      setReviewedPackage(await onExportWorld(pubWorldId, pubVersion.trim()));
    } catch (cause) {
      setError(errorCopy(cause));
    } finally {
      setBusy(false);
    }
  }

  async function installPackage(pkg: CommunityWorldPackage) {
    setError("");
    setFeedback("");
    setBusy(true);
    try {
      await onInstallCommunityWorld(pkg.package_id);
      setFeedback(`Đã cài đặt thế giới "${pkg.title}".`);
    } catch {
      setError("Không thể cài đặt gói thế giới cộng đồng.");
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
          const order: ("world" | "assets" | "community" | "import" | "models")[] = [
            "world",
            "assets",
            "community",
            "import",
            "models",
          ];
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
          id="studio-tab-assets"
          type="button"
          role="tab"
          aria-controls={tab === "assets" ? "studio-panel-assets" : undefined}
          aria-selected={tab === "assets"}
          className={`tab-pill${tab === "assets" ? " active" : ""}`}
          onClick={() => setTab("assets")}
        >
          <ImageIcon size={14} aria-hidden="true" /> Kho tài nguyên
        </button>
        <button
          id="studio-tab-community"
          type="button"
          role="tab"
          aria-controls={tab === "community" ? "studio-panel-community" : undefined}
          aria-selected={tab === "community"}
          className={`tab-pill${tab === "community" ? " active" : ""}`}
          onClick={() => setTab("community")}
        >
          <Package size={14} aria-hidden="true" /> Cộng đồng &amp; Xuất bản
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
      ) : tab === "assets" ? (
        <div
          id="studio-panel-assets"
          role="tabpanel"
          aria-labelledby="studio-tab-assets"
          className="studio-form-grid"
        >
          <p className="helper">
            Đăng ký chân dung biểu cảm, ảnh nền địa điểm theo thời điểm trong ngày hoặc CG ký ức.
          </p>
          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-asset-id" className="field-label">
                Mã tài nguyên (ID)
              </label>
              <input
                id="studio-asset-id"
                value={assetId}
                onChange={(e) => setAssetId(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-asset-type" className="field-label">
                Loại tài nguyên
              </label>
              <select
                id="studio-asset-type"
                value={assetType}
                onChange={(e) => setAssetType(e.target.value as AssetType)}
              >
                <option value="character_portrait">Chân dung nhân vật (character_portrait)</option>
                <option value="location_background">Nền địa điểm (location_background)</option>
                <option value="world_cover">Ảnh bìa thế giới (world_cover)</option>
                <option value="memory_cg">Tranh ký ức (memory_cg)</option>
                <option value="item_icon">Biểu tượng vật phẩm (item_icon)</option>
                <option value="achievement_icon">Biểu tượng thành tựu (achievement_icon)</option>
                <option value="chapter_cover">Ảnh bìa chương (chapter_cover)</option>
              </select>
            </div>
          </div>
          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-asset-world" className="field-label">
                Thế giới (tùy chọn)
              </label>
              <select
                id="studio-asset-world"
                value={assetWorldId}
                onChange={(e) => setAssetWorldId(e.target.value)}
              >
                <option value="">Dùng chung mọi thế giới</option>
                {worlds.map((w) => (
                  <option key={w.id} value={w.id}>
                    {w.name} ({w.id})
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label htmlFor="studio-asset-entity" className="field-label">
                Mã đối tượng (Entity ID)
              </label>
              <input
                id="studio-asset-entity"
                placeholder="alice, living_room, house..."
                value={assetEntityId}
                onChange={(e) => setAssetEntityId(e.target.value)}
              />
            </div>
          </div>
          <div className="studio-two-col">
            <div>
              <label htmlFor="studio-asset-expression" className="field-label">
                Biểu cảm công khai
              </label>
              <select
                id="studio-asset-expression"
                value={assetExpression}
                onChange={(e) => setAssetExpression(e.target.value)}
              >
                <option value="neutral">Bình thản (neutral)</option>
                <option value="warm">Ấm áp (warm)</option>
                <option value="tense">Căng thẳng (tense)</option>
                <option value="concerned">Lo lắng (concerned)</option>
                <option value="curious">Tò mò (curious)</option>
                <option value="sleeping">Đang ngủ (sleeping)</option>
              </select>
            </div>
            <div>
              <label htmlFor="studio-asset-tod" className="field-label">
                Thời điểm trong ngày
              </label>
              <select
                id="studio-asset-tod"
                value={assetTod}
                onChange={(e) => setAssetTod(e.target.value)}
              >
                <option value="">Mọi thời điểm</option>
                <option value="morning">Buổi sáng (morning)</option>
                <option value="afternoon">Buổi chiều (afternoon)</option>
                <option value="evening">Buổi tối (evening)</option>
                <option value="night">Đêm khuya (night)</option>
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="studio-asset-file" className="field-label">
              Tải lên ảnh (PNG / JPEG / WebP / SVG &le; 350 KB)
            </label>
            <input
              id="studio-asset-file"
              type="file"
              accept="image/png,image/jpeg,image/webp,image/svg+xml"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (!file) {
                  setAssetBase64(null);
                  setAssetMime(null);
                  setAssetFileName("");
                  return;
                }
                const mime = file.type || (file.name.endsWith(".svg") ? "image/svg+xml" : "image/png");
                const reader = new FileReader();
                reader.onload = () => {
                  if (typeof reader.result === "string") {
                    setAssetBase64(reader.result);
                    setAssetMime(mime);
                    setAssetFileName(file.name);
                  }
                };
                reader.readAsDataURL(file);
              }}
            />
            {assetFileName && <small className="field-hint">Đã chọn tệp: {assetFileName}</small>}
          </div>
          <div>
            <label htmlFor="studio-asset-url" className="field-label">
              Hoặc nhập URL HTTPS / đường dẫn nội bộ
            </label>
            <input
              id="studio-asset-url"
              placeholder="https://... hoặc /assets/..."
              value={assetUrl}
              onChange={(e) => setAssetUrl(e.target.value)}
            />
          </div>
          <button
            type="button"
            className="button primary"
            disabled={busy || !assetId.trim() || !assetEntityId.trim() || (!assetBase64 && !assetUrl.trim())}
            onClick={() => void submitAsset()}
          >
            Lưu tài nguyên
          </button>

          <div className="inspector-sub">
            <span className="sub-label">Tài nguyên đã đăng ký ({assets.length})</span>
            {assets.length > 0 ? (
              <ul className="mini-list" role="list">
                {assets.map((a) => (
                  <li key={a.id} className="asset-row">
                    <div className="inspector-actor">
                      {(a.uri.startsWith("/api/v1/assets/files/") || a.uri.startsWith("https://")) && (
                        <img src={a.uri} alt={a.id} className="asset-thumb" />
                      )}
                      <div>
                        <strong>{a.id}</strong>
                        <small className="field-hint">
                          {a.type} · {a.entity_id} · {a.expression}
                          {a.time_of_day ? ` · ${a.time_of_day}` : ""}
                        </small>
                      </div>
                    </div>
                    <button
                      type="button"
                      className="button secondary danger-button"
                      aria-label={`Xóa tài nguyên ${a.id}`}
                      disabled={busy}
                      onClick={() => void removeAsset(a.id)}
                    >
                      <Trash2 size={14} aria-hidden="true" /> Xóa
                    </button>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="helper">Chưa có tài nguyên tùy chỉnh nào được đăng ký.</p>
            )}
          </div>
        </div>
      ) : tab === "community" ? (
        <div
          id="studio-panel-community"
          role="tabpanel"
          aria-labelledby="studio-tab-community"
          className="studio-form-grid"
        >
          <div className="inspector-card">
            <span className="sub-label">Gói thế giới cục bộ</span>
            <div className="studio-two-col">
              <div>
                <label htmlFor="studio-pub-world" className="field-label">
                  Thế giới nguồn
                </label>
                <select
                  id="studio-pub-world"
                  value={pubWorldId}
                  onChange={(e) => setPubWorldId(e.target.value)}
                >
                  {worlds.map((w) => (
                    <option key={w.id} value={w.id}>
                      {w.name} ({w.id})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label htmlFor="studio-pub-author" className="field-label">
                  Tác giả
                </label>
                <input
                  id="studio-pub-author"
                  value={pubAuthor}
                  onChange={(e) => setPubAuthor(e.target.value)}
                />
              </div>
            </div>
            <div>
              <label htmlFor="studio-pub-version" className="field-label">Phiên bản gói</label>
              <input id="studio-pub-version" value={pubVersion} onChange={(e) => setPubVersion(e.target.value)} />
            </div>
            <div>
              <label htmlFor="studio-pub-desc" className="field-label">
                Mô tả gói thế giới
              </label>
              <input
                id="studio-pub-desc"
                value={pubDesc}
                onChange={(e) => setPubDesc(e.target.value)}
              />
            </div>
            <div>
              <label htmlFor="studio-pub-tags" className="field-label">
                Thẻ phân loại (phân cách bằng dấu phẩy)
              </label>
              <input
                id="studio-pub-tags"
                value={pubTags}
                onChange={(e) => setPubTags(e.target.value)}
              />
            </div>
            <div className="session-actions">
              <button type="button" className="button secondary" disabled={busy || !pubWorldId}
                onClick={() => void reviewWorldPackage()}>
                Xem trước gói
              </button>
              <button type="button" className="button primary" disabled={busy || !review}
                onClick={() => void submitPublishWorld()}>
                Lưu gói cục bộ
              </button>
            </div>
            {review && (
              <div className="inspector-sub">
                <label htmlFor="studio-package-review" className="field-label">Nội dung gói phiên bản {review.package_manifest.version}</label>
                <textarea id="studio-package-review" readOnly rows={7} value={JSON.stringify(review, null, 2)} />
                <button type="button" className="button secondary" onClick={() => downloadWorldPackage(review)}>
                  Tải gói JSON
                </button>
              </div>
            )}
          </div>

          <div className="inspector-sub">
            <span className="sub-label">Thư viện mẫu &amp; Thế giới cộng đồng ({communityWorlds.length})</span>
            {communityWorlds.map((pkg) => (
              <div key={pkg.package_id} className="community-card">
                <div className="inspector-card-head">
                  <strong>{pkg.title}</strong>
                  <span className={`tag ${pkg.published ? "green" : "neutral"}`}>
                    {pkg.published ? "Đã xuất bản" : "Mẫu tích hợp"}
                  </span>
                </div>
                <p className="helper">{pkg.description}</p>
                <div className="pill-wrap">
                  <span className="tag neutral">{pkg.author}</span>
                  <span className="tag neutral">
                    {pkg.actor_count} NPC · {pkg.location_count} phòng
                  </span>
                  {pkg.plugins_recommended.length > 0 && (
                    <span className="tag warm">Gợi ý RPG: {pkg.plugins_recommended.length} mô-đun</span>
                  )}
                  {pkg.version && <span className="tag neutral">v{pkg.version}</span>}
                </div>
                <div className="session-actions">
                  <button
                    type="button"
                    className="button secondary"
                    aria-label={`Cài đặt ${pkg.title}`}
                    disabled={busy}
                    onClick={() => void installPackage(pkg)}
                  >
                    Cài đặt thế giới
                  </button>
                </div>
              </div>
            ))}
          </div>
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
        >
          {open && <ModelProfileSettings />}
        </div>
      )}
    </dialog>
  );
}
