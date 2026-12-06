import { Compass, HeartHandshake, Map as MapIcon, ScrollText, UsersRound } from "lucide-react";
import { useState } from "react";
import type { PresentationView, SuggestedAction } from "../lib/api";
import { characterStatusLabels, scopeLabels } from "../lib/copy";

export function CharacterPortrait({
  url,
  initial,
  name,
  id,
}: {
  url: string | null;
  initial: string;
  name: string;
  id: string;
}) {
  const [failed, setFailed] = useState(false);
  const tone =
    id === "alice" || id === "minh" || id === "minh_thu"
      ? "mint"
      : id === "bella" || id === "linh" || id === "ngoc_anh"
        ? "rose"
        : id === "celine" || id === "khanh" || id === "truc_vy"
          ? "blue"
          : "gold";
  if (url && !failed) {
    return <img src={url} alt={name} className="avatar-img" onError={() => setFailed(true)} />;
  }
  return (
    <span className={`avatar ${tone}`} aria-hidden="true">
      {initial || name.trim()[0]?.toLocaleUpperCase("vi") || "·"}
    </span>
  );
}

export function SuggestedActionsBar({
  actions,
  disabled,
  onPick,
}: {
  actions: SuggestedAction[];
  disabled: boolean;
  onPick: (action: SuggestedAction) => void;
}) {
  if (!actions.length) return null;
  return (
    <div className="suggested-row" role="group" aria-label="Hành động gợi ý">
      {actions.map((act) => (
        <button
          key={act.id}
          type="button"
          className="suggested-chip"
          disabled={disabled}
          onClick={() => onPick(act)}
        >
          {act.label}
        </button>
      ))}
    </div>
  );
}

export function LocationMapPanel({
  presentation,
  locked,
  onNavigate,
}: {
  presentation: PresentationView | null;
  locked: boolean;
  onNavigate: (destinationId: string, doorId: string | null, doorState: string | null) => void;
}) {
  const worldMap = presentation?.world_map;
  if (!presentation || !worldMap) {
    return (
      <section className="drawer-section" aria-labelledby="map-panel-title">
        <header className="drawer-section-head">
          <div className="panel-heading">
            <MapIcon size={18} className="section-icon" aria-hidden="true" />
            <h2 id="map-panel-title">Bản đồ vị trí</h2>
          </div>
        </header>
        <p className="helper">Mở phiên để xem sơ đồ kết nối các phòng.</p>
      </section>
    );
  }

  const coords = new Map<string, { x: number; y: number }>();
  const count = Math.max(1, worldMap.nodes.length);
  worldMap.nodes.forEach((node, idx) => {
    const angle = (idx / count) * Math.PI * 2 - Math.PI / 2;
    coords.set(node.id, {
      x: Math.round(140 + Math.cos(angle) * 85),
      y: Math.round(80 + Math.sin(angle) * 48),
    });
  });

  const exitsByDest = new Map(presentation.scene.exits.map((ex) => [ex.id, ex]));

  return (
    <section className="drawer-section" aria-labelledby="map-panel-title">
      <header className="drawer-section-head">
        <div className="panel-heading">
          <MapIcon size={18} className="section-icon" aria-hidden="true" />
          <h2 id="map-panel-title">Bản đồ vị trí</h2>
        </div>
        <span className="tag neutral">{worldMap.nodes.length} phòng</span>
      </header>
      <div className="map-grid-wrap">
        <svg className="map-svg" viewBox="0 0 280 160" role="group" aria-label="Sơ đồ vị trí">
          {worldMap.edges.map((edge, idx) => {
            const a = coords.get(edge.from);
            const b = coords.get(edge.to);
            if (!a || !b) return null;
            return (
              <line
                key={`${edge.from}-${edge.to}-${idx}`}
                x1={a.x}
                y1={a.y}
                x2={b.x}
                y2={b.y}
                stroke={edge.door_state === "locked" ? "var(--danger)" : "var(--control-border)"}
                strokeWidth="2"
                strokeDasharray={edge.door_state === "open" ? undefined : "4 3"}
              />
            );
          })}
          {worldMap.nodes.map((node) => {
            const pt = coords.get(node.id) ?? { x: 140, y: 80 };
            const adjacentExit = exitsByDest.get(node.id);
            const interactive = !node.current && Boolean(adjacentExit) && !locked;
            return (
              <g
                key={node.id}
                className={interactive ? "map-svg-node interactive" : "map-svg-node"}
                role={interactive ? "button" : undefined}
                tabIndex={interactive ? 0 : undefined}
                aria-label={interactive ? `Mở & đi tới ${node.name}` : undefined}
                onClick={() => {
                  if (interactive && adjacentExit) {
                    onNavigate(adjacentExit.id, adjacentExit.door_id, adjacentExit.door_state);
                  }
                }}
                onKeyDown={(e) => {
                  if (interactive && adjacentExit && (e.key === "Enter" || e.key === " ")) {
                    e.preventDefault();
                    onNavigate(adjacentExit.id, adjacentExit.door_id, adjacentExit.door_state);
                  }
                }}
              >
                <circle
                  cx={pt.x}
                  cy={pt.y}
                  r={node.current ? 15 : 11}
                  fill={node.current ? "var(--gold-surface)" : "var(--surface)"}
                  stroke={node.current ? "var(--gold)" : "var(--control-border)"}
                  strokeWidth="2"
                />
                <text
                  x={pt.x}
                  y={pt.y + 24}
                  textAnchor="middle"
                  fill="var(--ink)"
                  fontSize="10"
                >
                  {node.name}
                </text>
              </g>
            );
          })}
        </svg>
        <div className="map-nodes-list">
          {worldMap.nodes.map((node) => {
            const adjacentExit = exitsByDest.get(node.id);
            const canClick = !node.current && Boolean(adjacentExit);
            return (
              <button
                key={node.id}
                type="button"
                className={`button secondary map-node-btn${node.current ? " active" : ""}`}
                disabled={locked || !canClick}
                onClick={() => {
                  if (adjacentExit) {
                    onNavigate(adjacentExit.id, adjacentExit.door_id, adjacentExit.door_state);
                  }
                }}
              >
                <span>
                  <Compass size={14} aria-hidden="true" /> {node.name}
                  {node.occupants.length > 0 && (
                    <small> · {node.occupants.map((o) => o.name).join(", ")}</small>
                  )}
                </span>
                <span
                  className={`tag ${
                    node.current
                      ? "green"
                      : adjacentExit?.door_state === "locked"
                        ? "danger"
                        : "neutral"
                  }`}
                >
                  {node.current
                    ? "Đang ở đây"
                    : adjacentExit
                      ? adjacentExit.door_state === "locked"
                        ? "Đã khóa"
                        : adjacentExit.door_state === "closed"
                          ? "Mở & vào"
                          : "Đi tới"
                      : "Chưa liền kề"}
                </span>
              </button>
            );
          })}
        </div>
      </div>
    </section>
  );
}

export function CharactersAndRelationshipsPanel({
  presentation,
  onMentionActor,
}: {
  presentation: PresentationView | null;
  onMentionActor?: (name: string) => void;
}) {
  const [selectedCharId, setSelectedCharId] = useState<string | null>(null);
  if (!presentation) {
    return (
      <section className="drawer-section" aria-labelledby="characters-panel-title">
        <header className="drawer-section-head">
          <div className="panel-heading">
            <UsersRound size={18} className="section-icon" aria-hidden="true" />
            <h2 id="characters-panel-title">Nhân vật &amp; Quan hệ</h2>
          </div>
        </header>
        <p className="helper">Mở phiên để xem các nhân vật và mối quan hệ.</p>
      </section>
    );
  }

  const edges = presentation.relationships_graph.edges;
  const selectedChar = presentation.characters.find((c) => c.id === selectedCharId) ?? null;

  return (
    <section className="drawer-section" aria-labelledby="characters-panel-title">
      <header className="drawer-section-head">
        <div className="panel-heading">
          <UsersRound size={18} className="section-icon" aria-hidden="true" />
          <h2 id="characters-panel-title">Nhân vật &amp; Quan hệ</h2>
        </div>
        {presentation.scope !== "player" && (
          <span className="tag neutral">{scopeLabels[presentation.scope]}</span>
        )}
      </header>
      <div className="inspector-stack">
        {presentation.characters.length > 0 && (
          <ul className="character-list" role="list">
            {presentation.characters.map((char) => {
              const st = characterStatusLabels[char.status] ?? characterStatusLabels.unknown;
              return (
                <li key={char.id} className="inspector-card">
                  <div className="inspector-card-head">
                    <div className="inspector-actor">
                      <CharacterPortrait
                        url={char.avatar?.url ?? null}
                        initial={char.avatar?.initial || char.name[0]?.toLocaleUpperCase("vi") || "·"}
                        name={char.name}
                        id={char.id}
                      />
                      <div>
                        <strong>{char.name}</strong>
                        <small className="helper-block">
                          {char.presence === "in_scene"
                            ? "Cùng cảnh"
                            : char.location
                              ? `Ở ${char.location}`
                              : "Ngoài tầm nhìn"}
                        </small>
                      </div>
                    </div>
                    <span className={`tag ${st.tone}`}>{st.label}</span>
                  </div>
                  <div className="character-meta-row">
                    <span className="tag warm">{char.relationship_label}</span>
                    {char.activity && <span className="helper">{char.activity}</span>}
                  </div>
                  <div className="character-actions">
                    <button
                      type="button"
                      className="text-button"
                      onClick={() =>
                        setSelectedCharId((prev) => (prev === char.id ? null : char.id))
                      }
                    >
                      {selectedCharId === char.id ? "Ẩn hồ sơ" : "Xem hồ sơ"}
                    </button>
                    {char.presence === "in_scene" && onMentionActor && (
                      <button
                        type="button"
                        className="text-button"
                        onClick={() => onMentionActor(char.name)}
                      >
                        Gọi @{char.name}
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}

        <div className="inspector-sub">
          <span className="sub-label">Đồ thị quan hệ</span>
          {edges.length > 0 && (
            <svg
              className="rel-graph-svg"
              viewBox="0 0 280 130"
              role="img"
              aria-label="Sơ đồ quan hệ trực quan"
            >
              {edges.map((edge, idx) => {
                const y = Math.round(((idx + 1) / (edges.length + 1)) * 116) + 7;
                return (
                  <g key={edge.target}>
                    <line
                      x1="54"
                      y1="65"
                      x2="204"
                      y2={y}
                      stroke="var(--gold-dim)"
                      strokeWidth="1.6"
                    />
                    <text
                      x="129"
                      y={Math.round((65 + y) / 2) - 4}
                      textAnchor="middle"
                      fill="var(--muted)"
                      fontSize="8.5"
                    >
                      {edge.label}
                    </text>
                    <circle
                      cx="204"
                      cy={y}
                      r="10"
                      fill="var(--surface)"
                      stroke="var(--control-border)"
                      strokeWidth="1.5"
                    />
                    <text x="218" y={y + 3} fill="var(--ink)" fontSize="10">
                      {edge.target_name}
                    </text>
                  </g>
                );
              })}
              <circle
                cx="54"
                cy="65"
                r="13"
                fill="var(--gold-surface)"
                stroke="var(--gold)"
                strokeWidth="2"
              />
              <text x="54" y="68" textAnchor="middle" fill="var(--ink)" fontSize="9.5" fontWeight="600">
                Bạn
              </text>
            </svg>
          )}
          <div className="rel-graph">
            {edges.length > 0 ? (
              edges.map((edge) => (
                <div key={edge.target} className="rel-edge-row">
                  <button
                    type="button"
                    className="text-button"
                    onClick={() =>
                      setSelectedCharId((prev) => (prev === edge.target ? null : edge.target))
                    }
                  >
                    Bạn → <strong>{edge.target_name}</strong>
                  </button>
                  <span className="tag warm">
                    {edge.label}
                    {presentation.scope !== "player" && edge.metrics?.trust !== undefined
                      ? ` · tin ${edge.metrics.trust.toFixed(2)}`
                      : ""}
                  </span>
                </div>
              ))
            ) : (
              <p className="helper">Chưa gặp nhân vật nào trong cảnh hiện tại.</p>
            )}
          </div>
          {selectedChar && (
            <div className="profile-drawer" aria-label={`Hồ sơ ${selectedChar.name}`}>
              <div className="field-top">
                <strong>Hồ sơ: {selectedChar.name}</strong>
                <button
                  type="button"
                  className="text-button"
                  onClick={() => setSelectedCharId(null)}
                >
                  Đóng
                </button>
              </div>
              <span>
                Vị trí: {selectedChar.location ?? "Ngoài tầm nhìn"} · Trạng thái:{" "}
                {(characterStatusLabels[selectedChar.status] ?? characterStatusLabels.unknown).label}
              </span>
              {selectedChar.activity && <span>Hoạt động: {selectedChar.activity}</span>}
              {selectedChar.relationship_mood && (
                <span>Tâm trạng: {selectedChar.relationship_mood}</span>
              )}
            </div>
          )}
        </div>
      </div>
    </section>
  );
}

export function JournalAndGoalsPanel({
  presentation,
  showHud,
}: {
  presentation: PresentationView | null;
  showHud: boolean;
}) {
  if (!presentation) {
    return (
      <section className="drawer-section" aria-labelledby="journal-panel-title">
        <header className="drawer-section-head">
          <div className="panel-heading">
            <HeartHandshake size={18} className="section-icon" aria-hidden="true" />
            <h2 id="journal-panel-title">Quan hệ &amp; Nhật ký</h2>
          </div>
        </header>
        <p className="helper">Mở phiên để xem ký ức và mục tiêu trong câu chuyện.</p>
      </section>
    );
  }

  return (
    <section className="drawer-section" aria-labelledby="journal-panel-title">
      <header className="drawer-section-head">
        <div className="panel-heading">
          <HeartHandshake size={18} className="section-icon" aria-hidden="true" />
          <h2 id="journal-panel-title">Quan hệ &amp; Nhật ký</h2>
        </div>
        {presentation.scope !== "player" && (
          <span className="tag neutral">{scopeLabels[presentation.scope]}</span>
        )}
      </header>
      <div className="inspector-stack">
        {showHud && presentation.quests.length > 0 && (
          <div className="inspector-sub">
            <span className="sub-label">Mục tiêu &amp; Nhiệm vụ</span>
            <ul className="mini-list" role="list">
              {presentation.quests.map((q) => (
                <li key={q.id}>
                  <span>
                    <strong>{q.owner_name}:</strong> {q.text}
                  </span>
                  <span className={`tag ${q.status === "completed" ? "green" : "neutral"}`}>
                    {q.status === "completed" ? "Hoàn thành" : "Đang mở"}
                  </span>
                </li>
              ))}
            </ul>
          </div>
        )}

        <div className="inspector-sub">
          <span className="sub-label">
            <ScrollText size={12} aria-hidden="true" /> Ký ức đã ghi ({presentation.memories.length})
          </span>
          {presentation.memories.length > 0 ? (
            <ul className="mini-list" role="list">
              {presentation.memories.slice(0, 6).map((mem) => (
                <li key={mem.id}>
                  <span>
                    {mem.turn > 0 ? `Lượt ${mem.turn}` : "Khởi đầu"}: {mem.content}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="helper">Chưa có ký ức được bạn chứng kiến.</p>
          )}
        </div>
      </div>
    </section>
  );
}

export function RelationshipAndJournalPanel({
  presentation,
  showHud,
}: {
  presentation: PresentationView | null;
  showHud: boolean;
}) {
  if (!presentation) return null;
  return (
    <>
      <CharactersAndRelationshipsPanel presentation={presentation} />
      <JournalAndGoalsPanel presentation={presentation} showHud={showHud} />
    </>
  );
}
