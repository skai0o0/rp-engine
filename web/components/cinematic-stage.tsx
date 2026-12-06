import {
  Clapperboard,
  Image as ImageIcon,
  Pause,
  Play,
  SkipBack,
  SkipForward,
  Sparkles,
  Square,
  Volume2,
  VolumeX,
  X,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type {
  CinematicStageCast,
  CinematicStageView,
  PresentationView,
  ReplayFrame,
  ReplayResponse,
  Session,
  VisibilityScope,
} from "../lib/api";
import { messageKindLabels, timeOfDayLabels } from "../lib/copy";

const expressionLabels: Record<string, string> = {
  neutral: "Bình thản",
  warm: "Ấm áp",
  tense: "Căng thẳng",
  concerned: "Lo lắng",
  curious: "Tò mò",
  sleeping: "Đang ngủ",
};

function speakCharacterLine(
  text: string,
  profile?: { lang: string; pitch: number; rate: number }
) {
  if (typeof window === "undefined" || !("speechSynthesis" in window)) return;
  const cleaned = text.trim();
  if (!cleaned) return;
  try {
    window.speechSynthesis.cancel();
    const utter = new SpeechSynthesisUtterance(cleaned);
    utter.lang = profile?.lang || "vi-VN";
    utter.pitch = typeof profile?.pitch === "number" ? profile.pitch : 1.0;
    utter.rate = typeof profile?.rate === "number" ? profile.rate : 1.0;
    window.speechSynthesis.speak(utter);
  } catch {
    /* Headless or unsupported browsers skip SpeechSynthesis safely. */
  }
}

function stopSpeech() {
  try {
    window.speechSynthesis?.cancel();
  } catch {
    /* Voice remains optional when browser audio is unavailable. */
  }
}

function CastPortrait({ member }: { member: CinematicStageCast }) {
  const [imgFailed, setImgFailed] = useState(false);
  useEffect(() => {
    setImgFailed(false);
  }, [member.portrait_url]);
  const initial = member.name.trim()[0]?.toLocaleUpperCase("vi") || "·";
  if (member.portrait_url && !imgFailed) {
    return (
      <img
        src={member.portrait_url}
        alt={member.name}
        className="stage-portrait-img"
        onError={() => setImgFailed(true)}
      />
    );
  }
  return (
    <span className="stage-portrait-fallback" aria-hidden="true">
      {initial}
    </span>
  );
}

function MemoryCgThumb({ cgUrl, title }: { cgUrl: string | null; title: string }) {
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    setFailed(false);
  }, [cgUrl]);
  if (cgUrl && !failed) {
    return <img src={cgUrl} alt={title} className="memory-cg-img" onError={() => setFailed(true)} />;
  }
  return (
    <div className="memory-cg-placeholder" aria-hidden="true">
      <ImageIcon size={18} />
    </div>
  );
}

export function CinematicStage({
  session,
  cinematic,
  chapter,
  scope,
  ttsEnabled,
  onToggleTts,
  onFetchReplay,
}: {
  session: Session | null;
  cinematic: CinematicStageView | null;
  chapter: PresentationView["chapter"] | null;
  scope: VisibilityScope;
  ttsEnabled: boolean;
  onToggleTts: () => void;
  onFetchReplay: (sessionId: string, scope: VisibilityScope) => Promise<ReplayResponse>;
}) {
  const [bgFailed, setBgFailed] = useState(false);
  const [ambientOn, setAmbientOn] = useState(false);
  const [ambientUnavailable, setAmbientUnavailable] = useState(false);
  const [ambientVol, setAmbientVol] = useState(25);
  const [replayOpen, setReplayOpen] = useState(false);
  const [replayLoading, setReplayLoading] = useState(false);
  const [replayError, setReplayError] = useState("");
  const [replayFrames, setReplayFrames] = useState<ReplayFrame[]>([]);
  const [replayIdx, setReplayIdx] = useState(0);
  const [autoPlay, setAutoPlay] = useState(false);

  const replayDialogRef = useRef<HTMLDialogElement>(null);
  const audioCtxRef = useRef<AudioContext | null>(null);
  const gainNodeRef = useRef<GainNode | null>(null);
  const oscRefs = useRef<OscillatorNode[]>([]);
  const spokenMsgKeyRef = useRef<string>("");

  useEffect(() => {
    setBgFailed(false);
  }, [cinematic?.background_url]);

  // Cleanly stop Web Audio ambient synth when toggled off or unmounted.
  useEffect(() => {
    function stopAmbient() {
      for (const osc of oscRefs.current) {
        try {
          osc.stop();
          osc.disconnect();
        } catch {
          /* Ignore oscillator already stopped. */
        }
      }
      oscRefs.current = [];
      gainNodeRef.current = null;
      if (audioCtxRef.current) {
        try {
          void audioCtxRef.current.close().catch(() => {});
        } catch {
          /* Some browser audio environments are already disconnected. */
        }
        audioCtxRef.current = null;
      }
    }
    if (!ambientOn) {
      stopAmbient();
      return stopAmbient;
    }
    if (typeof window === "undefined") return stopAmbient;
    try {
      const Ctor =
        window.AudioContext ||
        (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext;
      if (!Ctor) {
        setAmbientUnavailable(true);
        setAmbientOn(false);
        return stopAmbient;
      }
      const ctx = new Ctor();
      audioCtxRef.current = ctx;
      const gain = ctx.createGain();
      const filter = ctx.createBiquadFilter();
      filter.type = "lowpass";
      filter.frequency.value = 380;
      gain.gain.value = (ambientVol / 100) * 0.04;
      const oscA = ctx.createOscillator();
      oscA.type = "sine";
      oscA.frequency.value = 174.61;
      const oscB = ctx.createOscillator();
      oscRefs.current = [oscA, oscB];
      oscB.type = "triangle";
      oscB.frequency.value = 261.63;
      oscA.connect(filter);
      oscB.connect(filter);
      filter.connect(gain);
      gain.connect(ctx.destination);
      oscA.start();
      oscB.start();
      gainNodeRef.current = gain;
      setAmbientUnavailable(false);
    } catch {
      stopAmbient();
      setAmbientUnavailable(true);
      setAmbientOn(false);
    }
    return stopAmbient;
  }, [ambientOn]);

  useEffect(() => {
    if (gainNodeRef.current && audioCtxRef.current) {
      try {
        gainNodeRef.current.gain.setTargetAtTime(
          (ambientVol / 100) * 0.04,
          audioCtxRef.current.currentTime,
          0.08
        );
      } catch {
        /* Ignore gain scheduling issues. */
      }
    }
  }, [ambientVol]);

  // Speak newly arrived NPC messages when voice mode is active.
  useEffect(() => {
    if (!ttsEnabled || !session || !cinematic) return;
    const npcIdx = [...session.messages]
      .reverse()
      .findIndex((msg) => msg.kind === "npc");
    if (npcIdx < 0) return;
    const latest = session.messages[session.messages.length - 1 - npcIdx];
    const key = `${session.id}:${session.branch_id}:${session.messages.length}:${latest.speaker_id}:${latest.text.slice(0, 24)}`;
    if (spokenMsgKeyRef.current === key) return;
    spokenMsgKeyRef.current = key;
    const member = cinematic.stage_cast.find((c) => c.id === latest.speaker_id);
    speakCharacterLine(latest.text, member?.voice_profile);
  }, [ttsEnabled, session?.id, session?.branch_id, session?.messages, cinematic]);

  useEffect(() => {
    if (!ttsEnabled) stopSpeech();
    return stopSpeech;
  }, [ttsEnabled]);

  useEffect(() => {
    const el = replayDialogRef.current;
    if (!el) return;
    if (replayOpen && !el.open) el.showModal();
    else if (!replayOpen && el.open) el.close();
  }, [replayOpen]);

  useEffect(() => {
    if (!replayOpen || !autoPlay || replayFrames.length <= 1) return;
    const reduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (reduced) {
      setAutoPlay(false);
      return;
    }
    const timer = setInterval(() => {
      setReplayIdx((prev) => {
        if (prev + 1 >= replayFrames.length) {
          setAutoPlay(false);
          return prev;
        }
        return prev + 1;
      });
    }, 2400);
    return () => clearInterval(timer);
  }, [replayOpen, autoPlay, replayFrames.length]);

  if (!session || !cinematic) return null;

  async function openReplay() {
    if (!session) return;
    setReplayOpen(true);
    setReplayLoading(true);
    setReplayError("");
    setAutoPlay(false);
    setReplayIdx(0);
    try {
      const res = await onFetchReplay(session.id, scope);
      setReplayFrames(res.frames);
    } catch {
      setReplayError("Không thể tải dữ liệu phát lại phân cảnh.");
      setReplayFrames([]);
    } finally {
      setReplayLoading(false);
    }
  }

  function closeReplay() {
    setAutoPlay(false);
    setReplayOpen(false);
  }

  function latestLineForActor(actorId: string, actorName: string) {
    const found = [...(session?.messages ?? [])]
      .reverse()
      .find((m) => m.speaker_id === actorId && m.kind === "npc");
    return found?.text || `Xin chào, tôi là ${actorName}.`;
  }

  const currentFrame = replayFrames[replayIdx] ?? null;

  return (
    <section
      className="panel cinematic-stage"
      aria-labelledby="cinematic-stage-title"
      data-time-of-day={cinematic.time_of_day}
    >
      <div className="stage-backdrop" data-time-of-day={cinematic.time_of_day}>
        {cinematic.background_url && !bgFailed && (
          <img
            src={cinematic.background_url}
            alt={cinematic.location_name}
            className="stage-backdrop-img"
            onError={() => setBgFailed(true)}
          />
        )}
        <div className="stage-backdrop-scrim" aria-hidden="true" />
        <div className="stage-backdrop-content">
          <div className="stage-meta">
            <div>
              <span className="chapter-tag">
                CHƯƠNG {chapter?.number ?? 1} · {timeOfDayLabels[cinematic.time_of_day] ?? cinematic.time_of_day}
              </span>
              <h2 id="cinematic-stage-title" className="stage-title">
                {cinematic.location_name}
              </h2>
              <p className="stage-lighting">{cinematic.lighting}</p>
            </div>
            <div className="stage-toolbar">
              <button
                type="button"
                className={`tab-pill${ambientOn ? " active" : ""}`}
                aria-pressed={ambientOn}
                onClick={() => setAmbientOn((prev) => !prev)}
              >
                {ambientOn ? <Volume2 size={13} aria-hidden="true" /> : <VolumeX size={13} aria-hidden="true" />}
                Âm nền
              </button>
              {ambientUnavailable && <span className="helper" role="status">Âm nền không khả dụng.</span>}
              {ambientOn && (
                <label className="stage-vol-wrap">
                  <span className="sr-only">Âm lượng âm nền</span>
                  <input
                    type="range"
                    aria-label="Âm lượng âm nền"
                    min={0}
                    max={100}
                    value={ambientVol}
                    onChange={(e) => setAmbientVol(Number(e.target.value))}
                  />
                </label>
              )}
              <button
                type="button"
                className={`tab-pill${ttsEnabled ? " active" : ""}`}
                aria-pressed={ttsEnabled}
                onClick={onToggleTts}
              >
                <Volume2 size={13} aria-hidden="true" /> Đọc thoại NPC
              </button>
              <button
                type="button"
                className="tab-pill"
                aria-label="Ngừng đọc"
                onClick={stopSpeech}
              >
                <Square size={12} aria-hidden="true" /> Ngừng đọc
              </button>
              <button type="button" className="tab-pill" onClick={() => void openReplay()}>
                <Clapperboard size={13} aria-hidden="true" /> Phát lại phân cảnh
              </button>
            </div>
          </div>

          <div className="stage-cast-wrap">
            {cinematic.stage_cast.length > 0 ? (
              <ul className="stage-cast" role="list" aria-label="Nhân vật trên sân khấu">
                {cinematic.stage_cast.map((member) => (
                  <li
                    key={member.id}
                    className={`stage-cast-card${member.focus ? " focus" : ""}`}
                  >
                    <div className="stage-portrait">
                      <CastPortrait member={member} />
                    </div>
                    <div className="stage-cast-info">
                      <div className="stage-cast-head">
                        <strong>{member.name}</strong>
                        <span className="tag neutral">
                          {expressionLabels[member.expression] ?? member.expression}
                        </span>
                      </div>
                      <div className="stage-cast-actions">
                        <small>
                          {scope === "player"
                            ? `Âm sắc: ${member.voice_profile.tone}`
                            : `Cao độ ${member.voice_profile.pitch} · ${member.voice_profile.tone}`}
                        </small>
                        <button
                          type="button"
                          className="text-button"
                          aria-label={`Đọc thoại ${member.name}`}
                          onClick={() =>
                            speakCharacterLine(
                              latestLineForActor(member.id, member.name),
                              member.voice_profile
                            )
                          }
                        >
                          Nghe giọng
                        </button>
                      </div>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="stage-empty-note">Không có nhân vật nào khác trong khung cảnh này.</p>
            )}
          </div>
        </div>
      </div>

      {cinematic.memory_cgs.length > 0 && (
        <div className="memory-cg-album" aria-label="Thư viện ký ức CG">
          <span className="sub-label">
            <Sparkles size={12} aria-hidden="true" /> Ký ức đã chứng kiến ({cinematic.memory_cgs.length})
          </span>
          <div className="memory-cg-strip">
            {cinematic.memory_cgs.map((cg) => (
              <article key={cg.id} className="memory-cg-card">
                <MemoryCgThumb cgUrl={cg.cg_url} title={cg.title} />
                <div className="memory-cg-meta">
                  <small>Lượt {cg.turn}</small>
                  <p>{cg.title}</p>
                </div>
              </article>
            ))}
          </div>
        </div>
      )}

      <dialog
        ref={replayDialogRef}
        className="replay-dialog"
        aria-labelledby="replay-title"
        onClose={closeReplay}
      >
        <div className="studio-head">
          <div>
            <span className="tag neutral">Chỉ đọc · Không đổi trạng thái</span>
            <h2 id="replay-title" className="studio-title">
              Phát lại phân cảnh
            </h2>
          </div>
          <button type="button" className="button secondary" onClick={closeReplay}>
            <X size={15} aria-hidden="true" /> Đóng phát lại
          </button>
        </div>

        {replayLoading ? (
          <p className="helper">Đang dựng khung hình phân cảnh…</p>
        ) : replayError ? (
          <p className="inline-error" role="alert">
            {replayError}
          </p>
        ) : currentFrame ? (
          <div className="replay-body">
            <div className="replay-frame-card" data-time-of-day={currentFrame.time_of_day}>
              <div className="stage-metric-top">
                <span className="tag warm">
                  Khung {replayIdx + 1}/{replayFrames.length}
                </span>
                <small>
                  {currentFrame.location} · {currentFrame.lighting}
                </small>
              </div>
              <p className="replay-speaker">
                <strong>{currentFrame.speaker}</strong>{" "}
                <small>({messageKindLabels[currentFrame.kind] ?? currentFrame.kind})</small>
              </p>
              <p className="replay-text">{currentFrame.text}</p>
            </div>
            <div className="replay-controls">
              <button
                type="button"
                className="button secondary"
                disabled={replayIdx <= 0}
                onClick={() => {
                  setAutoPlay(false);
                  setReplayIdx((i) => Math.max(0, i - 1));
                }}
              >
                <SkipBack size={14} aria-hidden="true" /> Khung trước
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={replayFrames.length <= 1}
                onClick={() => setAutoPlay((prev) => !prev)}
              >
                {autoPlay ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}
                {autoPlay ? "Tạm dừng" : "Tự động phát"}
              </button>
              <button
                type="button"
                className="button secondary"
                disabled={replayIdx + 1 >= replayFrames.length}
                onClick={() => {
                  setAutoPlay(false);
                  setReplayIdx((i) => Math.min(replayFrames.length - 1, i + 1));
                }}
              >
                Khung tiếp <SkipForward size={14} aria-hidden="true" />
              </button>
            </div>
          </div>
        ) : (
          <p className="helper">Chưa có khung hình nào trong phiên hiện tại.</p>
        )}
      </dialog>
    </section>
  );
}
