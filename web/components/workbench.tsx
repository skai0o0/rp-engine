"use client";

import {
  BookOpen,
  Braces,
  CircleAlert,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  PanelRightOpen,
  SlidersHorizontal,
  Sparkles,
  Volume2,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ApiError,
  api,
  errorCopy,
  parseGeneration,
  type AccEntry,
  type AccMode,
  type AccPreview,
  type AccPreset,
  type AssetCreatePayload,
  type AssetRecord,
  type CommunityWorldPackage,
  type Generation,
  type InspectorData,
  type KnowledgeStatus,
  type Mode,
  type PresentationMode,
  type PresentationView,
  type RetryMode,
  type RetryRequest,
  type Scenario,
  type Segment,
  type Session,
  type SessionSummary,
  type TurnRequest,
  type VisibilityScope,
  type WorldCreatePayload,
  type WorldInfo,
} from "../lib/api";
import { scenarios } from "../lib/copy";
import { Timeline } from "./chat-feed";
import { CinematicStage } from "./cinematic-stage";
import { Composer, type QueueItem } from "./composer";
import { CreatorStudioDialog } from "./creator-studio";
import { Inspector, type DrawerTab } from "./inspector-drawer";
import { MobileBottomSheet, MobileDrawer, NpcPresenceStrip } from "./mobile-sheets";
import { SidebarRail } from "./sidebar-rail";
import { SuggestedActionsBar } from "./world-views";

const PRESENTATION_STORAGE_KEY = "rp-workbench-presentation";
const STORAGE_KEY = "rp-workbench-session";
const sessionId = /^[\w-]{1,128}$/;

const DEFAULT_WORLDS: WorldInfo[] = [
  {
    id: "house",
    name: "Ngôi nhà chung",
    scenarios: [
      { id: "golden", label: "Kịch bản vàng" },
      { id: "locked", label: "Cửa bếp bị khóa" },
    ],
  },
];

type Watch = { sid: string; start: Generation };
type Attempt =
  | { kind: "turn"; sid: string; body: TurnRequest }
  | { kind: "retry"; sid: string; gid: string; body: RetryRequest };
type Confirm = { type: "create"; scenario: Scenario } | { type: "switch"; branch: string };

function savedSession() {
  try {
    const value = localStorage.getItem(STORAGE_KEY) ?? sessionStorage.getItem(STORAGE_KEY);
    return value && sessionId.test(value) ? value : null;
  } catch {
    return null;
  }
}

function remember(id: string | null) {
  try {
    if (id) {
      localStorage.setItem(STORAGE_KEY, id);
      sessionStorage.setItem(STORAGE_KEY, id);
    } else {
      localStorage.removeItem(STORAGE_KEY);
      sessionStorage.removeItem(STORAGE_KEY);
    }
  } catch {
    /* The workbench is usable without storage. */
  }
}

export function Workbench() {
  const [session, setSession] = useState<Session | null>(null);
  const [worlds, setWorlds] = useState<WorldInfo[]>(DEFAULT_WORLDS);
  const [knowledgeStatus, setKnowledgeStatus] = useState<KnowledgeStatus | null>(null);
  const [accPresets, setAccPresets] = useState<AccPreset[]>([]);
  const [accPreview, setAccPreview] = useState<{ branchId: string; data: AccPreview } | null>(null);
  const [presentationMode, setPresentationMode] = useState<PresentationMode>("story");
  const [focusReading, setFocusReading] = useState(false);
  const [showHud, setShowHud] = useState(true);
  const [showCinematicStage, setShowCinematicStage] = useState(false);
  const [presentationRev, setPresentationRev] = useState(0);
  const [ttsEnabled, setTtsEnabled] = useState(false);
  const [studioOpen, setStudioOpen] = useState(false);
  const [presentationData, setPresentation] = useState<PresentationView | null>(null);
  const [assets, setAssets] = useState<AssetRecord[]>([]);
  const [communityWorlds, setCommunityWorlds] = useState<CommunityWorldPackage[]>([]);
  const [sessionsList, setSessionsList] = useState<SessionSummary[]>([]);
  const [queue, setQueue] = useState<QueueItem[]>([]);
  const [watch, setWatch] = useState<Watch | null>(null);
  const [generation, setGeneration] = useState<Generation | null>(null);
  const [polling, setPolling] = useState(false);
  const [trackError, setTrackError] = useState(false);
  const [scenario, setScenario] = useState<Scenario>("golden");
  const [mode, setMode] = useState<Mode | "offline" | null>(null);
  const [booting, setBooting] = useState(true);
  const [restorable, setRestorable] = useState<string | null>(null);
  const [busy, setBusy] = useState("");
  const [problem, setProblem] = useState("");
  const [needsRefresh, setNeedsRefresh] = useState(false);
  const [uncertain, setUncertain] = useState<Attempt | null>(null);
  const [confirm, setConfirm] = useState<Confirm | null>(null);
  const [inspector, setInspector] = useState<InspectorData | null>(null);
  const [inspectorScope, setInspectorScope] = useState<VisibilityScope>("player");
  const [clearFreeSignal, setClearFreeSignal] = useState(0);
  const [insertTokenSignal, setInsertTokenSignal] = useState<{ id: number; token: string } | null>(
    null
  );

  // Shell & responsive state
  const [isCompact, setIsCompact] = useState(false);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [leftDrawerOpen, setLeftDrawerOpen] = useState(false);
  const [rightSheetOpen, setRightSheetOpen] = useState(false);
  const [drawerTab, setDrawerTab] = useState<DrawerTab>("scene");
  const [inspectorSubTab, setInspectorSubTab] = useState<"characters" | "decision" | "acc">("characters");
  const [optionsOpen, setOptionsOpen] = useState(false);

  const actionLock = useRef(false);
  const dialog = useRef<HTMLDialogElement>(null);
  const optionsRef = useRef<HTMLDivElement>(null);

  const presentation =
    presentationData?.scope === inspectorScope &&
    presentationData.session_id === session?.id &&
    presentationData.branch_id === session?.branch_id
      ? presentationData
      : null;

  useEffect(() => {
    const mq = window.matchMedia("(max-width: 1023px)");
    const sync = () => {
      setIsCompact(mq.matches);
      if (!mq.matches) {
        setLeftDrawerOpen(false);
        setRightSheetOpen(false);
      }
    };
    sync();
    mq.addEventListener("change", sync);
    return () => mq.removeEventListener("change", sync);
  }, []);

  useEffect(() => {
    if (!optionsOpen) return;
    function onPointerDown(e: MouseEvent) {
      if (optionsRef.current && !optionsRef.current.contains(e.target as Node)) {
        setOptionsOpen(false);
      }
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setOptionsOpen(false);
    }
    document.addEventListener("mousedown", onPointerDown);
    window.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("mousedown", onPointerDown);
      window.removeEventListener("keydown", onKeyDown);
    };
  }, [optionsOpen]);

  const refreshSessionsList = useCallback(async (signal?: AbortSignal) => {
    try {
      const data = await api.sessions(signal);
      if (!signal?.aborted) setSessionsList(data.sessions);
    } catch {
      /* Session listing refreshes lazily when available. */
    }
  }, []);

  const apply = useCallback(
    (fresh: Session) => {
      setSession(fresh);
      setScenario(fresh.scenario);
      setRestorable(fresh.id);
      remember(fresh.id);
      setGeneration(fresh.active_generation ?? fresh.last_generation ?? null);
      setWatch(fresh.active_generation ? { sid: fresh.id, start: fresh.active_generation } : null);
      setPolling(false);
      setTrackError(false);
      setNeedsRefresh(false);
      void refreshSessionsList();
    },
    [refreshSessionsList]
  );

  const checkHealth = useCallback(async (signal?: AbortSignal) => {
    try {
      const info = await api.health(signal);
      if (!signal?.aborted)
        setMode(
          info.status === "ok" && (info.mode === "mock" || info.mode === "live")
            ? info.mode
            : "offline"
        );
    } catch {
      if (!signal?.aborted) setMode("offline");
    }
  }, []);

  useEffect(() => {
    try {
      const savedMode = localStorage.getItem(PRESENTATION_STORAGE_KEY);
      if (savedMode === "adventure" || savedMode === "story") setPresentationMode(savedMode);
    } catch {
      /* Storage optional. */
    }
    const controller = new AbortController();
    void checkHealth(controller.signal);
    void api
      .worlds(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted && res.worlds.length) setWorlds(res.worlds);
      })
      .catch(() => {});
    void api
      .knowledgeStatus(controller.signal)
      .then((status) => {
        if (!controller.signal.aborted) setKnowledgeStatus(status);
      })
      .catch(() => {});
    void api
      .accPresets(controller.signal)
      .then((res) => {
        if (!controller.signal.aborted && res.presets.length) setAccPresets(res.presets);
      })
      .catch(() => {});
    void refreshSessionsList(controller.signal);

    const id = savedSession();
    setRestorable(id);
    if (!id) setBooting(false);
    else
      void api
        .session(id, controller.signal)
        .then((fresh) => {
          if (!controller.signal.aborted) apply(fresh);
        })
        .catch((error: unknown) => {
          if (controller.signal.aborted) return;
          if (error instanceof ApiError && error.status === 404) {
            remember(null);
            setRestorable(null);
          }
          setProblem(errorCopy(error));
        })
        .finally(() => {
          if (!controller.signal.aborted) setBooting(false);
        });
    return () => controller.abort();
  }, [apply, checkHealth, refreshSessionsList]);

  useEffect(() => {
    if (!watch) return;
    const controller = new AbortController();
    let source: EventSource | undefined;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let inFallback = false;
    let terminal = false;
    const { sid, start } = watch;

    function stopStream() {
      source?.close();
      source = undefined;
      clearTimeout(timer);
    }
    async function readCommitted() {
      try {
        const fresh = await api.session(sid, controller.signal);
        if (controller.signal.aborted) return;
        if (fresh.active_generation?.id === start.id) {
          timer = setTimeout(readCommitted, 1_500);
          return;
        }
        apply(fresh);
      } catch {
        if (controller.signal.aborted) return;
        setTrackError(true);
        timer = setTimeout(readCommitted, 3_000);
      }
    }
    function accept(next: Generation) {
      if (controller.signal.aborted || terminal || next.id !== start.id) return;
      setGeneration(next);
      setTrackError(false);
      if (next.status !== "running") {
        terminal = true;
        stopStream();
        void readCommitted();
      }
    }
    async function poll() {
      if (controller.signal.aborted || terminal) return;
      try {
        accept(await api.generation(sid, start.id, controller.signal));
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError && error.status === 404) {
          terminal = true;
          void readCommitted();
          return;
        }
        setTrackError(true);
      }
      if (!controller.signal.aborted && !terminal) timer = setTimeout(poll, 2_500);
    }
    function fallback() {
      if (inFallback || controller.signal.aborted || terminal) return;
      inFallback = true;
      stopStream();
      setPolling(true);
      void poll();
    }
    function event(message: Event) {
      try {
        const next = parseGeneration(JSON.parse((message as MessageEvent<string>).data));
        if (next.id !== start.id) {
          fallback();
          return;
        }
        clearTimeout(timer);
        accept(next);
        if (!terminal) timer = setTimeout(fallback, 15_000);
      } catch {
        fallback();
      }
    }
    if (start.status !== "running") accept(start);
    else if (typeof EventSource === "undefined") fallback();
    else {
      source = new EventSource(api.stream(sid, start.id));
      source.addEventListener("progress", event);
      source.addEventListener("terminal", event);
      source.onerror = fallback;
      timer = setTimeout(fallback, 15_000);
    }
    return () => {
      controller.abort();
      stopStream();
    };
  }, [apply, watch]);

  useEffect(() => {
    if (!session) {
      setPresentation(null);
      setInspector(null);
      setAccPreview(null);
      return;
    }
    const controller = new AbortController();
    void api
      .presentation(session.id, inspectorScope, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setPresentation(data);
      })
      .catch(() => {});

    if (inspectorScope === "player") {
      setInspector(null);
      setAccPreview(null);
      return () => controller.abort();
    }
    void api
      .inspector(session.id, inspectorScope, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) setInspector(data);
      })
      .catch(() => {
        /* Inspector refreshes lazily when available. */
      });
    return () => controller.abort();
  }, [
    session?.id,
    session?.version,
    session?.branch_id,
    session?.genre,
    session?.acc?.profile_version,
    session?.last_generation?.id,
    inspectorScope,
    presentationRev,
  ]);

  const scenarioOptions = worlds.flatMap((w) =>
    w.scenarios.map((s) => ({
      value: s.id,
      worldId: w.id,
      label: w.id === "house" ? s.label : `${w.name} · ${s.label}`,
      shortLabel: s.label,
    }))
  );
  const currentScenarioLabel =
    scenarioOptions.find((opt) => opt.value === session?.scenario)?.shortLabel ??
    (session ? (scenarios[session.scenario] ?? session.scenario) : "");

  const pending = Boolean(watch);
  const writesLocked = booting || Boolean(busy) || pending || Boolean(uncertain) || needsRefresh;

  function insertComposerToken(token: string) {
    setInsertTokenSignal((prev) => ({ id: (prev?.id ?? 0) + 1, token }));
    if (isCompact) setRightSheetOpen(false);
  }

  function openCreatorStudio() {
    setOptionsOpen(false);
    setLeftDrawerOpen(false);
    setStudioOpen(true);
    void Promise.allSettled([
      api.assets().then((r) => setAssets(r.assets)),
      api.communityWorlds().then((r) => setCommunityWorlds(r.packages)),
    ]);
  }

  function run(label: string, operation: () => Promise<void>) {
    if (actionLock.current) return;
    actionLock.current = true;
    setBusy(label);
    setProblem("");
    void operation()
      .catch((error: unknown) => setProblem(errorCopy(error)))
      .finally(() => {
        actionLock.current = false;
        setBusy("");
      });
  }

  function refresh() {
    if (pending || booting) return;
    const id = session?.id ?? restorable;
    run("Đang tải lại…", async () => {
      void checkHealth();
      void refreshSessionsList();
      if (!id) return;
      try {
        apply(await api.session(id));
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) {
          if (session) setNeedsRefresh(false);
          setSession(null);
          setGeneration(null);
          setQueue([]);
          setRestorable(null);
          setUncertain(null);
          remember(null);
        } else if (session) setNeedsRefresh(true);
        throw error;
      }
    });
  }

  function create(next: Scenario) {
    if (writesLocked) return;
    const match = scenarioOptions.find((opt) => opt.value === next);
    run("Đang mở phiên…", async () => {
      const fresh = await api.create(next, match?.worldId);
      setQueue([]);
      apply(fresh);
      setLeftDrawerOpen(false);
      void checkHealth();
    });
  }

  function requestCreate() {
    if (writesLocked) return;
    if (!session) {
      create(scenario);
      return;
    }
    setConfirm({ type: "create", scenario });
    dialog.current?.showModal();
  }

  function switchBranch(branch: string) {
    if (!session || writesLocked || branch === session.branch_id) return;
    const current = session;
    run("Đang mở nhánh…", async () => {
      try {
        const fresh = await api.switch(current.id, {
          branch_id: branch,
          expected_branch_id: current.branch_id,
          expected_state_version: current.version,
        });
        setQueue([]);
        apply(fresh);
      } catch (error) {
        await reconcile(current.id);
        throw error;
      }
    });
  }

  function requestSwitch(branch: string) {
    if (writesLocked || !session || branch === session.branch_id) return;
    if (!queue.length) {
      switchBranch(branch);
      return;
    }
    setConfirm({ type: "switch", branch });
    dialog.current?.showModal();
  }

  function selectSavedSession(targetId: string) {
    if (writesLocked || !targetId || targetId === session?.id) return;
    run("Đang chuyển phiên…", async () => {
      const fresh = await api.session(targetId);
      setQueue([]);
      apply(fresh);
      setLeftDrawerOpen(false);
    });
  }

  function removeSavedSession(targetId: string) {
    if (writesLocked || !targetId) return;
    run("Đang xóa phiên…", async () => {
      await api.deleteSession(targetId);
      if (targetId === session?.id) {
        remember(null);
        setSession(null);
        setGeneration(null);
        setQueue([]);
        setRestorable(null);
        setInspector(null);
      }
      await refreshSessionsList();
    });
  }

  useEffect(() => {
    setAccPreview(null);
  }, [session?.id, session?.branch_id]);

  async function exportCurrentSession(targetId: string) {
    try {
      return await api.exportSession(targetId, inspectorScope);
    } catch (error) {
      setProblem(errorCopy(error));
      return null;
    }
  }

  async function importSavedSession(payload: Record<string, unknown>) {
    const fresh = await api.importSession(payload);
    setQueue([]);
    apply(fresh);
    setLeftDrawerOpen(false);
  }

  function changeGenre(nextGenre: string) {
    if (!session || writesLocked || !nextGenre || nextGenre === (session.genre ?? "slice_of_life"))
      return;
    const current = session;
    run("Đang đổi thể loại…", async () => {
      const fresh = await api.setGenre(current.id, {
        genre: nextGenre,
        expected_branch_id: current.branch_id,
        expected_state_version: current.version,
      });
      apply(fresh);
    });
  }

  function saveAcc(next: {
    enabled: boolean;
    mode: AccMode;
    entries: AccEntry[];
    limits?: Record<string, number>;
  }) {
    if (!session || writesLocked) return;
    const current = session;
    run("Đang lưu cấu hình ACC…", async () => {
      const fresh = await api.updateAcc(current.id, {
        enabled: next.enabled,
        mode: next.mode,
        entries: next.entries,
        ...(next.limits ? { limits: next.limits } : {}),
        expected_branch_id: current.branch_id,
        expected_state_version: current.version,
      });
      apply(fresh);
      setAccPreview(null);
    });
  }

  async function previewAcc(draftText?: string) {
    if (!session) return;
    try {
      const result = await api.previewAcc(session.id, {
        ...(draftText?.trim() ? { draft_text: draftText.trim() } : {}),
        view_scope: inspectorScope,
      });
      setAccPreview({ branchId: session.branch_id, data: result });
    } catch (error) {
      setProblem(errorCopy(error));
    }
  }

  function switchPresentation(nextMode: PresentationMode) {
    setPresentationMode(nextMode);
    try {
      localStorage.setItem(PRESENTATION_STORAGE_KEY, nextMode);
    } catch {
      /* Storage optional. */
    }
  }

  async function refreshWorldsList() {
    const res = await api.worlds();
    if (res.worlds.length) setWorlds(res.worlds);
  }
  async function createCustomWorld(payload: WorldCreatePayload) {
    await api.createWorld(payload);
    await refreshWorldsList();
  }
  async function importCustomWorld(payload: Record<string, unknown>) {
    await api.importWorld(payload);
    await refreshWorldsList();
  }
  async function removeCustomWorld(worldId: string) {
    await api.deleteWorld(worldId);
    await refreshWorldsList();
  }
  async function refreshAssetsList() {
    const res = await api.assets();
    setAssets(res.assets);
  }
  async function refreshCommunityList() {
    const res = await api.communityWorlds();
    setCommunityWorlds(res.packages);
  }
  async function createCustomAsset(payload: AssetCreatePayload) {
    await api.createAsset(payload);
    await refreshAssetsList();
    setPresentationRev((n) => n + 1);
  }
  async function removeCustomAsset(assetId: string) {
    await api.deleteAsset(assetId);
    await refreshAssetsList();
    setPresentationRev((n) => n + 1);
  }
  async function publishCustomWorld(worldId: string, body: Parameters<typeof api.publishWorld>[1]) {
    await api.publishWorld(worldId, body);
    await refreshCommunityList();
  }
  async function installCommunityPackage(packageId: string, customId?: string) {
    await api.installCommunityWorld(packageId, customId);
    await Promise.all([refreshWorldsList(), refreshCommunityList()]);
  }

  function updatePlugins(enabled: boolean, modules: Record<string, boolean>) {
    if (!session || writesLocked) return;
    const current = session;
    run("Đang cập nhật Plugin Phiêu lưu…", async () => {
      const fresh = await api.updatePlugins(current.id, {
        enabled,
        modules,
        expected_branch_id: current.branch_id,
        expected_state_version: current.version,
      });
      apply(fresh);
      setPresentationRev((n) => n + 1);
    });
  }

  function runPluginAction(action: "unlock_skill" | "craft_item" | "equip_item", targetId: string) {
    if (!session || writesLocked) return;
    const current = session;
    run("Đang thực hiện thao tác RPG…", async () => {
      const fresh = await api.pluginAction(current.id, {
        action,
        target_id: targetId,
        expected_branch_id: current.branch_id,
        expected_state_version: current.version,
      });
      apply(fresh);
      setPresentationRev((n) => n + 1);
    });
  }

  async function fetchReplay(sessionIdValue: string, scopeValue: VisibilityScope) {
    return api.replay(sessionIdValue, scopeValue);
  }

  function selectCustomWorld(worldId: string, scenarioId: string) {
    if (writesLocked) return;
    run("Đang mở thế giới…", async () => {
      const fresh = await api.create(scenarioId, worldId);
      setQueue([]);
      apply(fresh);
      setLeftDrawerOpen(false);
      void checkHealth();
    });
  }

  function renameCurrentSession(title: string) {
    if (!session || writesLocked || !title.trim()) return;
    run("Đang đổi tên phiên…", async () => {
      const fresh = await api.renameSession(session.id, title.trim());
      apply(fresh);
    });
  }

  function sendQuickSegments(segments: Segment[]) {
    if (writesLocked || !session || !segments.length) return;
    post({
      kind: "turn",
      sid: session.id,
      body: {
        client_request_id: crypto.randomUUID(),
        expected_state_version: session.version,
        branch_id: session.branch_id,
        segments,
      },
    });
  }

  function handleMapNavigate(destinationId: string, doorId: string | null, doorState: string | null) {
    const segments: Segment[] = [
      ...(doorId && doorState !== "open" ? [{ kind: "open" as const, target: doorId }] : []),
      { kind: "move" as const, target: destinationId },
    ];
    if (isCompact) setRightSheetOpen(false);
    sendQuickSegments(segments);
  }

  async function reconcile(id: string) {
    try {
      apply(await api.session(id));
    } catch {
      setNeedsRefresh(true);
    }
  }

  function post(attempt: Attempt) {
    run(attempt.kind === "turn" ? "Đang gửi lượt…" : "Đang gửi yêu cầu thử lại…", async () => {
      try {
        const next =
          attempt.kind === "turn"
            ? await api.turn(attempt.sid, attempt.body)
            : await api.retry(attempt.sid, attempt.gid, attempt.body);
        setUncertain(null);
        if (attempt.kind === "turn") {
          setQueue([]);
          if ("raw_text" in attempt.body) setClearFreeSignal((n) => n + 1);
        }
        setGeneration(next);
        setWatch({ sid: attempt.sid, start: next });
        setPolling(false);
        setTrackError(false);
      } catch (error) {
        const status = error instanceof ApiError ? error.status : 503;
        if (status >= 500) {
          setUncertain(attempt);
          setProblem(
            "Chưa xác nhận được máy chủ đã nhận yêu cầu. Gửi lại bằng cùng mã yêu cầu để tránh tạo lượt trùng."
          );
        } else {
          setUncertain(null);
          if (status === 409 || status === 404) await reconcile(attempt.sid);
          throw error;
        }
      }
    });
  }

  function send() {
    if (writesLocked || !session || !queue.some((item) => item.segment.kind !== "thought")) return;
    post({
      kind: "turn",
      sid: session.id,
      body: {
        client_request_id: crypto.randomUUID(),
        expected_state_version: session.version,
        branch_id: session.branch_id,
        segments: queue.map((item) => item.segment),
      },
    });
  }

  function sendFreeText(rawText: string, defaultTarget?: string) {
    if (writesLocked || !session || !rawText.replace(/\([^()]*\)/g, "").trim()) return;
    post({
      kind: "turn",
      sid: session.id,
      body: {
        client_request_id: crypto.randomUUID(),
        expected_state_version: session.version,
        branch_id: session.branch_id,
        raw_text: rawText,
        ...(defaultTarget ? { default_target: defaultTarget } : {}),
      },
    });
  }

  function retry(genId?: string, retryMode: RetryMode = "expression", recompileAcc = false) {
    const targetGenId = genId ?? generation?.id;
    const isLatest = !genId || genId === generation?.id;
    if (
      writesLocked ||
      !session ||
      !targetGenId ||
      (isLatest && retryMode === "expression" && !generation?.can_retry) ||
      queue.length
    )
      return;
    post({
      kind: "retry",
      sid: session.id,
      gid: targetGenId,
      body: {
        client_request_id: crypto.randomUUID(),
        expected_state_version: session.version,
        branch_id: session.branch_id,
        mode: retryMode,
        ...(recompileAcc ? { recompile_acc: true } : {}),
      },
    });
  }

  async function editTurn(genId: string, rawText: string, recompileAcc = false) {
    if (writesLocked || !session || !rawText.replace(/\([^()]*\)/g, "").trim() || queue.length)
      return;
    const current = session;
    run("Đang tạo nhánh từ lượt đã sửa…", async () => {
      const next = await api.editTurn(current.id, genId, {
        client_request_id: crypto.randomUUID(),
        expected_state_version: current.version,
        branch_id: current.branch_id,
        raw_text: rawText,
        ...(recompileAcc ? { recompile_acc: true } : {}),
      });
      setUncertain(null);
      setGeneration(next);
      setWatch({ sid: current.id, start: next });
      setPolling(false);
      setTrackError(false);
    });
  }

  function cancelCurrentGeneration() {
    if (!session || !generation || generation.status !== "running") return;
    run("Đang hủy lượt…", async () => {
      await api.cancelGeneration(session.id, generation.id);
    });
  }

  function confirmAction() {
    dialog.current?.close();
    if (confirm?.type === "create") create(confirm.scenario);
    if (confirm?.type === "switch") switchBranch(confirm.branch);
  }

  const modeCopy =
    mode === "mock"
      ? "Mô phỏng"
      : mode === "live"
        ? "Mô hình thật"
        : mode === "offline"
          ? "Mất kết nối"
          : "Đang kết nối";

  const sidebarNode = (
    <SidebarRail
      session={session}
      scenario={scenario}
      scenarioOptions={scenarioOptions}
      onScenarioChange={setScenario}
      onRequestCreate={requestCreate}
      onRefresh={refresh}
      refreshDisabled={booting || Boolean(busy) || pending}
      restorable={restorable}
      writesLocked={writesLocked}
      genres={knowledgeStatus?.genres ?? []}
      onChangeGenre={changeGenre}
      sessionsList={sessionsList}
      onSelectSession={selectSavedSession}
      onRenameSession={renameCurrentSession}
      onDeleteSession={removeSavedSession}
      onExportSession={exportCurrentSession}
      onImportSession={importSavedSession}
      onSwitchBranch={requestSwitch}
      inspectorScope={inspectorScope}
      onScopeChange={setInspectorScope}
      onOpenStudio={openCreatorStudio}
    />
  );

  const inspectorNode = (
    <Inspector
      session={session}
      presentation={presentation}
      showHud={showHud}
      generation={generation}
      inspector={
        inspector?.scope === inspectorScope && inspector.branch_id === session?.branch_id
          ? inspector
          : null
      }
      accPresets={accPresets}
      accPreview={
        accPreview?.data.view_scope === inspectorScope && accPreview.branchId === session?.branch_id
          ? accPreview.data
          : null
      }
      onSaveAcc={saveAcc}
      onPreviewAcc={previewAcc}
      inspectorScope={inspectorScope}
      onScopeChange={setInspectorScope}
      locked={writesLocked}
      onMapNavigate={handleMapNavigate}
      onUpdatePlugins={updatePlugins}
      onPluginAction={runPluginAction}
      onMentionActor={(name) => insertComposerToken(`@${name} `)}
      activeTab={drawerTab}
      onTabChange={setDrawerTab}
      activeSubTab={inspectorSubTab}
      onSubTabChange={setInspectorSubTab}
    />
  );

  const isFocusReading = presentationMode === "story" && focusReading;

  return (
    <div
      className="workbench-root app-shell"
      data-presentation={presentationMode}
      data-focus-reading={isFocusReading ? "true" : "false"}
      data-sidebar-collapsed={sidebarCollapsed ? "true" : "false"}
    >
      <a href="#workbench-title" className="skip-link">
        Đến bàn nhập vai
      </a>

      <header className="topbar">
        <div className="topbar-left">
          {isCompact ? (
            <button
              type="button"
              className="icon-button"
              aria-label="Mở thanh điều hướng"
              aria-expanded={leftDrawerOpen}
              onClick={() => setLeftDrawerOpen(true)}
            >
              <Menu size={19} aria-hidden="true" />
            </button>
          ) : (
            <button
              type="button"
              className="icon-button"
              aria-label={sidebarCollapsed ? "Mở thanh bên" : "Thu gọn thanh bên"}
              aria-expanded={!sidebarCollapsed}
              onClick={() => setSidebarCollapsed((prev) => !prev)}
            >
              {sidebarCollapsed ? (
                <PanelLeftOpen size={18} aria-hidden="true" />
              ) : (
                <PanelLeftClose size={18} aria-hidden="true" />
              )}
            </button>
          )}

          <div className="brand">
            <span className="brand-mark" aria-hidden="true">
              <Braces size={18} />
            </span>
            <span className="brand-name">
              RP <strong>Lab</strong>
            </span>
            <span className="build-version">V0.9</span>
          </div>

          <h1 id="workbench-title" tabIndex={-1} className="topbar-title">
            {session ? currentScenarioLabel : "Phòng nhập vai"}
          </h1>
        </div>

        <div className="topbar-right">
          <div className="mode-tabs" role="group" aria-label="Chế độ hiển thị">
            <button
              type="button"
              className={`tab-pill${presentationMode === "story" ? " active" : ""}`}
              aria-pressed={presentationMode === "story"}
              onClick={() => switchPresentation("story")}
            >
              Story
            </button>
            <button
              type="button"
              className={`tab-pill${presentationMode === "adventure" ? " active" : ""}`}
              aria-pressed={presentationMode === "adventure"}
              onClick={() => switchPresentation("adventure")}
            >
              Adventure
            </button>
          </div>

          <span
            className={`tag connection topbar-connection ${
              mode === "offline" ? "danger" : mode ? "green" : "neutral"
            }`}
            role="status"
          >
            <span className="dot" aria-hidden="true" />
            {modeCopy}
          </span>

          <div className="options-menu-wrap" ref={optionsRef}>
            <button
              type="button"
              className={`icon-button${optionsOpen ? " active" : ""}`}
              aria-label="Tùy chọn"
              aria-expanded={optionsOpen}
              aria-haspopup="menu"
              onClick={() => setOptionsOpen((prev) => !prev)}
            >
              <SlidersHorizontal size={18} aria-hidden="true" />
            </button>
            {optionsOpen && (
              <div className="options-popover" role="menu" aria-label="Tùy chọn giao diện">
                <div className="options-popover-status">
                  <span
                    className={`tag connection ${
                      mode === "offline" ? "danger" : mode ? "green" : "neutral"
                    }`}
                  >
                    <span className="dot" aria-hidden="true" />
                    {modeCopy}
                  </span>
                </div>
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={showHud}
                  aria-pressed={showHud}
                  className={`tab-pill options-item${showHud ? " active" : ""}`}
                  onClick={() => setShowHud((prev) => !prev)}
                >
                  HUD Mục tiêu
                </button>
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={showCinematicStage}
                  aria-pressed={showCinematicStage}
                  className={`tab-pill options-item${showCinematicStage ? " active" : ""}`}
                  onClick={() => setShowCinematicStage((prev) => !prev)}
                >
                  Sân khấu VN
                </button>
                {presentationMode === "story" && (
                  <button
                    type="button"
                    role="menuitemcheckbox"
                    aria-checked={focusReading}
                    aria-pressed={focusReading}
                    className={`tab-pill options-item${focusReading ? " active" : ""}`}
                    onClick={() => setFocusReading((prev) => !prev)}
                  >
                    <BookOpen size={14} aria-hidden="true" /> Đọc tập trung
                  </button>
                )}
                <button
                  type="button"
                  role="menuitemcheckbox"
                  aria-checked={ttsEnabled}
                  aria-pressed={ttsEnabled}
                  className={`tab-pill options-item${ttsEnabled ? " active" : ""}`}
                  onClick={() => setTtsEnabled((prev) => !prev)}
                >
                  <Volume2 size={14} aria-hidden="true" /> Giọng đọc
                </button>
                <button
                  type="button"
                  role="menuitem"
                  className="tab-pill options-item"
                  onClick={openCreatorStudio}
                >
                  <Sparkles size={14} aria-hidden="true" /> Creator Studio
                </button>
              </div>
            )}
          </div>

          {isCompact && (
            <button
              type="button"
              className="icon-button"
              aria-label="Mở bảng cảnh"
              aria-expanded={rightSheetOpen}
              onClick={() => setRightSheetOpen(true)}
            >
              <PanelRightOpen size={19} aria-hidden="true" />
            </button>
          )}
        </div>
      </header>

      <div className="app-body">
        {!isCompact && !sidebarCollapsed && !isFocusReading && (
          <aside className="sidebar-rail" aria-label="Điều hướng và phiên">
            {sidebarNode}
          </aside>
        )}

        <main className="center-workspace">
          {(booting || busy || problem || trackError || needsRefresh || uncertain) && (
            <div className="workspace-banners">
              <div className="chat-column">
                {(booting || busy) && (
                  <p className="workspace-status" role="status">
                    {busy || "Đang khôi phục phiên…"}
                  </p>
                )}
                {(problem || trackError || needsRefresh || uncertain) && (
                  <div className="notice">
                    <p role="alert">
                      <CircleAlert size={18} aria-hidden="true" />
                      <span>
                        {problem ||
                          (trackError
                            ? "Tạm mất kết nối trong lúc đồng bộ. Hệ thống sẽ kiểm tra lại tự động."
                            : needsRefresh
                              ? "Hãy tải lại phiên trước khi gửi thêm thay đổi."
                              : "Yêu cầu trước chưa được xác nhận.")}
                      </span>
                    </p>
                    {uncertain && (
                      <button
                        type="button"
                        className="button secondary"
                        disabled={Boolean(busy) || pending}
                        onClick={() => post(uncertain)}
                      >
                        Gửi lại yêu cầu
                      </button>
                    )}
                    {needsRefresh && !pending && !uncertain && (
                      <button
                        type="button"
                        className="button secondary"
                        disabled={Boolean(busy)}
                        onClick={refresh}
                      >
                        Tải lại phiên
                      </button>
                    )}
                  </div>
                )}
              </div>
            </div>
          )}

          <Timeline
            session={session}
            presentationMode={presentationMode}
            presentation={presentation}
            inspectorScope={inspectorScope}
            ttsEnabled={ttsEnabled}
            generation={generation}
            tracking={pending}
            polling={polling}
            locked={writesLocked || Boolean(queue.length)}
            currentScenarioLabel={currentScenarioLabel}
            onQuickStart={requestCreate}
            headerAddon={
              showCinematicStage && session && presentation?.cinematic ? (
                <CinematicStage
                  session={session}
                  cinematic={presentation.cinematic}
                  chapter={presentation.chapter}
                  scope={inspectorScope}
                  ttsEnabled={ttsEnabled}
                  onToggleTts={() => setTtsEnabled((prev) => !prev)}
                  onFetchReplay={fetchReplay}
                />
              ) : null
            }
            footerAddon={
              session && presentation && presentation.suggested_actions.length > 0 ? (
                <div className="suggested-dock">
                  <SuggestedActionsBar
                    actions={presentation.suggested_actions}
                    disabled={writesLocked}
                    onPick={(act) => sendQuickSegments([act.segment])}
                  />
                </div>
              ) : null
            }
            onRetry={retry}
            onEditTurn={editTurn}
            onCancel={cancelCurrentGeneration}
            cancelDisabled={Boolean(busy)}
            onSwitchBranch={requestSwitch}
          />

          {isCompact && session && session.scene.nearby.length > 0 && (
            <NpcPresenceStrip
              actors={session.scene.nearby}
              disabled={writesLocked}
              onInsertToken={insertComposerToken}
            />
          )}

          <Composer
            key={`${session?.id}:${session?.branch_id}`}
            session={session}
            queue={queue}
            onQueue={setQueue}
            onSend={send}
            onSendFreeText={sendFreeText}
            clearFreeSignal={clearFreeSignal}
            insertTokenSignal={insertTokenSignal}
            disabled={!session || writesLocked}
          />
        </main>

        {!isCompact && !isFocusReading && (
          <div className="inspector-rail">{inspectorNode}</div>
        )}
      </div>

      {isCompact && (
        <>
          <MobileDrawer
            open={leftDrawerOpen}
            title="Điều hướng & Phiên"
            onClose={() => setLeftDrawerOpen(false)}
          >
            {sidebarNode}
          </MobileDrawer>
          <MobileBottomSheet
            open={rightSheetOpen}
            title="Cảnh & Nhật ký"
            onClose={() => setRightSheetOpen(false)}
          >
            {inspectorNode}
          </MobileBottomSheet>
        </>
      )}

      <CreatorStudioDialog
        open={studioOpen}
        onClose={() => setStudioOpen(false)}
        worlds={worlds}
        activeWorldId={session?.world_id ?? presentation?.world_id ?? "house"}
        assets={assets}
        onCreateAsset={createCustomAsset}
        onDeleteAsset={removeCustomAsset}
        communityWorlds={communityWorlds}
        onPublishWorld={publishCustomWorld}
        onInstallCommunityWorld={installCommunityPackage}
        onCreateWorld={createCustomWorld}
        onExportWorld={api.exportWorld}
        onImportWorld={importCustomWorld}
        onDeleteWorld={removeCustomWorld}
        onSelectCustomWorld={selectCustomWorld}
      />

      <dialog
        ref={dialog}
        className="confirm-dialog"
        aria-labelledby="confirm-title"
        aria-describedby="confirm-description"
        onClose={() => setConfirm(null)}
      >
        <h2 id="confirm-title">
          {confirm?.type === "switch" ? "Đổi nhánh câu chuyện?" : "Mở phiên mới?"}
        </h2>
        <p id="confirm-description">
          {confirm?.type === "switch"
            ? "Hàng đợi hiện tại sẽ được xóa. Nhật ký của nhánh cũ vẫn được giữ."
            : `Phiên hiện tại vẫn được lưu trên máy chủ. Bàn nhập vai sẽ mở ${
                confirm?.type === "create"
                  ? (
                      scenarioOptions.find((o) => o.value === confirm.scenario)?.shortLabel ??
                      scenarios[confirm.scenario] ??
                      confirm.scenario
                    ).toLocaleLowerCase("vi")
                  : "kịch bản đã chọn"
              }${queue.length ? " và xóa hàng đợi hiện tại" : ""}.`}
        </p>
        <div className="dialog-actions">
          <button
            type="button"
            className="button secondary"
            onClick={() => dialog.current?.close()}
            autoFocus
          >
            Quay lại
          </button>
          <button type="button" className="button primary" onClick={confirmAction}>
            {confirm?.type === "switch" ? "Đổi nhánh" : "Mở phiên mới"}
          </button>
        </div>
      </dialog>
    </div>
  );
}
