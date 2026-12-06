import { Award, Compass, Hammer, Shield, Sparkles, Swords } from "lucide-react";
import { useState } from "react";
import type { GameplayPluginsView, PluginModuleId } from "../lib/api";

const moduleLabels: { id: PluginModuleId; label: string }[] = [
  { id: "progression", label: "XP & Cấp độ" },
  { id: "skills", label: "Kỹ năng" },
  { id: "quests", label: "Nhiệm vụ" },
  { id: "achievements", label: "Thành tựu" },
  { id: "economy", label: "Kinh tế & Trang bị" },
  { id: "crafting", label: "Chế tác" },
  { id: "factions", label: "Phe phái" },
];

const slotLabels: Record<string, string> = {
  weapon: "Vũ khí",
  armor: "Trang phục",
  accessory: "Phụ kiện",
  tool: "Dụng cụ",
  charm: "Bùa hộ mệnh",
};

export function GameplayPluginsPanel({
  plugins,
  locked,
  onUpdatePlugins,
  onPluginAction,
}: {
  plugins: GameplayPluginsView | null;
  locked: boolean;
  onUpdatePlugins: (enabled: boolean, modules: Record<string, boolean>) => void;
  onPluginAction: (
    action: "unlock_skill" | "craft_item" | "equip_item",
    targetId: string
  ) => void;
}) {
  const [tab, setTab] = useState<"progress" | "quests" | "crafting">("progress");
  const enabled = Boolean(plugins?.enabled);
  const currentModules: Record<PluginModuleId, boolean> = plugins?.modules ?? {
    progression: false,
    skills: false,
    quests: false,
    achievements: false,
    economy: false,
    crafting: false,
    factions: false,
  };

  function toggleMaster() {
    if (locked) return;
    if (!enabled) {
      const anyActive = Object.values(currentModules).some(Boolean);
      const nextModules = anyActive
        ? currentModules
        : {
            progression: true,
            skills: true,
            quests: true,
            achievements: true,
            economy: true,
            crafting: true,
            factions: true,
          };
      onUpdatePlugins(true, nextModules);
    } else {
      onUpdatePlugins(false, currentModules);
    }
  }

  function toggleModule(mod: PluginModuleId, checked: boolean) {
    if (locked) return;
    onUpdatePlugins(enabled, { ...currentModules, [mod]: checked });
  }

  const g = plugins?.state;
  const exploration = plugins?.exploration ?? { discovered: 1, total: 1, percent: 100 };
  const xpPct = g ? Math.min(100, Math.round((g.xp / Math.max(1, g.next_level_xp)) * 100)) : 0;

  return (
    <section className="drawer-section" aria-labelledby="gameplay-plugins-title">
      <header className="drawer-section-head">
        <div className="panel-heading">
          <Swords size={18} className="section-icon" aria-hidden="true" />
          <h2 id="gameplay-plugins-title">Plugin Phiêu lưu (RPG)</h2>
        </div>
        <span className={`tag ${enabled ? "green" : "neutral"}`}>
          {enabled ? "Đang bật" : "Tắt · Tùy chọn"}
        </span>
      </header>
      <div className="inspector-stack">
        <div className="session-actions">
          <button
            type="button"
            className={`tab-pill${enabled ? " active" : ""}`}
            aria-pressed={enabled}
            disabled={locked || !plugins}
            onClick={toggleMaster}
          >
            <Sparkles size={13} aria-hidden="true" />
            {enabled ? "Tắt Plugin RPG" : "Bật Plugin RPG"}
          </button>
        </div>

        {!enabled || !plugins || !g ? (
          <p className="helper">
            Tùy chọn mở rộng cho chế độ Phiêu lưu (XP, Kỹ năng, Nhiệm vụ, Thành tựu, Chế tác, Danh
            tiếng). Không ảnh hưởng Slice-of-Life.
          </p>
        ) : (
          <div className="inspector-stack">
            <div className="plugin-modules-grid" role="group" aria-label="Bật tắt mô-đun RPG">
              {moduleLabels.map((m) => (
                <label key={m.id} className="plugin-module-chip">
                  <input
                    type="checkbox"
                    checked={Boolean(currentModules[m.id])}
                    disabled={locked}
                    onChange={(e) => toggleModule(m.id, e.target.checked)}
                  />
                  <span>{m.label}</span>
                </label>
              ))}
            </div>

            <div
              className="mode-tabs"
              role="tablist"
              aria-label="Chức năng Plugin Phiêu lưu"
              onKeyDown={(e) => {
                const order: ("progress" | "quests" | "crafting")[] = [
                  "progress",
                  "quests",
                  "crafting",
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
                id="plugin-tab-progress"
                type="button"
                role="tab"
                aria-selected={tab === "progress"}
                aria-controls={tab === "progress" ? "plugin-panel-progress" : undefined}
                className={`tab-pill${tab === "progress" ? " active" : ""}`}
                onClick={() => setTab("progress")}
              >
                Tiến trình &amp; Kỹ năng
              </button>
              <button
                id="plugin-tab-quests"
                type="button"
                role="tab"
                aria-selected={tab === "quests"}
                aria-controls={tab === "quests" ? "plugin-panel-quests" : undefined}
                className={`tab-pill${tab === "quests" ? " active" : ""}`}
                onClick={() => setTab("quests")}
              >
                Nhiệm vụ &amp; Thành tựu
              </button>
              <button
                id="plugin-tab-crafting"
                type="button"
                role="tab"
                aria-selected={tab === "crafting"}
                aria-controls={tab === "crafting" ? "plugin-panel-crafting" : undefined}
                className={`tab-pill${tab === "crafting" ? " active" : ""}`}
                onClick={() => setTab("crafting")}
              >
                Chế tác &amp; Phe phái
              </button>
            </div>

            {tab === "progress" && (
              <div
                id="plugin-panel-progress"
                role="tabpanel"
                aria-labelledby="plugin-tab-progress"
                className="inspector-stack"
              >
                <div className="inspector-card">
                  <div className="plugin-stat-row">
                    <strong>Cấp {g.level}</strong>
                    <span className="tag warm">
                      {g.xp}/{g.next_level_xp} XP
                    </span>
                    <span className="tag green">{g.skill_points} điểm kỹ năng</span>
                  </div>
                  <div className="meter-row">
                    <div className="meter-label">
                      <span>Kinh nghiệm</span>
                      <span>{xpPct}%</span>
                    </div>
                    <div className="meter-track">
                      <div className="meter-fill" style={{ width: `${xpPct}%` }} />
                    </div>
                  </div>
                  <div className="meter-row">
                    <div className="meter-label">
                      <span>
                        <Compass size={12} aria-hidden="true" /> Khám phá bản đồ
                      </span>
                      <span>
                        {exploration.discovered}/{exploration.total} ({exploration.percent}%)
                      </span>
                    </div>
                    <div className="meter-track">
                      <div
                        className="meter-fill"
                        style={{ width: `${Math.min(100, exploration.percent)}%` }}
                      />
                    </div>
                  </div>
                </div>

                <div className="inspector-sub">
                  <span className="sub-label">Cây kỹ năng ({g.unlocked_skills.length}/{plugins.catalogs.skills.length})</span>
                  {plugins.catalogs.skills.map((skill) => {
                    const owned = g.unlocked_skills.includes(skill.id);
                    const prereqMet = skill.requires.every((r) => g.unlocked_skills.includes(r));
                    const canUnlock =
                      !locked &&
                      Boolean(currentModules.skills) &&
                      !owned &&
                      prereqMet &&
                      g.skill_points >= skill.cost;
                    return (
                      <div key={skill.id} className="skill-card">
                        <div className="inspector-card-head">
                          <strong>{skill.name}</strong>
                          {owned ? (
                            <span className="tag green">Đã mở</span>
                          ) : (
                            <button
                              type="button"
                              className="button secondary"
                              aria-label={`Mở khóa ${skill.name}`}
                              disabled={!canUnlock}
                              onClick={() => onPluginAction("unlock_skill", skill.id)}
                            >
                              Mở khóa ({skill.cost} điểm)
                            </button>
                          )}
                        </div>
                        <p className="helper">{skill.description}</p>
                        <small className="field-hint">
                          {skill.bonus}
                          {skill.requires.length > 0
                            ? ` · Yêu cầu: ${skill.requires.join(", ")}`
                            : ""}
                        </small>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {tab === "quests" && (
              <div
                id="plugin-panel-quests"
                role="tabpanel"
                aria-labelledby="plugin-tab-quests"
                className="inspector-stack"
              >
                <div className="inspector-sub">
                  <span className="sub-label">Nhiệm vụ Phiêu lưu</span>
                  {g.quests.map((q) => (
                    <div key={q.id} className="inspector-card">
                      <div className="inspector-card-head">
                        <strong>{q.title}</strong>
                        <span className={`tag ${q.status === "completed" ? "green" : "warm"}`}>
                          {q.status === "completed" ? "Hoàn thành" : "Đang làm"}
                        </span>
                      </div>
                      <small className="field-hint">
                        Thưởng: +{q.reward_xp} XP · +{q.reward_currency} {g.currency_name}
                      </small>
                    </div>
                  ))}
                </div>

                <div className="inspector-sub">
                  <span className="sub-label">
                    <Award size={12} aria-hidden="true" /> Thành tựu ({g.achievements.length}/
                    {plugins.catalogs.achievements.length})
                  </span>
                  {plugins.catalogs.achievements.map((ach) => {
                    const earned = g.achievements.some((a) => a.id === ach.id);
                    return (
                      <div key={ach.id} className="stage-metric-card">
                        <div className="stage-metric-top">
                          <strong>{ach.name}</strong>
                          <span className={`tag ${earned ? "green" : "neutral"}`}>
                            {earned ? "Đã đạt" : "Chưa mở"}
                          </span>
                        </div>
                        <small className="helper">{ach.description}</small>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {tab === "crafting" && (
              <div
                id="plugin-panel-crafting"
                role="tabpanel"
                aria-labelledby="plugin-tab-crafting"
                className="inspector-stack"
              >
                <div className="inspector-card">
                  <div className="plugin-stat-row">
                    <strong>
                      {g.currency} {g.currency_name}
                    </strong>
                    <span className="tag neutral">
                      Đã chế tác: {g.crafted_items.length} món
                    </span>
                  </div>
                  <div className="pill-wrap">
                    {Object.entries(g.equipment).map(([slot, equippedId]) => (
                      <span key={slot} className="tag neutral">
                        {slotLabels[slot] ?? slot}: {equippedId ?? "Trống"}
                      </span>
                    ))}
                  </div>
                </div>

                <div className="inspector-sub">
                  <span className="sub-label">
                    <Hammer size={12} aria-hidden="true" /> Công thức chế tác
                  </span>
                  {plugins.catalogs.recipes.map((recipe) => {
                    const crafted = g.crafted_items.includes(recipe.id);
                    const equipped = g.equipment[recipe.slot] === recipe.id;
                    const canCraft =
                      !locked && Boolean(currentModules.crafting) && g.currency >= recipe.cost_currency;
                    return (
                      <div key={recipe.id} className="recipe-card">
                        <div className="inspector-card-head">
                          <strong>{recipe.name}</strong>
                          <span className="tag warm">
                            {recipe.cost_currency} {g.currency_name}
                          </span>
                        </div>
                        <p className="helper">{recipe.description}</p>
                        <small className="field-hint">{recipe.effect}</small>
                        <div className="session-actions">
                          <button
                            type="button"
                            className="button secondary"
                            aria-label={`Chế tác ${recipe.name}`}
                            disabled={!canCraft}
                            onClick={() => onPluginAction("craft_item", recipe.id)}
                          >
                            Chế tác
                          </button>
                          {crafted && (
                            <button
                              type="button"
                              className="button secondary"
                              aria-label={
                                equipped
                                  ? `Đang trang bị ${recipe.name}`
                                  : `Trang bị ${recipe.name}`
                              }
                              disabled={locked || equipped}
                              onClick={() => onPluginAction("equip_item", recipe.id)}
                            >
                              {equipped ? "Đang trang bị" : "Trang bị"}
                            </button>
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>

                <div className="inspector-sub">
                  <span className="sub-label">
                    <Shield size={12} aria-hidden="true" /> Danh tiếng Phe phái
                  </span>
                  {Object.entries(g.factions).map(([fid, f]) => (
                    <div key={fid} className="meter-row">
                      <div className="meter-label">
                        <span>{f.name}</span>
                        <span>{f.reputation}/100</span>
                      </div>
                      <div className="meter-track">
                        <div
                          className="meter-fill"
                          style={{ width: `${Math.min(100, Math.max(0, f.reputation))}%` }}
                        />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  );
}
