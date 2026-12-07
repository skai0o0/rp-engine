import { expect, test, type Page } from "@playwright/test";

const metrics = (page: Page) => page.getByRole("region", { name: "Chẩn đoán lượt" });
const scene = (page: Page) => page.getByRole("region", { name: "Cảnh hiện tại" });
const log = (page: Page) => page.getByRole("group", { name: "Nhật ký đã ghi nhận" });
const status = (page: Page) => page.getByRole("region", { name: "Nhật ký câu chuyện" }).getByRole("status");

async function open(page: Page, scenario: "golden" | "locked") {
  await page.goto("/");
  await expect(page.getByText("Mô phỏng", { exact: true })).toBeVisible();
  await page.getByLabel("Kịch bản", { exact: true }).selectOption(scenario);
  await page.getByRole("button", { name: "Mở phiên", exact: true }).click();
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();
}

async function sample(page: Page, index: number) {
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

test("commits the Golden fixture through SSE, retries into a new branch, reopens the original", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await open(page, "golden");
  await expect(log(page).getByRole("listitem")).toHaveCount(0);
  for (const [index, clock] of ["19:00:20", "19:01:00", "19:01:45"].entries()) {
    await sample(page, index);
    const stream = page.waitForResponse((response) => response.url().endsWith("/stream") && response.ok());
    await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    expect((await stream).headers()["content-type"]).toContain("text/event-stream");
    await expect(scene(page).getByText(clock, { exact: true })).toBeVisible();
    await expect(status(page)).toContainText("Lượt đã ghi nhận");
    await expect(metrics(page).getByText("2", { exact: true })).toBeVisible();
  }
  await expect(scene(page).getByRole("heading", { name: "Nhà bếp" })).toBeVisible();
  await expect(scene(page).getByText("Celine", { exact: true })).toBeVisible();
  await expect(log(page).getByText("Celine", { exact: true })).toBeAttached();
  const original = await page.getByLabel("Chọn nhánh").inputValue();
  await page.getByRole("button", { name: "Viết phản hồi khác" }).click();
  await expect(page.getByText("2 nhánh", { exact: true })).toBeVisible();
  await expect(page.getByLabel("Chọn nhánh")).not.toHaveValue(original);
  await expect(metrics(page).getByText("1", { exact: true })).toBeVisible();
  await page.getByLabel("Chọn nhánh").selectOption(original);
  await page.getByRole("button", { name: "Mở nhánh đã chọn" }).click();
  await expect(metrics(page).getByText("2", { exact: true })).toBeVisible();
  await page.reload();
  await expect(page.getByLabel("Chọn nhánh")).toHaveValue(original);
  await expect(scene(page).getByText("19:01:45", { exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});

test("locked scenario, keyboard and order controls, private thoughts, SSE fallback, and mobile reflow", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await page.emulateMedia({ reducedMotion: "reduce" });
  await open(page, "locked");
  await page.reload();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Đến bàn nhập vai" })).toBeFocused();
  await expect(page.getByRole("link", { name: "Đến bàn nhập vai" })).toHaveCSS("outline-style", "solid");
  expect(await page.locator(".workbench-root").evaluate((el) => parseFloat(getComputedStyle(el).transitionDuration))).toBeLessThan(0.005);
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading", { level: 1 })).toBeFocused();
  await expect(scene(page).getByText("Đã khóa", { exact: true })).toBeVisible();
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
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();
  await expect(scene(page).getByText("Đã khóa", { exact: true })).toBeVisible();
  await expect(log(page)).not.toContainText(/THOUGHT_SMOKE_PRIVATE|Mẹ tôi phải nhập viện/);
  for (const width of [320, 375, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 812 });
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
  await sample(page, 0);
  const ids: string[] = [];
  await page.route("**/turns", async (route) => {
    ids.push(route.request().postDataJSON().client_request_id);
    if (ids.length === 1) {
      // Let this request reach the real mock backend, then simulate losing its reply.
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
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();
  await expect(log(page).getByText("Bella sao vậy? Từ sáng đến giờ cô ấy cứ tránh mặt tôi.", { exact: true })).toHaveCount(1);
});

test("free-text mode strips thoughts, Live Inspector toggles scope, and historical retry forks", async ({ page }) => {
  await open(page, "golden");
  await page.getByRole("tab", { name: "Nhập tự do" }).click();
  await page.getByLabel("Nội dung tự do").fill('*mở cửa bếp, đi vào nhà bếp* (THOUGHT_FREETEXT_SECRET) "Chào Bella!"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(scene(page).getByRole("heading", { name: "Nhà bếp" })).toBeVisible();
  await expect(log(page)).not.toContainText("THOUGHT_FREETEXT_SECRET");

  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });
  await expect(inspectorPanel.getByText("Bella", { exact: true })).toBeVisible();
  await inspectorPanel.getByRole("tab", { name: "Quyết định" }).click();
  await expect(inspectorPanel.getByText(/Utility/)).toBeVisible();

  await inspectorPanel.getByRole("button", { name: "Người chơi" }).click();
  await expect(inspectorPanel.getByText(/Chế độ Người chơi/)).toBeVisible();
  await inspectorPanel.getByRole("button", { name: "Chẩn đoán" }).click();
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
  await expect(page.getByText("Mô phỏng", { exact: true })).toBeVisible();
  await page.getByLabel("Kịch bản", { exact: true }).selectOption("rainy_evening");
  const rainSession = page.waitForResponse((response) =>
    response.url().endsWith("/api/v1/sessions") && response.request().method() === "POST"
  );
  await page.getByRole("button", { name: "Mở phiên", exact: true }).click();
  const { id: rainSessionId } = await (await rainSession).json();
  await expect(scene(page).getByRole("heading", { name: "Quầy pha chế" })).toBeVisible();
  await expect(scene(page).getByText("Chìa khóa kho", { exact: true })).toBeVisible();

  await page.getByRole("tab", { name: "Nhập tự do" }).click();
  await page.getByLabel("Nội dung tự do").fill('*nhặt chìa khóa kho, mở khóa cửa kho, mở cửa kho* "Chào Minh!"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByText("Đang mở", { exact: true }).first()).toBeVisible();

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
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();

  await page.getByLabel("Chọn phiên đã lưu").selectOption(rainSessionId);
  await page.getByRole("button", { name: "Mở phiên đã lưu" }).click();
  await expect(scene(page).getByRole("heading", { name: "Quầy pha chế" })).toBeVisible();
});

test("level 7 genre switch and cognitive reference knowledge inspector", async ({ page }) => {
  await open(page, "golden");
  await expect(scene(page).getByLabel("Thể loại (L7)")).toHaveValue("slice_of_life");
  await scene(page).getByLabel("Thể loại (L7)").selectOption("romance_slice_of_life");
  await expect(scene(page).getByLabel("Thể loại (L7)")).toHaveValue("romance_slice_of_life");

  await page.getByRole("tab", { name: "Nhập tự do" }).click();
  await page.getByLabel("Nội dung tự do").fill('"Thôi, tùy cậu vậy."');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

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

  await page.getByRole("tab", { name: "Nhập tự do" }).click();
  await page.getByLabel("Nội dung tự do").fill('"Chào Alice, chuyện sinh nhật hôm qua sao rồi?"');
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("dual presentation adventure and story mode switch without engine mutation and HUD toggle", async ({ page }) => {
  await open(page, "golden");
  await sample(page, 0);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  const root = page.locator(".workbench-root");
  await expect(root).toHaveAttribute("data-presentation", "adventure");
  const saved = await savedSession(page);

  let turnOrSwitchCalls = 0;
  page.on("request", (req) => {
    if (req.url().includes("/turns") || req.url().includes("/switch")) turnOrSwitchCalls += 1;
  });

  await page.getByRole("button", { name: "Story", exact: true }).click();
  await expect(root).toHaveAttribute("data-presentation", "story");
  await expect(page.getByLabel("Tiêu đề chương truyện")).toContainText("CHƯƠNG 1");
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();
  expect(turnOrSwitchCalls).toBe(0);

  await page.getByRole("button", { name: "HUD Mục tiêu", exact: true }).click();
  await expect(page.getByRole("region", { name: "Quan hệ & Nhật ký" }).getByText("Mục tiêu & Nhiệm vụ")).toHaveCount(0);
  await page.getByRole("button", { name: "HUD Mục tiêu", exact: true }).click();
  await page.getByRole("button", { name: "Adventure", exact: true }).click();
  await expect(root).toHaveAttribute("data-presentation", "adventure");
  expect(turnOrSwitchCalls).toBe(0);
  expect(await savedSession(page)).toEqual(saved);
});

test("mobile ACC edits Lorebook and Author Note and scopes the lifecycle trace", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
  await open(page, "golden");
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
  await expect(inspector.getByRole("tab", { name: "ACC / Lore" })).toBeVisible();
  await inspector.getByRole("tab", { name: "ACC / Lore" }).click();
  await note.getByRole("button", { name: "Sửa", exact: true }).click();
  await expect(inspector.getByLabel("Nội dung mục ACC")).toHaveValue("Giữ nhịp kể bình tĩnh.");
  await inspector.getByRole("button", { name: "Xem trước ngữ cảnh (0 call)" }).click();
  await expect(inspector.getByText(/Preview ACC \(p2\)/)).toBeVisible();

  await sample(page, 0);
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await inspector.getByRole("tab", { name: "ACC / Lore" }).focus();
  await page.keyboard.press("ArrowLeft");
  await expect(inspector.getByRole("tab", { name: "Quyết định" })).toBeFocused();
  await expect(inspector.getByText("TURN_END", { exact: true })).toBeVisible();
  await expect(inspector.getByText(/Bằng chứng e1\.1/)).toBeVisible();
  await inspector.getByText("Móc xử lý và kết quả hành động").click();
  await expect(inspector.getByText(/after_commit · STATE_COMMIT/)).toBeVisible();
  await inspector.getByRole("button", { name: "Người chơi" }).click();
  await expect(inspector.getByText("TURN_END", { exact: true })).toHaveCount(0);
  await expect(inspector.getByText(/qa_lore|qa_note/)).toHaveCount(0);
});

test("workbench stays playable in both modes when media fails and meets sampled contrast", async ({ page }) => {
  await page.setViewportSize({ width: 375, height: 812 });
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
  await page.getByRole("button", { name: "Sân khấu VN", exact: true }).click();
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
          .reduce((sum, channel, index) => sum + [0.2126, 0.7152, 0.0722][index] *
            (channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4), 0);
      };
      const contrast = (fg: string, bg: string) => {
        const values = [luminance(fg), luminance(bg)];
        return (Math.max(...values) + 0.05) / (Math.min(...values) + 0.05);
      };
      return [contrast("ink", "panel"), contrast("muted", "surface"), contrast("button-ink", "gold"),
        contrast("gold", "panel"), contrast("control-border", "panel")];
    });
    expect(Math.min(...ratios.slice(0, 3))).toBeGreaterThanOrEqual(4.5);
    expect(Math.min(...ratios.slice(3))).toBeGreaterThanOrEqual(3);
    if (index === 0) {
      await page.getByRole("group", { name: "Hành động gợi ý" }).getByRole("button", { name: "Hỏi Alice" }).click();
    } else {
      await sample(page, index);
      await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    }
    await expect(metrics(page).getByText(`v${index + 1}`, { exact: true })).toBeVisible();
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(375);
  }
  expect(uncaught).toEqual([]);
  await page.unrouteAll({ behavior: "ignoreErrors" });
});

test("interactive location map respects locked doors and 3-tier visibility hides remote NPCs in player scope", async ({ page }) => {
  await open(page, "locked");
  const mapPanel = page.getByRole("region", { name: "Bản đồ vị trí" });
  const inspectorPanel = page.getByRole("region", { name: "Live Inspector" });

  // Switch to Player scope -> hidden rooms & remote NPCs are not exposed.
  await inspectorPanel.getByRole("button", { name: "Người chơi", exact: true }).click();
  await expect(mapPanel.getByText("3 phòng", { exact: true })).toBeVisible();
  await expect(mapPanel.getByText("Bella")).toHaveCount(0);

  // Clicking locked kitchen sends engine turn without teleporting.
  await mapPanel.getByRole("button", { name: /Nhà bếp/ }).last().click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();

  // Switch to Author scope -> reveals full relationship metrics and all rooms.
  await inspectorPanel.getByRole("button", { name: "Tác giả", exact: true }).click();
  await expect(mapPanel.getByText("4 phòng", { exact: true })).toBeVisible();
  await expect(page.getByRole("region", { name: "Quan hệ & Nhật ký" }).getByText(/tin 0\.40/)).toBeVisible();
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

  // Clean up created custom world inside Studio.
  await page.getByRole("button", { name: "Creator Studio" }).click();
  await studio.getByRole("button", { name: "Xóa thế giới Quán trà E2E" }).click();
  await studio.getByRole("button", { name: "Đóng" }).click();
  await expect(studio).toBeHidden();

  for (const width of [320, 375, 768, 1024, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});

test("creator studio saves three independent model profiles and restores them on reload", async ({ page, request }) => {
  const path = "/api/v1/models/profiles";
  const initial = await request.get(path);
  expect(initial.ok()).toBe(true);
  const profiles = await initial.json();
  const original = {
    cognition_model: profiles.cognition.active_model,
    expression_model: profiles.expression.active_model,
    decision_model: profiles.decision.active_model,
  };
  const chosen = {
    cognition_model: (profiles.cognition.models as string[]).find((model) => model !== original.cognition_model)!,
    expression_model: (profiles.expression.models as string[]).find((model) => model !== original.expression_model)!,
    decision_model: original.decision_model === "typesafe/jev-1.14" ? "cloudflare/clef-flash" : "typesafe/jev-1.14",
  };
  const studio = page.locator("dialog.studio-dialog");
  async function openModels() {
    await page.getByRole("button", { name: "Creator Studio" }).click();
    await studio.getByRole("tab", { name: "Cấu hình Model" }).click();
  }
  async function saveModels(selection: typeof original) {
    const savedResponse = page.waitForResponse((response) =>
      response.url().endsWith(path) && response.request().method() === "POST"
    );
    await studio.getByRole("button", { name: "Lưu cấu hình model" }).click();
    const saved = await savedResponse;
    expect(saved.ok()).toBe(true);
    expect(saved.request().postDataJSON()).toEqual(selection);
    await expect(studio.getByRole("status")).toHaveText("Đã lưu cấu hình model.");
  }

  try {
    await open(page, "golden");
    await openModels();
    const decision = studio.getByLabel("Model Decision");
    await expect(decision).toHaveValue(original.decision_model);
    await expect(studio.getByRole("button", { name: "Lưu cấu hình model" })).toBeDisabled();
    await decision.selectOption(chosen.decision_model);
    await saveModels({ ...original, decision_model: chosen.decision_model });
    await expect(studio.getByLabel("Model Cognition")).toHaveValue(original.cognition_model);
    await expect(studio.getByLabel("Model Expression")).toHaveValue(original.expression_model);

    await studio.getByLabel("Model Cognition").selectOption(chosen.cognition_model);
    await studio.getByLabel("Model Expression").selectOption(chosen.expression_model);
    await saveModels(chosen);

    const invalid = await request.post(path, { data: { ...chosen, expression_model: "fake-model-canary" } });
    expect(invalid.status()).toBe(422);
    expect(await invalid.json()).toEqual({ detail: { code: "invalid_model_profile" } });
    expect((await request.get(`${path}?scope=player`)).status()).toBe(403);
    expect((await request.post(`${path}?scope=player`, { data: original })).status()).toBe(403);
    expect((await request.post(path, { headers: { origin: "https://outside.example" }, data: original })).status()).toBe(403);

    await page.reload();
    await openModels();
    await expect(studio.getByLabel("Model Cognition")).toHaveValue(chosen.cognition_model);
    await expect(studio.getByLabel("Model Expression")).toHaveValue(chosen.expression_model);
    await expect(decision).toHaveValue(chosen.decision_model);
    await studio.getByRole("button", { name: "Đóng" }).click();
    await sample(page, 0);
    await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
    await expect(status(page)).toContainText("Lượt đã ghi nhận");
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

  // 1. Story Focus Reading & clickable SVG map navigation + discovered persistence.
  await page.getByRole("button", { name: "Story", exact: true }).click();
  await page.getByRole("button", { name: "Đọc tập trung", exact: true }).click();
  await expect(page.locator(".workbench-root")).toHaveAttribute("data-focus-reading", "true");
  await page.getByRole("button", { name: "Đọc tập trung", exact: true }).click();
  await expect(page.locator(".workbench-root")).toHaveAttribute("data-focus-reading", "false");

  const mapPanel = page.getByRole("region", { name: "Bản đồ vị trí" });
  await mapPanel.getByRole("button", { name: "Mở & đi tới Hành lang" }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByRole("heading", { name: "Hành lang" })).toBeVisible();
  await mapPanel.getByRole("button", { name: "Mở & đi tới Phòng khách" }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();

  // 2. Visual relationship graph SVG + Character Profile drawer + Composer volume selector.
  const journalPanel = page.getByRole("region", { name: "Quan hệ & Nhật ký" });
  await expect(journalPanel.getByRole("img", { name: "Sơ đồ quan hệ trực quan" })).toBeVisible();
  await journalPanel.getByRole("button", { name: /Alice/ }).click();
  await expect(journalPanel.getByLabel("Hồ sơ Alice")).toBeVisible();

  await page.getByLabel("Âm lượng").selectOption("whisper");
  await page.getByLabel("Lời nói").fill("Nói nhỏ với Alice thôi.");
  await page.getByRole("button", { name: "Thêm vào hàng đợi" }).click();
  await expect(page.locator(".queue-content")).toContainText("thì thầm");
  await page.getByRole("button", { name: "Gửi lượt", exact: true }).click();
  await expect(status(page)).toContainText("Lượt đã ghi nhận");

  // 3. Branch Tree, Swipe switcher, and Edit historical turn.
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

  // 4. Creator Studio multi-room + multi-NPC + Export JSON + cleanup.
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

  // 5. Session persistence in localStorage across reload + responsive reflow.
  await page.reload();
  await expect(scene(page).getByRole("heading", { name: "Phòng khách" })).toBeVisible();
  await expect(log(page)).toContainText("Mình đổi ý rồi, chào Alice!");
  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});


test("wave 4 release b: adventure plugins, cinematic stage, read-only replay, asset studio and community worlds", async ({ page }) => {
  await open(page, "golden");

  // 1. Adventure Plugins (Phase 06): opt-in, Skill Tree, Crafting, Equipment & Quest progression.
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
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();

  await pluginPanel.getByRole("tab", { name: "Nhiệm vụ & Thành tựu" }).click();
  await expect(pluginPanel).toContainText("Hoàn thành");

  // 2. Cinematic Stage, Audio toggle & Read-Only Replay (Phase 07).
  await page.getByRole("button", { name: "Sân khấu VN", exact: true }).click();
  const stagePanel = page.getByRole("region", { name: "Phòng khách" });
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
  await expect(metrics(page).getByText("v1", { exact: true })).toBeVisible();

  // 3. Asset Studio Upload/Serve/Delete & Community World Install/Publish (Phase 05 & 08).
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
      '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><circle cx="8" cy="8" r="6" fill="#f0c575"/></svg>',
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

  // 4. Responsive overflow check.
  for (const width of [320, 1440]) {
    await page.setViewportSize({ width, height: 812 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(width);
  }
});
