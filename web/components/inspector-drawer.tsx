import {
  Activity,
  Backpack,
  Brain,
  Clock3,
  DoorClosed,
  Eye,
  EyeOff,
  MapPin,
  Sparkles,
  UsersRound,
} from "lucide-react";
import { useEffect, useState } from "react";
import type {
  AccEntry,
  AccMode,
  AccPreset,
  AccPreview,
  DoorExit,
  Generation,
  InspectorData,
  PresentationView,
  Session,
  VisibilityScope,
} from "../lib/api";
import { characterStatusLabels, stageCopy } from "../lib/copy";
import { GameplayPluginsPanel } from "./gameplay-panel";
import {
  CharacterPortrait,
  CharactersAndRelationshipsPanel,
  JournalAndGoalsPanel,
  LocationMapPanel,
} from "./world-views";

export type DrawerTab = "scene" | "map" | "characters" | "journal" | "inspector";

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
  generation,
  inspector,
  accPresets,
  accPreview,
  onSaveAcc,
  onPreviewAcc,
  inspectorScope,
  onScopeChange,
  locked,
  onMapNavigate,
  onUpdatePlugins,
  onPluginAction,
  onMentionActor,
  activeTab: controlledTab,
  onTabChange,
  activeSubTab: controlledSubTab,
  onSubTabChange,
}: {
  session: Session | null;
  presentation: PresentationView | null;
  showHud: boolean;
  generation: Generation | null;
  inspector: InspectorData | null;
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
  onMapNavigate: (destinationId: string, doorId: string | null, doorState: string | null) => void;
  onUpdatePlugins: (enabled: boolean, modules: Record<string, boolean>) => void;
  onPluginAction: (action: "unlock_skill" | "craft_item" | "equip_item", targetId: string) => void;
  onMentionActor?: (name: string) => void;
  activeTab?: DrawerTab;
  onTabChange?: (next: DrawerTab) => void;
  activeSubTab?: "characters" | "decision" | "acc";
  onSubTabChange?: (next: "characters" | "decision" | "acc") => void;
}) {
  const [internalTab, setInternalTab] = useState<DrawerTab>("scene");
  const drawerTab = controlledTab ?? internalTab;
  const setDrawerTab = (next: DrawerTab) => {
    setInternalTab(next);
    onTabChange?.(next);
  };

  const [internalSubTab, setInternalSubTab] = useState<"characters" | "decision" | "acc">("characters");
  const subTab = controlledSubTab ?? internalSubTab;
  const setSubTab = (next: "characters" | "decision" | "acc") => {
    setInternalSubTab(next);
    onSubTabChange?.(next);
  };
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
    if (inspectorScope === "player" && drawerTab === "inspector") {
      setDrawerTab("scene");
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [inspectorScope]);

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
  const inventory = session?.inventory ?? [];
  const roomItems = session?.room_items ?? [];
  const isPlayerScope = inspectorScope === "player";

  const tabs: { id: DrawerTab; label: string }[] = [
    { id: "scene", label: "Cảnh" },
    { id: "map", label: "Bản đồ" },
    { id: "characters", label: "Nhân vật" },
    { id: "journal", label: "Nhật ký" },
    ...(!isPlayerScope ? [{ id: "inspector" as const, label: "Inspector / ACC" }] : []),
  ];

  return (
    <aside className="inspector-drawer" aria-label="Cảnh và trạng thái">
      <div
        className="drawer-tablist"
        role="tablist"
        aria-label="Ngăn thông tin cảnh"
        onKeyDown={(e) => {
          const order = tabs.map((t) => t.id);
          const idx = order.indexOf(drawerTab);
          const nextMap: Record<string, number> = {
            ArrowRight: (idx + 1) % order.length,
            ArrowLeft: (idx - 1 + order.length) % order.length,
            Home: 0,
            End: order.length - 1,
          };
          const nextIdx = nextMap[e.key];
          if (nextIdx === undefined) return;
          e.preventDefault();
          const nextId = order[nextIdx];
          setDrawerTab(nextId);
          e.currentTarget.querySelector<HTMLElement>(`#drawer-tab-${nextId}`)?.focus();
        }}
      >
        {tabs.map((t) => (
          <button
            key={t.id}
            id={`drawer-tab-${t.id}`}
            type="button"
            role="tab"
            tabIndex={drawerTab === t.id ? 0 : -1}
            aria-selected={drawerTab === t.id}
            aria-controls={drawerTab === t.id ? `drawer-panel-${t.id}` : undefined}
            className={`tab-pill${drawerTab === t.id ? " active" : ""}`}
            onClick={() => setDrawerTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div className="drawer-scroll-body">
        {drawerTab === "scene" && (
          <section
            id="drawer-panel-scene"
            role="tabpanel"
            aria-labelledby="drawer-tab-scene"
            className="drawer-section"
          >
            <header className="drawer-section-head">
              <div className="panel-heading">
                <MapPin size={18} className="section-icon" aria-hidden="true" />
                <h2 id="scene-title" tabIndex={-1}>
                  Cảnh hiện tại
                </h2>
              </div>
            </header>
            <div className="scene-stack" role="region" aria-labelledby="scene-title">
              <div className="location-card">
                <span className="eyebrow">Vị trí của bạn</span>
                <h3>{scene?.location ?? "Chưa vào cảnh"}</h3>
                <p>
                  <Clock3 size={15} aria-hidden="true" />{" "}
                  {scene ? <time dateTime={scene.clock}>{scene.clock}</time> : "Chưa có giờ trong cảnh"}
                </p>
                <span className="location-mark" aria-hidden="true">
                  <MapPin size={50} strokeWidth={1} />
                </span>
              </div>

              <div className="scene-group">
                <h3>
                  <DoorClosed size={16} aria-hidden="true" /> Lối ra
                </h3>
                {scene?.exits.length ? (
                  <ul className="scene-list" role="list">
                    {scene.exits.map((exit) => {
                      const state = doorState(exit);
                      return (
                        <li key={exit.id}>
                          <div>
                            <span>{exit.label}</span>
                            {!isPlayerScope && <small>{exit.door_id || exit.id}</small>}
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
                  <UsersRound size={16} aria-hidden="true" /> Nhân vật ở gần
                </h3>
                {scene?.nearby.length ? (
                  <ul className="actors" role="list">
                    {scene.nearby.map((actor) => (
                      <li key={actor.id}>
                        <CharacterPortrait
                          url={
                            presentation?.characters.find((c) => c.id === actor.id)?.avatar?.url ??
                            null
                          }
                          initial={actor.name[0]?.toLocaleUpperCase("vi") || "·"}
                          name={actor.name}
                          id={actor.id}
                        />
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
                    <Backpack size={16} aria-hidden="true" /> Vật phẩm &amp; Túi đồ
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
            </div>
          </section>
        )}

        {drawerTab === "map" && (
          <div id="drawer-panel-map" role="tabpanel" aria-labelledby="drawer-tab-map">
            <LocationMapPanel
              presentation={presentation}
              locked={locked}
              onNavigate={onMapNavigate}
            />
          </div>
        )}

        {drawerTab === "characters" && (
          <div
            id="drawer-panel-characters"
            role="tabpanel"
            aria-labelledby="drawer-tab-characters"
          >
            <CharactersAndRelationshipsPanel
              presentation={presentation}
              onMentionActor={onMentionActor}
            />
          </div>
        )}

        {drawerTab === "journal" && (
          <div
            id="drawer-panel-journal"
            role="tabpanel"
            aria-labelledby="drawer-tab-journal"
            className="drawer-journal-stack"
          >
            <JournalAndGoalsPanel presentation={presentation} showHud={showHud} />
            <GameplayPluginsPanel
              plugins={presentation?.plugins ?? null}
              locked={locked}
              onUpdatePlugins={onUpdatePlugins}
              onPluginAction={onPluginAction}
            />
          </div>
        )}

        {drawerTab === "inspector" && !isPlayerScope && (
          <div
            id="drawer-panel-inspector"
            role="tabpanel"
            aria-labelledby="drawer-tab-inspector"
            className="drawer-inspector-stack"
          >
            <section className="drawer-section" aria-labelledby="diagnostics-title">
              <header className="drawer-section-head">
                <div className="panel-heading">
                  <Activity size={18} className="section-icon" aria-hidden="true" />
                  <h2 id="diagnostics-title">Chẩn đoán lượt</h2>
                </div>
              </header>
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
            </section>

            <section className="drawer-section" aria-labelledby="live-inspector-title">
              <header className="drawer-section-head">
                <div className="panel-heading">
                  <Brain size={18} className="section-icon" aria-hidden="true" />
                  <h2 id="live-inspector-title">Live Inspector</h2>
                </div>
                <div className="mode-tabs" role="group" aria-label="Góc nhìn Live Inspector">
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
                    className="tab-pill"
                    aria-pressed={false}
                    onClick={() => onScopeChange("player")}
                  >
                    <EyeOff size={13} aria-hidden="true" /> Người chơi
                  </button>
                </div>
              </header>

              {!session ? (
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
                      const idx = order.indexOf(subTab);
                      const indices: Record<string, number> = {
                        ArrowRight: (idx + 1) % order.length,
                        ArrowLeft: (idx - 1 + order.length) % order.length,
                        Home: 0,
                        End: order.length - 1,
                      };
                      const index = indices[e.key];
                      if (index === undefined) return;
                      e.preventDefault();
                      setSubTab(order[index]);
                      e.currentTarget
                        .querySelector<HTMLElement>(`#inspector-tab-${order[index]}`)
                        ?.focus();
                    }}
                  >
                    <button
                      id="inspector-tab-characters"
                      type="button"
                      role="tab"
                      tabIndex={subTab === "characters" ? 0 : -1}
                      aria-controls={subTab === "characters" ? "inspector-panel-characters" : undefined}
                      aria-selected={subTab === "characters"}
                      className={`tab-pill${subTab === "characters" ? " active" : ""}`}
                      onClick={() => setSubTab("characters")}
                    >
                      Nhân vật
                    </button>
                    <button
                      id="inspector-tab-decision"
                      type="button"
                      role="tab"
                      tabIndex={subTab === "decision" ? 0 : -1}
                      aria-controls={subTab === "decision" ? "inspector-panel-decision" : undefined}
                      aria-selected={subTab === "decision"}
                      className={`tab-pill${subTab === "decision" ? " active" : ""}`}
                      onClick={() => setSubTab("decision")}
                    >
                      Quyết định
                    </button>
                    <button
                      id="inspector-tab-acc"
                      type="button"
                      role="tab"
                      tabIndex={subTab === "acc" ? 0 : -1}
                      aria-controls={subTab === "acc" ? "inspector-panel-acc" : undefined}
                      aria-selected={subTab === "acc"}
                      className={`tab-pill${subTab === "acc" ? " active" : ""}`}
                      onClick={() => setSubTab("acc")}
                    >
                      ACC / Lore
                    </button>
                  </div>

                  {subTab === "characters" ? (
                    <div
                      id="inspector-panel-characters"
                      role="tabpanel"
                      aria-labelledby="inspector-tab-characters"
                      className="inspector-stack"
                    >
                      {inspector.characters.map((char) => {
                        const st =
                          characterStatusLabels[char.status ?? "awake"] ??
                          characterStatusLabels.awake;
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
                                    <div
                                      className="meter-fill"
                                      style={{ width: `${Math.round(val * 100)}%` }}
                                    />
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
                                      <span
                                        className={`tag ${g.status === "completed" ? "green" : "neutral"}`}
                                      >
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
                  ) : subTab === "acc" ? (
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
                          <label htmlFor="acc-enabled-toggle" className="checkbox-chip">
                            <input
                              id="acc-enabled-toggle"
                              type="checkbox"
                              checked={accEnabled}
                              disabled={locked}
                              onChange={(event) => setAccEnabled(event.target.checked)}
                            />
                            <span>Bật ACC</span>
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
                            <label className="checkbox-chip">
                              <input
                                type="checkbox"
                                checked={newEntryTargetCog}
                                disabled={locked}
                                onChange={(e) => setNewEntryTargetCog(e.target.checked)}
                              />
                              <span>Cognition</span>
                            </label>
                            <label className="checkbox-chip">
                              <input
                                type="checkbox"
                                checked={newEntryTargetExp}
                                disabled={locked}
                                onChange={(e) => setNewEntryTargetExp(e.target.checked)}
                              />
                              <span>Expression</span>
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
                                  (entry) =>
                                    entry.id === editingEntryId && entry.id === newEntryId.trim()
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
                                  activation:
                                    previous && !changedEntryTrigger
                                      ? previous.activation
                                      : activation,
                                  placement: {
                                    ...previous?.placement,
                                    section: newEntrySection,
                                    priority: newEntryPriority,
                                  },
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
                                        } else if (
                                          act.type === "location" &&
                                          Array.isArray(act.location_ids)
                                        ) {
                                          setNewEntryTriggerType("location");
                                          setNewEntryKeyword(String(act.location_ids[0] ?? ""));
                                        } else if (
                                          act.type === "entity" &&
                                          Array.isArray(act.entity_ids)
                                        ) {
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
                                        setAccEntries((prev) =>
                                          prev.filter((item) => item.id !== entry.id)
                                        )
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
                                  {accPreview.cognition.trace.activated
                                    .slice(0, 6)
                                    .map((t, idx) => (
                                      <li key={`act:${t.id}:${t.actor_id}:${idx}`}>
                                        <span>
                                          ✓ <code>{t.id}</code> → {t.actor_id} ({t.reason})
                                        </span>
                                        <span>{t.tokens_est ?? 0} tok</span>
                                      </li>
                                    ))}
                                  {accPreview.cognition.trace.rejected
                                    .slice(0, 6)
                                    .map((t, idx) => (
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
                          <article
                            key={`${item.npc_id}:${item.intent}`}
                            className="inspector-card"
                          >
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
                              <p className="helper">
                                Bằng chứng <code>{item.evidence_ids.join(", ")}</code>
                              </p>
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
                                  .map(
                                    ([k, v]) => `${metricLabels[k] ?? k} ${v >= 0 ? `+${v}` : v}`
                                  )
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
                              <li key={`${stage}:${index}`}>
                                <code>{stage}</code>
                              </li>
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
                        <StageMetricsRow
                          label="Cognition"
                          data={inspector.last_metrics.cognition}
                        />
                      )}
                      {inspector.last_metrics.expression && (
                        <StageMetricsRow
                          label="Expression"
                          data={inspector.last_metrics.expression}
                        />
                      )}
                      {inspector.last_metrics.budget && (
                        <div className="stage-metric-card">
                          <div className="stage-metric-top">
                            <strong>Budget</strong>
                            <code>
                              cog ~{inspector.last_metrics.budget.cognition_tokens_est ?? 0} tok ·
                              exp ~
                              {inspector.last_metrics.budget.expression_tokens_est ?? 0} tok
                            </code>
                          </div>
                          <p className="helper">
                            Tầng đã cắt: {inspector.last_metrics.budget.trimmed_layers ?? 0} · Tóm
                            tắt dài hạn: {inspector.memory_summaries ?? 0}
                          </p>
                        </div>
                      )}
                      {(inspector.last_knowledge?.knowledge_version ||
                        inspector.knowledge_status) && (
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
                            Thể loại:{" "}
                            {inspector.last_knowledge?.genre ?? inspector.genre ?? "slice_of_life"}{" "}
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
                                        Appraisal <strong>{actorId}</strong>:{" "}
                                        {app.status ?? "unknown"}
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
                              p{inspector.last_acc.profile_version ?? 1} ·{" "}
                              {inspector.last_acc.mode ?? "advanced"}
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
            </section>
          </div>
        )}
      </div>
    </aside>
  );
}
