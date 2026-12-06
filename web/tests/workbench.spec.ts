import { expect, test, type Page } from "@playwright/test";

const log = (page: Page) => page.getByRole("group", { name: "Nhật ký đã ghi nhận" });
const status = (page: Page) => page.locator(".timeline-status").getByRole("status");

function isCompactViewport(page: Page) {
  return (page.viewportSize()?.width ?? 1280) < 1024;
}

async function openLeftDrawerIfCompact(page: Page) {
  if (!isCompactViewport(page)) return false;
  const scenarioSelect = page.getByLabel("Kịch bản", { exact: true });
  if (!(await scenarioSelect.isVisible())) {
    await page.getByRole("button", { name: "Mở thanh điều hướng" }).click();
    await expect(scenarioSelect).toBeVisible();
  }
  return true;
}

async function closeLeftDrawerIfOpen(page: Page) {
  const closeBtn = page.getByRole("button", { name: "Đóng Điều hướng & Phiên" });
  if (await closeBtn.isVisible()) await closeBtn.click();
}

async function openRightTab(
  page: Page,
  tabName: "Cảnh" | "Bản đồ" | "Nhân vật" | "Nhật ký" | "Inspector / ACC"
) {
  if (isCompactViewport(page)) {
    const dialog = page.getByRole("dialog", { name: "Cảnh & Nhật ký" });
    if (!(await dialog.isVisible())) {
      await page.getByRole("button", { name: "Mở bảng cảnh" }).click();
      await expect(dialog).toBeVisible();
    }
  }
  await page.getByRole("tab", { name: tabName, exact: true }).click();
}

async function closeRightSheetIfOpen(page: Page) {
  const closeBtn = page.getByRole("button", { name: "Đóng Cảnh & Nhật ký" });
  if (await closeBtn.isVisible()) await closeBtn.click();
}

async function setScope(page: Page, scopeLabel: "Người chơi" | "Tác giả" | "Chẩn đoán") {
  const opened = await openLeftDrawerIfCompact(page);
  await page
    .getByRole("group", { name: "Góc nhìn dữ liệu" })
    .getByRole("button", { name: scopeLabel, exact: true })
    .click();
  if (opened) await closeLeftDrawerIfOpen(page);
}

async function toggleOption(page: Page, itemName: string) {
  const optionsBtn = page.getByRole("button", { name: "Tùy chọn", exact: true });
  await optionsBtn.click();
  const menu = page.getByRole("menu", { name: "Tùy chọn giao diện" });
  await expect(menu).toBeVisible();
  const target = menu.getByRole("menuitemcheckbox", { name: itemName, exact: true });
  if (await target.count()) {
    await target.click();
    await page.keyboard.press("Escape");
  } else {
    await menu.getByRole("menuitem", { name: itemName, exact: true }).click();
  }
}

async function open(page: Page, scenario: "golden" | "locked") {
  await page.goto("/");
  if (!isCompactViewport(page)) {
    await expect(page.locator(".topbar-connection")).toContainText("Mô phỏng");
  }
  await openLeftDrawerIfCompact(page);
  await page.getByLabel("Kịch bản", { exact: true }).selectOption(scenario);
  await page.getByRole("button", { name: "Mở phiên", exact: true }).click();
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");
}

async function sample(page: Page, index: number) {
  const structuredTab = page.getByRole("tab", { name: "Có cấu trúc" });
  if ((await structuredTab.getAttribute("aria-selected")) !== "true") {
    await structuredTab.click();
  }
  await page.getByLabel("Lượt mẫu", { exact: true }).selectOption(String(index));
  await page.getByRole("button", { name: "Nạp mẫu" }).click();
}

async function savedSession(page: Page) {
  const id = await page.evaluate(() => localStorage.getItem("rp-workbench-session"));
  expect(id).toBeTruthy();
  const response = await page.request.get(`/api/v1/sessions/${id}/export?scope=author`);
  expect(response.ok()).toBeTruthy();
  return response.json();
}

const scene = (page: Page) => page.getByRole("region", { name: "Cảnh hiện tại" });
const metrics = (page: Page) => page.getByRole("region", { name: "Chẩn đoán lượt" });

test("commits the Golden fixture through SSE, retries into a new branch, reopens the original", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await open(page, "golden");
  await setScope(page, "Chẩn đoán");
  await expect(log(page).getByRole("listitem")).toHaveCount(0);

  for (const [index, clock] of ["19:00:20", "19:01:00", "19:01:45"].entries()) {
    await sample(page, index);
    const stream = page.waitForResponse((response) => response.url().endsWith("/stream") && response.ok());
    await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    expect((await stream).headers()["content-type"]).toContain("text/event-stream");
    await expect(page.locator(".chat-feed-header")).toContainText(clock);
    await expect(status(page)).toContainText("Lượt đã ghi nhận");
    await openRightTab(page, "Inspector / ACC");
    await expect(metrics(page).getByText("2", { exact: true })).toBeVisible();
  }

  await openRightTab(page, "Cảnh");
  await expect(scene(page).getByRole("heading", { name: "Nhà bếp" })).toBeVisible();
  await expect(scene(page).getByText("Celine", { exact: true })).toBeVisible();
  await expect(log(page).getByText("Celine", { exact: true })).toBeAttached();

  const original = await page.getByLabel("Chọn nhánh").inputValue();
  await page.getByRole("button", { name: "Viết phản hồi khác" }).click();
  await expect(page.getByText("2 nhánh", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Chọn nhánh")).not.toHaveValue(original);
  await openRightTab(page, "Inspector / ACC");
  await expect(metrics(page).getByText("1", { exact: true })).toBeVisible();

  await page.getByLabel("Chọn nhánh").selectOption(original);
  await page.getByRole("button", { name: "Mở nhánh đã chọn" }).click();
  await expect(metrics(page).getByText("2", { exact: true })).toBeVisible();

  await page.reload();
  await expect(page.getByLabel("Chọn nhánh")).toHaveValue(original);
  await expect(page.locator(".chat-feed-header")).toContainText("19:01:45");
  expect(errors).toEqual([]);
});

test("locked scenario, keyboard and order controls, private thoughts, SSE fallback, and 5-viewport reflow", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, "locked");
  await page.reload();

  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Đến bàn nhập vai" })).toBeFocused();
  await expect(page.getByRole("link", { name: "Đến bàn nhập vai" })).toHaveCSS("outline-style", "solid");
  expect(await page.locator(".workbench-root").evaluate((el) => parseFloat(getComputedStyle(el).transitionDuration))).toBeLessThan(0.005);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();

  await openRightTab(page, "Cảnh");
  await expect(scene(page).getByText("Đã khóa", { exact: true })).toBeVisible();
  await closeRightSheetIfOpen(page);

  await sample(page, 0);
  const queue = page.locator(".queue-row");
  await expect(queue.nth(0)).toContainText("Mở cửa");
  await page.getByRole("button", { name: "Đưa hành động 1 xuống" }).click();
  await expect(queue.nth(0)).toContainText("Di chuyển");
  await page.getByRole("button", { name: "Đưa hành động 2 lên" }).click();
  await expect(queue.nth(0)).toContainText("Mở cửa");
  await page.getByRole("button", { name: "Suy nghĩ", exact: true }).click();
  await page.getByLabel("Suy nghĩ riêng", { exact: true }).fill("THOUGHT_SMOKE_PRIVATE");
  await page.getByRole("button", { name: "Thêm vào hàng đợi" }).click();
  await expect(queue).toHaveCount(4);

  await page.route("**/stream", (route) => route.abort());
  const fallback = page.waitForResponse((response) => /\/generations\/\w+$/.test(response.url()) && response.ok());
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await fallback;
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");
  await expect(log(page)).not.toContainText(/THOUGHT_SMOKE_PRIVATE|Mẹ tôi phải nhập viện/);

  for (const [width, height] of [
    [320, 568],
    [390, 844],
    [768, 1024],
    [1024, 768],
    [1440, 900],
  ] as const) {
    await page.setViewportSize({ width, height });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("proxy allows both documented loopback hosts and rejects disallowed writes", async ({ request, baseURL }) => {
  for (const hostname of ["127.0.0.1", "localhost"]) {
    const health = new URL("/api/v1/health", baseURL);
    health.hostname = hostname;
    const response = await request.get(health.href);
    expect(response.status()).toBe(200);
    expect(await response.json()).toEqual({ status: "ok", mode: "mock" });
  }
  const path = "/api/v1/sessions";
  const mismatch = await request.post(path, { headers: { Origin: "https://example.test" }, data: { scenario: "golden" } });
  expect(mismatch.status()).toBe(403);
  const wrongSite = await request.post(path, { headers: { "Sec-Fetch-Site": "cross-site" }, data: { scenario: "golden" } });
  expect(wrongSite.status()).toBe(403);
  const wrongType = await request.post(path, { headers: { "Content-Type": "text/plain" }, data: "{}" });
  expect(wrongType.status()).toBe(415);
  const oversize = await request.post(path, { headers: { "Content-Type": "application/json" }, data: `{"padding":"${"x".repeat(96_000)}"}` });
  expect(oversize.status()).toBe(413);
});

test("uncertain turn reuses its request ID after a lost response", async ({ page }) => {
  await open(page, "golden");
  await setScope(page, "Chẩn đoán");
  await sample(page, 0);
  const ids: string[] = [];
  await page.route("**/turns", async (route) => {
    ids.push(route.request().postDataJSON().client_request_id);
    if (ids.length === 1) {
      const accepted = await route.fetch();
      expect(accepted.status()).toBe(202);
      await route.abort();
    } else await route.continue();
  });
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(page.getByRole("alert").filter({ hasText: "Chưa xác nhận" })).toBeVisible();
  await page.getByRole("button", { name: "Gửi lại yêu cầu" }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  expect(ids).toHaveLength(2);
  expect(ids[0]).toBe(ids[1]);
  await openRightTab(page, "Inspector / ACC");
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();
  await expect(log(page).getByText("Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.", { exact: true })).toHaveCount(1);
});

test("free-text mode is default, strips thoughts, Live Inspector toggles scope, and historical retry forks", async ({ page }) => {
  await open(page, "golden");
  // Default composer tab is Nhập tự do
  await expect(page.getByRole("tab", { name: "Nhập tự do" })).toHaveAttribute("aria-selected", "true");
  await page.getByLabel("Nội dung tự do").fill('*mở cửa bếp, đi vào nhà bếp* (THOUGHT_FREETEXT_SECRET) "Chào Bella!"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(page.locator(".chat-feed-header")).toContainText("Nhà bếp");
  await expect(log(page)).not.toContainText("THOUGHT_FREETEXT_SECRET");

  // Default scope is player -> Inspector / ACC tab is hidden
  await expect(page.getByRole("tab", { name: "Inspector / ACC" })).toHaveCount(0);

  await setScope(page, "Chẩn đoán");
  await openRightTab(page, "Inspector / ACC");
  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });
  await expect(inspectorPanel.getByText("Bella", { exact: true })).toBeVisible();
  await inspectorPanel.getByRole("tab", { name: "Quyết định" }).click();
  await expect(inspectorPanel.getByText(/Utility/)).toBeVisible();

  await inspectorPanel.getByRole("button", { name: "Người chơi" }).click();
  await expect(page.getByRole("tab", { name: "Inspector / ACC" })).toHaveCount(0);

  await setScope(page, "Chẩn đoán");
  await openRightTab(page, "Inspector / ACC");
  await expect(inspectorPanel.getByRole("tab", { name: "Nhân vật" })).toBeVisible();

  await page.getByLabel("Nội dung tự do").fill('"Cậu khỏe không?"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(metrics(page).getByText("v2", { exact: true })).toBeVisible();

  await page.getByLabel("Chọn lượt để thử lại").selectOption({ index: 0 });
  await page.getByRole("button", { name: "Thử lại lượt đã chọn" }).click();
  await expect(page.getByText("2 nhánh", { exact: true })).toBeVisible();
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();
});

test("multi-world cafe_rain inventory unlock, saved sessions manager, and full retry mode", async ({ page }) => {
  await page.goto("/");
  await expect(page.locator(".topbar-connection")).toContainText("Mô phỏng");
  await page.getByLabel("Kịch bản", { exact: true }).selectOption("rainy_evening");
  const rainSession = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/sessions") && response.request().method() === "POST"
  );
  await page.getByRole("button", { name: "Mở phiên", exact: true }).click();
  const { id: rainSessionId } = await (await rainSession).json();
  await expect(scene(page).getByRole("heading", { name: "Quầy pha chế" })).toBeVisible();
  await expect(scene(page).getByText("Chìa khóa kho", { exact: true })).toBeVisible();

  await setScope(page, "Chẩn đoán");
  await page.getByLabel("Nội dung tự do").fill('*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh!"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByText("Đang mở", { exact: true }).first()).toBeVisible();

  await openRightTab(page, "Inspector / ACC");
  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });
  await expect(inspectorPanel.getByText("Mục tiêu (1)").first()).toBeVisible();
  await expect(inspectorPanel.getByText("Giữ quán ổn định trong chiều mưa")).toBeVisible();
  await inspectorPanel.getByRole("tab", { name: "Quyết định" }).click();
  await expect(inspectorPanel.getByText("Budget", { exact: true })).toBeVisible();

  await page.getByLabel("Chế độ thử lại").selectOption("full");
  await page.getByRole("button", { name: "Thử lại lượt đã chọn" }).click();
  await expect(page.getByText("2 nhánh", { exact: true })).toBeVisible();
  await expect(metrics(page).getByText("2", { exact: true })).toBeVisible();

  await page.getByLabel("Kịch bản", { exact: true }).selectOption("golden");
  await page.getByRole("button", { name: "Phiên mới", exact: true }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Mở phiên mới" }).click();
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");

  await page.getByLabel("Chọn phiên đã lưu").selectOption(rainSessionId);
  await page.getByRole("button", { name: "Mở phiên đã lưu" }).click();
  await expect(page.locator(".chat-feed-header")).toContainText("Quầy pha chế");
});

test("level 7 genre switch and cognitive reference knowledge inspector", async ({ page }) => {
  await open(page, "golden");
  await expect(page.getByLabel("Thể loại", { exact: true })).toHaveValue("slice_of_life");
  await setScope(page, "Chẩn đoán");

  await expect(page.getByLabel("Thể loại (L7)")).toHaveValue("slice_of_life");
  await page.getByLabel("Thể loại (L7)").selectOption("romance_slice_of_life");
  await expect(page.getByLabel("Thể loại (L7)")).toHaveValue("romance_slice_of_life");

  await page.getByLabel("Nội dung tự do").fill('"Thôi, tùy cậu vậy."');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  await openRightTab(page, "Inspector / ACC");
  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });
  await inspectorPanel.getByRole("tab", { name: "Quyết định" }).click();
  await expect(inspectorPanel.getByText("Tri thức nhận thức (L7)", { exact: true })).toBeVisible();
  const knowledge = await (await page.request.get("/api/v1/knowledge/status")).json();
  await expect(inspectorPanel.getByText(`v${knowledge.knowledge_version} · ${knowledge.policy_version}`, { exact: true })).toBeVisible();
  await expect(inspectorPanel.getByText("vi_prag_tuy_anh", { exact: true }).first()).toBeVisible();

  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("level 8 acc configuration, local prompt preview, and mobile reflow", async ({ page }) => {
  await open(page, "golden");
  await setScope(page, "Chẩn đoán");
  await openRightTab(page, "Inspector / ACC");
  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });
  await inspectorPanel.getByRole("tab", { name: "ACC / Lore" }).click();

  await inspectorPanel.getByLabel("Gói mẫu / Lorebook sẵn có").selectOption("house_lore_pack");
  await inspectorPanel.getByRole("button", { name: "Nạp gói mẫu" }).click();
  await inspectorPanel.getByRole("button", { name: "Lưu ACC" }).click();
  await expect(inspectorPanel.getByText(/p2 · 3 mục/)).toBeVisible();

  await inspectorPanel.getByLabel("Kiểm tra Prompt Inspector (0 call)").fill("Chuyện sinh nhật hôm qua");
  await inspectorPanel.getByRole("button", { name: "Xem trước ngữ cảnh (0 call)" }).click();
  await expect(inspectorPanel.getByText(/Preview ACC \(p2\)/)).toBeVisible();
  await expect(inspectorPanel.getByText(/bella_birthday_note|living_room_warmth/).first()).toBeVisible();

  await page.getByLabel("Nội dung tự do").fill('"Chào Alice, chuyện sinh nhật hôm qua sao rồi?"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("dual presentation story default and adventure steel-blue switch without engine mutation", async ({ page }) => {
  await open(page, "golden");
  await sample(page, 0);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  const root = page.locator(".workbench-root");
  await expect(root).toHaveAttribute("data-presentation", "story");
  await expect(page.getByLabel("Tiêu đề chương truyện")).toContainText("CHƯƠNG 1");
  const saved = await savedSession(page);

  let turnOrSwitchCalls = 0;
  page.on("request", (req) => {
    if (req.url().includes("/turns") || req.url().includes("/switch")) turnOrSwitchCalls += 1;
  });

  await page.getByRole("button", { name: "Adventure", exact: true }).click();
  await expect(root).toHaveAttribute("data-presentation", "adventure");
  const adventureAccent = await root.evaluate((el) => getComputedStyle(el).getPropertyValue("--gold").trim().toUpperCase());
  expect(adventureAccent).toBe("#5FA8F5");
  expect(turnOrSwitchCalls).toBe(0);

  await openRightTab(page, "Nhật ký");
  await expect(page.getByRole("region", { name: "Quan hệ & Nhật ký" }).getByText("Mục tiêu & Nhiệm vụ")).toBeVisible();
  await toggleOption(page, "HUD Mục tiêu");
  await expect(page.getByRole("region", { name: "Quan hệ & Nhật ký" }).getByText("Mục tiêu & Nhiệm vụ")).toHaveCount(0);
  await toggleOption(page, "HUD Mục tiêu");
  await expect(page.getByRole("region", { name: "Quan hệ & Nhật ký" }).getByText("Mục tiêu & Nhiệm vụ")).toBeVisible();

  await page.getByRole("button", { name: "Story", exact: true }).click();
  await expect(root).toHaveAttribute("data-presentation", "story");
  expect(turnOrSwitchCalls).toBe(0);
  expect(await savedSession(page)).toEqual(saved);
});

test("mobile ACC edits Lorebook and Author Note and scopes the lifecycle trace", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await open(page, "golden");
  await setScope(page, "Chẩn đoán");
  await openRightTab(page, "Inspector / ACC");
  const inspector = page.getByRole("region", { name: "Live Inspector" });
  await inspector.getByRole("tab", { name: "ACC / Lore" }).click();
  await inspector.getByLabel("Gói mẫu / Lorebook sẵn có").selectOption("house_lore_pack");
  await inspector.getByRole("button", { name: "Nạp gói mẫu" }).click();
  const setEntry = async (id: string, kind: "knowledge" | "instruction", content: string) => {
    await inspector.getByLabel("Mã mục ACC").fill(id);
    await inspector.getByLabel("Loại mục ACC").selectOption(kind);
    await inspector.getByLabel("Kiểu kích hoạt").selectOption("always");
    await inspector.getByLabel("Nội dung mục ACC").fill(content);
    await inspector.getByRole("button", { name: "Thêm mục ACC" }).click();
  };
  await setEntry("qa_lore", "knowledge", "Ngọn đèn nhỏ nằm cạnh cửa sổ.");
  await setEntry("qa_note", "instruction", "Giữ giọng kể nhẹ, câu ngắn.");
  const note = inspector.getByRole("listitem").filter({ hasText: "qa_note" });
  await note.getByRole("button", { name: "Sửa", exact: true }).click();
  await expect(inspector.getByLabel("Mục đích chèn (Section)")).toHaveValue("author_note");
  await inspector.getByLabel("Nội dung mục ACC").fill("Giữ nhịp kể bình tĩnh.");
  await inspector.getByRole("button", { name: "Cập nhật mục ACC" }).click();
  await inspector.getByRole("button", { name: "Lưu ACC" }).click();
  await expect(inspector.getByText(/p2 · 5 mục/)).toBeVisible();

  await page.reload();
  await setScope(page, "Chẩn đoán");
  await openRightTab(page, "Inspector / ACC");
  await expect(inspector.getByRole("tab", { name: "ACC / Lore" })).toBeVisible();
  await inspector.getByRole("tab", { name: "ACC / Lore" }).click();
  await note.getByRole("button", { name: "Sửa", exact: true }).click();
  await expect(inspector.getByLabel("Nội dung mục ACC")).toHaveValue("Giữ nhịp kể bình tĩnh.");
  await inspector.getByRole("button", { name: "Xem trước ngữ cảnh (0 call)" }).click();
  await expect(inspector.getByText(/Preview ACC \(p2\)/)).toBeVisible();
  await closeRightSheetIfOpen(page);

  await sample(page, 0);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  await openRightTab(page, "Inspector / ACC");
  await inspector.getByRole("tab", { name: "ACC / Lore" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(inspector.getByRole("tab", { name: "Quyết định" })).toBeFocused();
  await expect(inspector.getByText("TURN_END", { exact: true })).toBeVisible();
  await expect(inspector.getByText(/Bằng chứng e1\.1/)).toBeVisible();
  await inspector.getByText("Móc xử lý và kết quả hành động").click();
  await expect(inspector.getByText(/after_commit · STATE_COMMIT/)).toBeVisible();
  await inspector.getByRole("button", { name: "Người chơi" }).click();
  await expect(page.getByRole("tab", { name: "Inspector / ACC" })).toHaveCount(0);
  await expect(page.getByText("TURN_END", { exact: true })).toHaveCount(0);
  await expect(page.getByText(/qa_lore|qa_note/)).toHaveCount(0);
});

test("workbench stays playable in both modes when media fails and meets >= 7:1 chat contrast", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  const uncaught: string[] = [];
  page.on("pageerror", (error) => uncaught.push(error.message));
  await page.addInitScript(() => {
    Object.defineProperty(window, "AudioContext", { value: class { constructor() { throw new Error("ambient offline"); } } });
    Object.defineProperty(window, "speechSynthesis", { get() { throw new Error("voice offline"); } });
  });
  await page.route("**/assets/files/qa_fail*", (route) => route.abort());
  await page.route("**/presentation?*", async (route) => {
    const response = await route.fetch();
    const view = await response.json();
    if (view.cinematic) {
      view.cinematic.background_url = "/api/v1/assets/files/qa_fail_bg";
      for (const member of view.cinematic.stage_cast) member.portrait_url = "/api/v1/assets/files/qa_fail_face";
      view.cinematic.memory_cgs = [{ id: "qa", turn: 1, title: "Khung kỷ niệm", cg_url: "/api/v1/assets/files/qa_fail_cg" }];
    }
    await route.fulfill({ response, json: view });
  });

  await open(page, "golden");
  await toggleOption(page, "Sân khấu VN");
  const stage = page.locator(".cinematic-stage");
  await expect(stage.locator(".stage-portrait-fallback")).toBeVisible();
  await expect(stage.locator(".stage-backdrop-img")).toHaveCount(0);
  await expect(stage.locator(".memory-cg-placeholder")).toBeVisible();
  await expect(stage.getByText("Khung kỷ niệm")).toBeVisible();
  await stage.getByRole("button", { name: "Âm nền" }).click();
  await expect(stage.getByText("Âm nền không khả dụng.")).toBeVisible();
  await stage.getByRole("button", { name: "Đọc thoại NPC" }).click();
  await stage.getByRole("button", { name: "Đọc thoại Alice" }).click();

  for (const [index, mode] of ["Adventure", "Story"].entries()) {
    await page.getByRole("button", { name: mode, exact: true }).click();
    const ratios = await page.locator(".workbench-root").evaluate((root) => {
      const style = getComputedStyle(root);
      const luminance = (name: string) => {
        const hex = style.getPropertyValue(`--${name}`).trim().slice(1);
        return [0, 2, 4].map((offset) => parseInt(hex.slice(offset, offset + 2), 16) / 255)
          .reduce((sum, channel, idx) => sum + [0.2126, 0.7152, 0.0722][idx] *
            (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4), 0);
      };
      const contrast = (fg: string, bg: string) => {
        const values = [luminance(fg), luminance(bg)];
        return (Math.max(...values) + 0.05) / (Math.min(...values) + 0.05);
      };
      return {
        inkCanvas: contrast("ink", "canvas"),
        inkPanel: contrast("ink", "panel"),
        mutedSurface: contrast("muted", "surface"),
        buttonInkGold: contrast("button-ink", "gold"),
        goldPanel: contrast("gold", "panel"),
        borderPanel: contrast("control-border", "panel"),
      };
    });
    expect(ratios.inkCanvas).toBeGreaterThanOrEqual(7);
    expect(ratios.inkPanel).toBeGreaterThanOrEqual(7);
    expect(Math.min(ratios.mutedSurface, ratios.buttonInkGold)).toBeGreaterThanOrEqual(4.5);
    expect(Math.min(ratios.goldPanel, ratios.borderPanel)).toBeGreaterThanOrEqual(3);

    if (index === 0) {
      await page.getByRole("group", { name: "Hành động gợi ý" }).getByRole("button", { name: "Hỏi Alice" }).click();
    } else {
      await sample(page, index);
      await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    }
    await expect(status(page)).toContainText("Lượt đã ghi nhận");
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
  }
  expect(uncaught).toEqual([]);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("interactive location map respects locked doors and 3-tier visibility hides remote NPCs in player scope", async ({ page }) => {
  await open(page, "locked");
  // Default scope is already player!
  await openRightTab(page, "Bản đồ");
  const mapPanel = page.getByRole("region", { name: "Bản đồ vị trí" });

  await expect(mapPanel.getByText("3 phòng", { exact: true })).toBeVisible();
  await expect(mapPanel.getByText("Bella")).toHaveCount(0);

  // Clicking locked kitchen sends engine turn without teleporting.
  await mapPanel.getByRole("button", { name: /Nhà bếp/ }).last().click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");

  // Switch to Author scope -> reveals full relationship metrics and all rooms.
  await setScope(page, "Tác giả");
  await openRightTab(page, "Bản đồ");
  await expect(mapPanel.getByText("4 phòng", { exact: true })).toBeVisible();
  await openRightTab(page, "Nhân vật");
  await expect(page.getByRole("region", { name: "Nhân vật & Quan hệ" }).getByText(/tin 0\.40/)).toBeVisible();
});

test("creator studio model settings, create/play/delete custom world, and responsive layout", async ({ page, request }) => {
  await open(page, "golden");
  await page.getByRole("button", { name: "Creator Studio" }).click();
  const studio = page.locator("dialog.studio-dialog");
  await expect(studio).toBeVisible();

  await studio.getByRole("tab", { name: "Cấu hình Model" }).click();
  const response = await request.get("/api/v1/models/profiles");
  expect(response.ok()).toBe(true);
  const profiles = await response.json();
  await expect(studio.getByLabel("Model Cognition")).toHaveValue(profiles.cognition.active_model);
  await expect(studio.getByLabel("Model Expression")).toHaveValue(profiles.expression.active_model);

  await studio.getByRole("tab", { name: "Tạo thế giới" }).click();
  await studio.getByLabel("Mã thế giới (ID)").fill("tea_e2e_world");
  await studio.getByLabel("Tên thế giới").fill("Quán trà E2E");
  await studio.getByRole("button", { name: "Lưu & Thêm thế giới" }).click();
  await expect(studio.getByText(/Đã lưu thế giới/)).toBeVisible();

  await studio.getByRole("button", { name: "Chơi ngay" }).first().click();
  await expect(scene(page).getByRole("heading", { name: "Hiên gỗ" })).toBeVisible();

  await page.getByRole("button", { name: /Hỏi Mai/ }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  await page.getByRole("button", { name: "Creator Studio" }).click();
  await studio.getByRole("button", { name: "Xóa thế giới Quán trà E2E" }).click();
  await studio.getByRole("button", { name: "Đóng" }).click();
  await expect(studio).toBeHidden();

  for (const width of [320, 390, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("creator studio saves both model profiles for the next generation and restores them on reload", async ({ page, request }) => {
  const path = "/api/v1/models/profiles";
  const initial = await request.get(path);
  expect(initial.ok()).toBe(true);
  const profiles = await initial.json();
  const original = {
    cognition_model: profiles.cognition.active_model,
    expression_model: profiles.expression.active_model,
  };
  const chosen = {
    cognition_model: (profiles.cognition.models as string[]).find((model) => model !== original.cognition_model)!,
    expression_model: (profiles.expression.models as string[]).find((model) => model !== original.expression_model)!,
  };
  const studio = page.locator("dialog.studio-dialog");
  async function openModels() {
    await page.getByRole("button", { name: "Creator Studio" }).click();
    await studio.getByRole("tab", { name: "Cấu hình Model" }).click();
  }

  try {
    await open(page, "golden");
    await setScope(page, "Chẩn đoán");
    await openModels();
    await studio.getByLabel("Model Cognition").selectOption(chosen.cognition_model);
    await studio.getByLabel("Model Expression").selectOption(chosen.expression_model);
    const savedResponse = page.waitForResponse((response) =>
      response.url().endsWith(path) && response.request().method() === "POST"
    );
    await studio.getByRole("button", { name: "Lưu cấu hình model" }).click();
    const saved = await savedResponse;
    expect(saved.ok()).toBe(true);
    expect(saved.request().postDataJSON()).toEqual(chosen);
    await expect(studio.getByRole("status")).toHaveText("Đã lưu cấu hình model.");

    const invalid = await request.post(path, { data: { ...chosen, expression_model: "fake-model-canary" } });
    expect(invalid.status()).toBe(422);
    expect(await invalid.json()).toEqual({ detail: { code: "invalid_model_profile" } });
    expect((await request.get(`${path}?scope=player`)).status()).toBe(403);
    expect((await request.post(`${path}?scope=player`, { data: original })).status()).toBe(403);
    expect((await request.post(path, { headers: { origin: "https://outside.example" }, data: original })).status()).toBe(403);

    await page.reload();
    await setScope(page, "Chẩn đoán");
    await openModels();
    await expect(studio.getByLabel("Model Cognition")).toHaveValue(chosen.cognition_model);
    await expect(studio.getByLabel("Model Expression")).toHaveValue(chosen.expression_model);
    await studio.getByRole("button", { name: "Đóng" }).click();
    await sample(page, 0);
    await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    await expect(status(page)).toContainText("Lượt đã ghi nhận");
    await openRightTab(page, "Inspector / ACC");
    const inspector = page.getByRole("region", { name: "Live Inspector" });
    await inspector.getByRole("tab", { name: "Quyết định" }).click();
    await expect(inspector.getByText(chosen.cognition_model, { exact: true })).toBeVisible();
    await expect(inspector.getByText(chosen.expression_model, { exact: true })).toBeVisible();
  } finally {
    expect((await request.post(path, { data: original })).ok()).toBe(true);
  }
});

test("wave 2 story focus reading, clickable map svg, visual rel graph, swipe, edit turn, studio export and reflow", async ({ page }) => {
  await open(page, "golden");

  // 1. Story Focus Reading (Story is default!) & clickable SVG map navigation
  await toggleOption(page, "Đọc tập trung");
  await expect(page.locator(".workbench-root")).toHaveAttribute("data-focus-reading", "true");
  await toggleOption(page, "Đọc tập trung");
  await expect(page.locator(".workbench-root")).toHaveAttribute("data-focus-reading", "false");

  await openRightTab(page, "Bản đồ");
  const mapPanel = page.getByRole("region", { name: "Bản đồ vị trí" });
  await mapPanel.getByRole("button", { name: "Mở & đi tới Hành lang" }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(page.locator(".chat-feed-header")).toContainText("Hành lang");
  await mapPanel.getByRole("button", { name: "Mở & đi tới Phòng khách" }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");

  // 2. Visual relationship graph SVG + Character Profile drawer + Structured Composer volume selector
  await openRightTab(page, "Nhân vật");
  const charPanel = page.getByRole("region", { name: "Nhân vật & Quan hệ" });
  await expect(charPanel.getByRole("img", { name: "Sơ đồ quan hệ trực quan" })).toBeVisible();
  await charPanel.getByRole("button", { name: /Bạn → Alice/ }).click();
  await expect(charPanel.getByLabel("Hồ sơ Alice")).toBeVisible();

  await page.getByRole("tab", { name: "Có cấu trúc" }).click();
  await page.getByLabel("Âm lượng").selectOption("whisper");
  await page.getByLabel("Lời nói").fill("Nói nhỏ với Alice thôi.");
  await page.getByRole("button", { name: "Thêm vào hàng đợi" }).click();
  await expect(page.locator(".queue-content")).toContainText("thì thầm");
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  // 3. Branch Tree, Swipe switcher, and Edit historical turn
  await page.getByRole("button", { name: "Viết phản hồi khác", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(page.getByRole("list", { name: "Cây nhánh câu chuyện" })).toBeVisible();
  await expect(page.getByRole("group", { name: "Chuyển biến thể phản hồi" })).toContainText("2/2");
  await page.getByRole("button", { name: "Phản hồi trước", exact: true }).click();
  await expect(page.getByRole("group", { name: "Chuyển biến thể phản hồi" })).toContainText("1/2");

  await page.getByRole("button", { name: "Sửa lượt", exact: true }).click();
  await page.getByLabel("Nội dung lượt đã sửa").fill('"Mình đổi ý rồi, chào Alice!"');
  await page.getByRole("button", { name: "Tạo nhánh từ lượt đã sửa", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  // 4. Creator Studio multi-room + multi-NPC + Export JSON + cleanup
  await page.getByRole("button", { name: "Creator Studio" }).click();
  const studio = page.locator("dialog.studio-dialog");
  await studio.getByLabel("Mã thế giới (ID)").fill("multi_w2_world");
  await studio.getByLabel("Tên thế giới").fill("Nhà hát Wave 2");
  await studio.getByRole("button", { name: "Thêm phòng" }).click();
  await studio.getByRole("button", { name: "Thêm NPC" }).click();
  await studio.getByRole("button", { name: "Lưu & Thêm thế giới" }).click();
  await expect(studio.getByText(/Đã lưu thế giới/)).toBeVisible();
  await studio.getByRole("button", { name: "Xuất JSON thế giới Nhà hát Wave 2" }).click();
  await expect(studio.getByLabel("Bản xuất thế giới")).toContainText("multi_w2_world");
  await studio.getByRole("button", { name: "Xóa thế giới Nhà hát Wave 2" }).click();
  await studio.getByRole("button", { name: "Đóng" }).click();

  await page.reload();
  await expect(page.locator(".chat-feed-header")).toContainText("Phòng khách");
  await expect(log(page)).toContainText("Mình đổi ý rồi, chào Alice!");
  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("wave 4 release b: opt-in adventure plugins in player scope, cinematic stage, replay, asset studio and community", async ({ page }) => {
  await open(page, "golden");

  // 1. Adventure Plugins accessible in player scope under Nhật ký tab
  await openRightTab(page, "Nhật ký");
  const pluginPanel = page.getByRole("region", { name: "Plugin Phiêu lưu (RPG)" });
  await expect(pluginPanel).toContainText("Tắt · Tùy chọn");
  await pluginPanel.getByRole("button", { name: "Bật Plugin RPG" }).click();
  await expect(pluginPanel).toContainText("Đang bật");
  await expect(pluginPanel).toContainText("Cấp 1");

  await pluginPanel.getByRole("button", { name: "Mở khóa Quan sát tinh tường" }).click();
  await expect(pluginPanel.locator(".skill-card").first()).toContainText("Đã mở");

  await pluginPanel.getByRole("tab", { name: "Chế tác & Phe phái" }).click();
  await pluginPanel.getByRole("button", { name: "Chế tác Trà thảo mộc ấm" }).click();
  await expect(pluginPanel.getByRole("button", { name: "Trang bị Trà thảo mộc ấm" })).toBeVisible();
  await pluginPanel.getByRole("button", { name: "Trang bị Trà thảo mộc ấm" }).click();
  await expect(pluginPanel.getByRole("button", { name: "Đang trang bị Trà thảo mộc ấm" })).toBeDisabled();

  await sample(page, 0);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  await pluginPanel.getByRole("tab", { name: "Nhiệm vụ & Thành tựu" }).click();
  await expect(pluginPanel).toContainText("Hoàn thành");

  // 2. Cinematic Stage, Audio toggle & Read-Only Replay
  await toggleOption(page, "Sân khấu VN");
  const stagePanel = page.locator(".cinematic-stage");
  await expect(stagePanel).toBeVisible();
  const stageCast = stagePanel.getByRole("list", { name: "Nhân vật trên sân khấu" });
  await expect(stageCast).toContainText("Alice");
  await expect(stageCast).not.toContainText("Bella");
  await expect(stageCast).not.toContainText("Celine");

  const ambientBtn = stagePanel.getByRole("button", { name: "Âm nền" });
  await ambientBtn.click();
  await expect(ambientBtn).toHaveAttribute("aria-pressed", "true");
  await ambientBtn.click();
  await expect(ambientBtn).toHaveAttribute("aria-pressed", "false");

  await stagePanel.getByRole("button", { name: "Phát lại phân cảnh" }).click();
  const replayDialog = page.locator("dialog.replay-dialog");
  await expect(replayDialog).toBeVisible();
  await expect(replayDialog).toContainText("Chỉ đọc");
  await expect(replayDialog).toContainText("Khung 1/");
  await replayDialog.getByRole("button", { name: "Khung tiếp" }).click();
  await expect(replayDialog).toContainText("Khung 2/");
  await replayDialog.getByRole("button", { name: "Đóng phát lại" }).click();
  await expect(replayDialog).toBeHidden();

  // 3. Asset Studio & Community World Install/Publish
  await page.getByRole("button", { name: "Creator Studio" }).click();
  const studio = page.locator("dialog.studio-dialog");
  await studio.getByRole("tab", { name: "Kho tài nguyên" }).click();
  await studio.getByLabel("Mã tài nguyên (ID)").fill("e2e_alice_svg");
  await studio.getByLabel("Mã đối tượng (Entity ID)").fill("alice");
  await studio.getByLabel("Biểu cảm công khai").selectOption("warm");
  await studio.locator("#studio-asset-file").setInputFiles({
    name: "alice.svg",
    mimeType: "image/svg+xml",
    buffer: Buffer.from(
      '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><circle cx="8" cy="8" r="6" fill="#D6A86E"/></svg>',
      "utf-8"
    ),
  });
  await studio.getByRole("button", { name: "Lưu tài nguyên" }).click();
  await expect(studio.getByText(/Đã lưu tài nguyên "e2e_alice_svg"/)).toBeVisible();

  const fileRes = await page.request.get("/api/v1/assets/files/e2e_alice_svg");
  expect(fileRes.status()).toBe(200);
  expect(fileRes.headers()["content-type"]).toContain("image/svg+xml");

  await studio.getByRole("button", { name: "Xóa tài nguyên e2e_alice_svg" }).click();
  await expect(studio.getByText(/Đã xóa tài nguyên "e2e_alice_svg"/)).toBeVisible();

  await studio.getByRole("tab", { name: "Cộng đồng & Xuất bản" }).click();
  await expect(studio.getByText("Quán trọ Đèn Lồng · Phiêu lưu RPG")).toBeVisible();
  await studio.getByRole("button", { name: "Cài đặt Quán trọ Đèn Lồng · Phiêu lưu RPG" }).click();
  await expect(studio.getByText(/Đã cài đặt thế giới "Quán trọ Đèn Lồng · Phiêu lưu RPG"/)).toBeVisible();

  const savePackage = studio.getByRole("button", { name: "Lưu gói cục bộ" });
  await expect(savePackage).toBeDisabled();
  await studio.getByLabel("Phiên bản gói").fill("2.4.0");
  await studio.getByRole("button", { name: "Xem trước gói" }).click();
  const reviewed = studio.getByLabel("Nội dung gói phiên bản 2.4.0");
  await expect(reviewed).toBeVisible();
  const data = JSON.parse(await reviewed.inputValue());
  expect(data.package_manifest).toMatchObject({ version: "2.4.0", content_hash: expect.stringMatching(/^[a-f0-9]{64}$/) });
  expect(data.initial_memories).toBeUndefined();
  const gotDownload = page.waitForEvent("download");
  await studio.getByRole("button", { name: "Tải gói JSON" }).click();
  expect((await gotDownload).suggestedFilename()).toContain(".v2.4.0.world.json");
  await savePackage.click();
  await expect(studio.getByText(/Đã lưu gói .* phiên bản 2\.4\.0/)).toBeVisible();

  await studio.getByRole("tab", { name: "Tạo thế giới" }).click();
  await studio.getByRole("button", { name: "Xóa thế giới Quán trọ Đèn Lồng (RPG)" }).click();
  await studio.getByRole("button", { name: "Đóng" }).click();
  await expect(studio).toBeHidden();
});

test("v0.9 end-user UX/UI defaults, player-scope copy hygiene, >=44px tap targets, >=16px chat font, and 5-viewport shell", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 });
  await open(page, "golden");

  // 1. Version, immediate chat + sidebar, Story & Free-text & Player scope defaults
  await expect(page.getByText("V0.9").first()).toBeVisible();
  await expect(page.locator(".workbench-root")).toHaveAttribute("data-presentation", "story");
  await expect(page.getByRole("tab", { name: "Nhập tự do" })).toHaveAttribute("aria-selected", "true");
  await expect(
    page.getByRole("group", { name: "Góc nhìn dữ liệu" }).getByRole("button", { name: "Người chơi", exact: true })
  ).toHaveAttribute("aria-pressed", "true");
  await expect(page.locator("aside.sidebar-rail")).toBeVisible();

  // 2. Player scope copy hygiene: zero S0/S1/S2, ACC, (L7), or raw "player"
  await expect(page.getByRole("tab", { name: "Cảnh" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Bản đồ" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Nhân vật" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Nhật ký" })).toBeVisible();
  await expect(page.getByRole("tab", { name: "Inspector / ACC" })).toHaveCount(0);
  await expect(page.locator("body")).not.toContainText(/\(L7\)|\(S0\)|\(S1\)|\(S2\)|Biên dịch lại ACC/);
  await openRightTab(page, "Nhân vật");
  await expect(page.locator(".inspector-drawer")).not.toContainText(/\bplayer\b/);

  // 3. No violet/lavender tokens in either Story or Adventure mode
  await page.getByRole("button", { name: "Adventure", exact: true }).click();
  const adventureTokens = await page.locator(".workbench-root").evaluate((el) => {
    const style = getComputedStyle(el);
    return {
      gold: style.getPropertyValue("--gold").trim().toUpperCase(),
      goldDim: style.getPropertyValue("--gold-dim").trim().toUpperCase(),
    };
  });
  expect(adventureTokens.gold).toBe("#5FA8F5");
  expect(adventureTokens.goldDim).toBe("#3B82F6");
  await page.getByRole("button", { name: "Story", exact: true }).click();

  // 4. Send a free-text turn and verify chat font >= 16px and tap targets >= 44px
  await page.getByLabel("Nội dung tự do").fill('"Chào Alice, hôm nay nhà thế nào?"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  const minChatFont = await page.locator(".message-text").first().evaluate((el) => parseFloat(getComputedStyle(el).fontSize));
  expect(minChatFont).toBeGreaterThanOrEqual(16);

  // 5. All 5 viewports: zero horizontal overflow, tap targets >= 44px, mobile @NPC strip & sheets
  for (const [width, height] of [
    [1440, 900],
    [1024, 768],
    [768, 1024],
    [390, 844],
    [320, 568],
  ] as const) {
    await page.setViewportSize({ width, height });
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
    expect(overflow).toBeLessThanOrEqual(0);

    const smallTapTargets = await page.evaluate(() => {
      const els = Array.from(
        document.querySelectorAll<HTMLElement>(
          "button, select, input:not([type='checkbox']), textarea, [role='tab']"
        )
      );
      return els
        .filter((el) => {
          const rect = el.getBoundingClientRect();
          return rect.width > 0 && rect.height > 0 && rect.height < 43.5;
        })
        .map((el) => `${el.tagName}:${el.textContent?.trim()}:${el.getBoundingClientRect().height}`);
    });
    expect(smallTapTargets).toEqual([]);
  }

  // 320x568 specific geometry: single-row topbar mode-tabs, composer-head inside 320px, visible chat room
  await page.setViewportSize({ width: 320, height: 568 });
  const topbarBox = await page.locator(".topbar").boundingBox();
  const storyBox = await page.locator(".topbar .mode-tabs").getByRole("button", { name: "Story", exact: true }).boundingBox();
  const advBox = await page.locator(".topbar .mode-tabs").getByRole("button", { name: "Adventure", exact: true }).boundingBox();
  expect(topbarBox && storyBox && advBox).toBeTruthy();
  expect(Math.abs(storyBox!.y - advBox!.y)).toBeLessThan(4);
  expect(storyBox!.y).toBeGreaterThanOrEqual(topbarBox!.y - 0.5);
  expect(storyBox!.y + storyBox!.height).toBeLessThanOrEqual(topbarBox!.y + topbarBox!.height + 1);
  expect(advBox!.y + advBox!.height).toBeLessThanOrEqual(topbarBox!.y + topbarBox!.height + 1);

  const freeTabBox = await page.locator(".composer-head").getByRole("tab", { name: "Nhập tự do" }).boundingBox();
  const structTabBox = await page.locator(".composer-head").getByRole("tab", { name: "Có cấu trúc" }).boundingBox();
  expect(freeTabBox && structTabBox).toBeTruthy();
  expect(freeTabBox!.x + freeTabBox!.width).toBeLessThanOrEqual(320);
  expect(structTabBox!.x + structTabBox!.width).toBeLessThanOrEqual(320);

  const timelineBox = await page.locator(".timeline-scroll").boundingBox();
  expect(timelineBox?.height ?? 0).toBeGreaterThanOrEqual(160);

  // Mobile @NPC presence strip tapping inserts @Alice into composer
  await page.setViewportSize({ width: 390, height: 844 });
  await page.getByRole("region", { name: "Nhân vật đang có mặt" }).getByRole("button", { name: "@Alice" }).click();
  await expect(page.getByLabel("Nội dung tự do")).toHaveValue(/@Alice/);

  // Mobile bottom sheet opens 4 tabs cleanly
  await openRightTab(page, "Cảnh");
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();
  await closeRightSheetIfOpen(page);
});
