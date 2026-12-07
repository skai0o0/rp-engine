import { expect, test } from "@playwright/test";
import type { InspectorData, Session } from "../lib/api";

test("debug traces a failed queue without changing the public transcript in either view", async ({ page }) => {
  const sessionId = "queue-diagnostics";
  const session: Session = {
    id: sessionId,
    scenario: "golden",
    branch_id: "main",
    version: 4,
    scene: { location: "Lớp học", clock: "08:00:00", nearby: [], exits: [] },
    messages: [
      { speaker_id: "mai", speaker: "Mai", kind: "action", text: "Mai mở cửa." },
      { speaker_id: "mai", speaker: "Mai", kind: "npc", text: "Mời bạn vào." },
    ],
    branches: [{ id: "main", label: "Gốc", version: 4 }],
    active_generation: null,
    last_generation: {
      id: "failed-attempt",
      status: "failed",
      stage: "failed",
      api_calls: 2,
      can_retry: true,
      can_full_retry: true,
    },
  };
  const inspector: InspectorData = {
    scope: "debug",
    branch_id: session.branch_id,
    version: session.version,
    clock: session.scene.clock,
    characters: [],
    last_decision: [],
    last_attempt: {
      id: "failed-attempt",
      status: "failed",
      stage: "failed",
      api_calls: 2,
      error: "invalid_expression",
      retry_of: "original-attempt",
      retry_mode: "decision",
    },
    last_queue: {
      stop_reason: "queue_empty",
      pending: 0,
      micro_turns: [
        { id: "q5.1", actor_id: "mai", kind: "open", location: "hall", world_clock: 28800, payload: { outcome: "ok" } },
        { id: "q5.2", actor_id: "mai", kind: "npc_say", location: "hall", world_clock: 28800, payload: { caused_by: "q5.1", outcome: "ok" } },
      ],
      skipped: [{ actor_id: "mai", goal_id: "close_door", source_id: "q5.1", reason: "not_selected" }],
    },
    last_metrics: {
      elapsed_ms: 437,
      cognition: { model: "configured-cognition", resolved_model: "reported-cognition", cost_usd: 0, latency_ms: 99, usage: { total_tokens: 23 } },
      expression: { model: "configured-expression", cost_usd: null, latency_ms: 195 },
      decision_provider: {
        requests: 1,
        elapsed_ms: 99,
        batches: [{
          actor_id: "mai",
          revision: 1,
          dependency_depth: 2,
          source_id: "q5.1",
          status: "ok",
          elapsed_ms: 99,
          questions: [
            { kind: "choice", question_id: "action", prompt: "Câu hỏi dành riêng cho Chẩn đoán", options: [{ id: "greet", label: "Chào bạn" }, { id: "wait", label: "Đợi" }] },
          ],
          response: { model_id: "fixture-decision", usage: { input_tokens: 14 }, cost_usd: 0.0001, answers: { action: { probabilities: { greet: 0.8, wait: 0.2 }, selected_id: "greet" } } },
        }],
      },
    },
  };

  await page.addInitScript((id) => localStorage.setItem("rp-workbench-session", id), sessionId);
  let playerInspectorRequests = 0;
  await page.route("**/api/v1/**", async (route) => {
    const url = new URL(route.request().url());
    if (url.pathname === "/api/v1/health") return route.fulfill({ json: { status: "ok", mode: "mock" } });
    if (url.pathname === `/api/v1/sessions/${sessionId}`) return route.fulfill({ json: session });
    if (url.pathname === `/api/v1/sessions/${sessionId}/inspector`) {
      const scope = url.searchParams.get("scope");
      if (scope === "player") playerInspectorRequests += 1;
      return route.fulfill({ json: { ...inspector, scope } });
    }
    return route.fulfill({ status: 404, json: { detail: { code: "not_found" } } });
  });

  await page.goto("/");
  const log = page.getByRole("group", { name: "Nhật ký đã ghi nhận" });
  const debug = page.getByRole("region", { name: "Live Inspector" });
  await debug.getByRole("tab", { name: "Quyết định" }).click();
  const attempt = debug.getByRole("region", { name: "Chi tiết lần chạy" });
  await expect(attempt).toContainText("Lần chạy thất bại");
  await expect(attempt).toContainText("Thử lại Quyết định (S1) · từ original-attempt");
  await expect(debug.getByText("reported-cognition", { exact: true })).toBeVisible();
  await expect(debug.getByText(/99 ms · \$0\.00$/)).toBeVisible();
  await expect(debug.getByText(/195 ms · Chi phí chưa biết/)).toBeVisible();

  const decision = debug.getByRole("region", { name: "Decision Model" });
  await decision.getByText("Request 1 · mai · Có kết quả").click();
  await expect(decision).toContainText("độ sâu nhân quả 2");
  await expect(decision).toContainText("Câu hỏi dành riêng cho Chẩn đoán");
  await expect(decision).toContainText("greet · 0.8");
  const queue = debug.getByRole("region", { name: "Hàng đợi hành động" });
  await expect(queue).toContainText("chưa được ghi vào thế giới");
  await expect(queue.locator("ol > li")).toHaveText([/q5\.1 · mai · open/, /q5\.2 · mai · npc_say.*do q5\.1/]);
  await queue.getByText("Bỏ qua 1 ứng viên").click();
  await expect(queue.getByText("not_selected", { exact: true })).toBeVisible();

  // The next failure leaves the branch and state version unchanged.
  session.last_generation!.id = "new-failed-attempt";
  const staleInspector = page.waitForResponse((response) => response.url().endsWith("/inspector?scope=debug"));
  await page.getByRole("button", { name: "Tải lại phiên" }).click();
  await staleInspector;
  await expect(debug.getByText("Đang tải dữ liệu inspector…")).toBeVisible();
  await expect(attempt).toHaveCount(0);

  inspector.last_attempt!.id = "new-failed-attempt";
  await debug.getByRole("button", { name: "Tác giả" }).click();
  await expect(debug.getByRole("tabpanel", { name: "Quyết định" })).toBeVisible();
  await expect(attempt).toHaveCount(0);
  await expect(queue).toHaveCount(0);
  await debug.getByRole("button", { name: "Chẩn đoán" }).click();
  await expect(attempt).toContainText("new-failed-attempt");
  await debug.getByRole("button", { name: "Người chơi" }).click();
  await expect(debug.getByRole("tabpanel", { name: "Quyết định" })).toHaveCount(0);
  await expect(log.getByRole("listitem")).toHaveText([/Mai · Cử chỉ.*Mai mở cửa\./, /Mai.*Mời bạn vào\./]);
  await page.getByRole("button", { name: "Story", exact: true }).click();
  await expect(log.getByRole("listitem")).toHaveText([/Mai · Cử chỉ.*Mai mở cửa\./, /Mai.*Mời bạn vào\./]);
  expect(playerInspectorRequests).toBe(0);
});
