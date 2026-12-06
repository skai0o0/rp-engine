import { expect, test, type APIRequestContext, type Page } from "@playwright/test";
import type { Generation, Message, Session } from "../lib/api";

const fixture = "http://127.0.0.1:38107/__playwright";
const scene = (page: Page) => page.getByRole("region", { name: "Cảnh hiện tại" });
const log = (page: Page) => page.getByRole("group", { name: "Nhật ký đã ghi nhận" });
const status = (page: Page) => page.getByRole("region", { name: "Nhật ký câu chuyện" }).getByRole("status");
const branchPicker = (page: Page) => page.getByLabel("Chọn nhánh");
const cancel = (page: Page) => page.getByRole("button", { name: "Hủy lượt", exact: true });
const turnText = "Tôi xin lỗi chuyện hôm qua. Mẹ tôi phải nhập viện đột xuất nên tôi không đến được.";

async function read<T>(request: APIRequestContext, url: string): Promise<T> {
  const response = await request.get(url);
  expect(response.ok()).toBe(true);
  return response.json();
}

async function control(page: Page, action: string) {
  const response = await page.request.post(`${fixture}/${action}`);
  expect(response.status()).toBe(204);
}

async function checkpoint(page: Page, sessionId: string, generationId: string) {
  return read(page.request, `${fixture}/checkpoints/${sessionId}/${generationId}`);
}

async function snapshot(page: Page, url: string) {
  const [session, exported, { events }] = await Promise.all([
    read<Session>(page.request, url),
    read<{ state: unknown; messages: Message[] }>(page.request, `${url}/export?scope=author`),
    read<{ events: { id: string; turn: number }[] }>(page.request, `${url}/events?scope=author&limit=200`),
  ]);
  const { branch_id, version, branches, scene, turn_history } = session;
  return { branch_id, version, branches, scene, turn_history, exported, events };
}

type Snapshot = Awaited<ReturnType<typeof snapshot>>;

async function submitSample(page: Page, index: number) {
  const structuredTab = page.getByRole("tab", { name: "Có cấu trúc" });
  if ((await structuredTab.getAttribute("aria-selected")) !== "true") {
    await structuredTab.click();
  }
  await page.getByLabel("Lượt mẫu", { exact: true }).selectOption(String(index));
  await page.getByRole("button", { name: "Nạp mẫu" }).click();
  const response = page.waitForResponse((resp) => resp.url().endsWith("/turns") && resp.status() === 202);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  const { id } = await (await response).json();
  return id as string;
}

async function seed(page: Page) {
  await page.goto("/");
  await expect(page.getByText("Mô phỏng", { exact: true })).toBeVisible();
  await page.getByLabel("Kịch bản", { exact: true }).selectOption("golden");
  await page.getByRole("button", { name: "Mở phiên", exact: true }).click();
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();
  const id = await page.evaluate(() => localStorage.getItem("rp-workbench-session"));
  expect(id).toBeTruthy();
  const url = `/api/v1/sessions/${id}`;
  const first = await submitSample(page, 0);
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  const before = await snapshot(page, url);
  expect(before.version).toBe(1);
  return { id: id!, url, first, before };
}

async function unchanged(page: Page, url: string, before: Snapshot) {
  await expect(scene(page).getByRole("heading", { name: before.scene.location })).toBeVisible();
  await expect(scene(page).getByText(before.scene.clock, { exact: true })).toBeVisible();
  await expect(branchPicker(page)).toHaveValue(before.branch_id);
  await expect(log(page).getByRole("listitem")).toHaveCount(before.exported.messages.length);
  await expect(log(page)).not.toContainText(turnText);
  expect(await snapshot(page, url)).toEqual(before);
}

async function expectFailure(page: Page, url: string, generationId: string, expected: string, calls: number) {
  const generation = await read(page.request, `${url}/generations/${generationId}`);
  expect(generation).toMatchObject({ id: generationId, status: "failed", error: expected, api_calls: calls });
  const current = await read<Session>(page.request, url);
  expect(current.active_generation).toBeNull();
  expect(current.last_generation?.id).toBe(generationId);
  return generation;
}

async function committed(page: Page, url: string, before: Snapshot, first: string, last: string) {
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByRole("heading", { name: "Nhà bếp" })).toBeVisible();
  await expect(scene(page).getByText("19:01:00", { exact: true })).toBeVisible();
  await expect(log(page).getByText(turnText, { exact: true })).toHaveCount(1);
  const after = await snapshot(page, url);
  expect(after.version).toBe(before.version + 1);
  expect(after.turn_history?.map((entry) => entry.id)).toEqual([first, last]);
  expect(after.exported.messages.slice(0, before.exported.messages.length)).toEqual(before.exported.messages);
  expect(after.exported.messages.filter((message) => message.text === turnText)).toHaveLength(1);
  expect(after.events.slice(0, before.events.length)).toEqual(before.events);
  expect(after.events.slice(before.events.length).length).toBeGreaterThan(0);
  expect(after.events.slice(before.events.length).every(({ turn }) => turn === 2)).toBe(true);
  expect(new Set(after.events.map((event) => event.id)).size).toBe(after.events.length);
  return after;
}

async function retryAndCheckFork(
  page: Page,
  seedSession: Awaited<ReturnType<typeof seed>>,
  failed: string,
  mode: "full" | "expression",
) {
  const { id, url, first, before } = seedSession;
  const response = page.waitForResponse((resp) => resp.url().endsWith(`/generations/${failed}/retry`) && resp.status() === 202);
  await page.getByRole("button", { name: mode === "full" ? "Thử lại toàn bộ lượt" : "Thử lại lượt", exact: true }).click();
  const accepted = await response;
  expect(accepted.request().postDataJSON()).toMatchObject({ mode, branch_id: before.branch_id, expected_state_version: before.version });
  const { id: retried } = await accepted.json();
  const after = await committed(page, url, before, first, retried);
  expect(after.branch_id).not.toBe(before.branch_id);
  expect(after.branches).toEqual([
    ...before.branches,
    expect.objectContaining({ id: after.branch_id, parent_branch_id: before.branch_id, parent_version: before.version }),
  ]);
  expect(await read<Generation>(page.request, `${url}/generations/${retried}`)).toMatchObject({
    status: "committed", api_calls: mode === "expression" ? 1 : 2,
  });
  expect(await checkpoint(page, id, retried)).toMatchObject({
    retry_of: failed,
    base_branch_id: before.branch_id,
    base_version: before.version,
    committed_version: after.version,
    s2: true,
    reused_s2: mode === "expression",
  });
  await page.reload();
  await expect(branchPicker(page)).toHaveValue(after.branch_id);
  await expect(log(page).getByText(turnText, { exact: true })).toHaveCount(1);
  await branchPicker(page).selectOption(before.branch_id);
  await page.getByRole("button", { name: "Mở nhánh đã chọn" }).click();
  await unchanged(page, url, { ...before, branches: after.branches });
}

test("Cognition timeout preserves the full committed state and supports S0 retry after reload", async ({ page }) => {
  const session = await seed(page);
  await control(page, "arm/cognition_timeout");
  const failed = await submitSample(page, 1);
  await expect(status(page)).toContainText("Hiểu tình huống");
  await expect(status(page)).toContainText("Lượt xử lý quá thời gian cho phép");
  expect(await expectFailure(page, session.url, failed, "timeout", 1)).toMatchObject({ can_retry: false, can_full_retry: true });
  expect(await checkpoint(page, session.id, failed)).toMatchObject({ s1: false, s2: false, committed_version: null });
  await unchanged(page, session.url, session.before);
  await page.reload();
  await expect(status(page)).toContainText("Lượt xử lý quá thời gian cho phép");
  await retryAndCheckFork(page, session, failed, "full");
});

test("cancel at Expression preserves S2 and leaves the original branch untouched", async ({ page }) => {
  const session = await seed(page);
  await control(page, "arm/hold_expression");
  const failed = await submitSample(page, 1);
  await expect(status(page)).toContainText("Tạo phản hồi");
  await unchanged(page, session.url, session.before);
  const cancelled = page.waitForResponse((response) => response.url().endsWith(`/generations/${failed}/cancel`));
  await cancel(page).click();
  expect(await (await cancelled).json()).toMatchObject({ id: failed, status: "failed", error: "cancelled" });
  await expect(status(page)).toContainText("Lượt xử lý đã được hủy theo yêu cầu");
  await control(page, "release");
  expect(await expectFailure(page, session.url, failed, "cancelled", 2)).toMatchObject({ can_retry: true });
  expect(await checkpoint(page, session.id, failed)).toMatchObject({ s1: true, s2: true, committed_version: null });
  await unchanged(page, session.url, session.before);
  await retryAndCheckFork(page, session, failed, "expression");
});

test("reload during Expression reconnects through polling and commits the in-flight turn once", async ({ page }) => {
  const { url, before, first } = await seed(page);
  await control(page, "arm/hold_expression");
  const stream = page.waitForResponse((response) => response.url().endsWith("/stream") && response.ok());
  const generation = await submitSample(page, 1);
  expect((await stream).headers()["content-type"]).toContain("text/event-stream");
  await expect(status(page)).toContainText("Tạo phản hồi");
  await unchanged(page, url, before);

  await page.route(`**/generations/${generation}/stream`, (route) => route.abort("internetdisconnected"));
  const pollUrl = `**/generations/${generation}`;
  await page.route(pollUrl, (route) => route.abort("internetdisconnected"));
  await page.reload();
  const warning = page.getByRole("alert").filter({ hasText: "Tạm mất kết nối trong lúc đồng bộ" });
  await expect(warning).toBeVisible();
  await expect(status(page)).toContainText("Kiểm tra trạng thái định kỳ");
  await unchanged(page, url, before);

  const poll = page.waitForResponse((response) => response.url().endsWith(`/generations/${generation}`) && response.ok());
  await page.unroute(pollUrl);
  expect(await (await poll).json()).toMatchObject({ id: generation, status: "running", stage: "expression" });
  await expect(warning).toBeHidden();
  await control(page, "release");
  const after = await committed(page, url, before, first, generation);
  expect(after.branch_id).toBe(before.branch_id);
  expect(after.branches).toHaveLength(1);
  await page.reload();
  await expect(log(page).getByText(turnText, { exact: true })).toHaveCount(1);
  expect(await snapshot(page, url)).toEqual(after);
});

test("invalid Expression output is rejected without publishing and retries from the same S2", async ({ page }) => {
  const session = await seed(page);
  await control(page, "arm/invalid_expression");
  const failed = await submitSample(page, 1);
  await expect(status(page)).toContainText("Phản hồi không qua kiểm tra");
  const terminal = await expectFailure(page, session.url, failed, "invalid_expression", 2);
  expect(terminal).toMatchObject({ can_retry: true });
  expect(JSON.stringify(terminal)).not.toContain("UNCOMMITTED_MODEL_RESPONSE");
  await expect(page.locator("body")).not.toContainText("UNCOMMITTED_MODEL_RESPONSE");
  expect(await checkpoint(page, session.id, failed)).toMatchObject({ s1: true, s2: true, committed_version: null });
  await unchanged(page, session.url, session.before);
  await retryAndCheckFork(page, session, failed, "expression");
});
