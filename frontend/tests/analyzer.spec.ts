import { expect, test, type Page } from "@playwright/test";
import { MAX_DOCUMENT_BYTES } from "@/lib/types";

const sessionKey = "jobmatch.session.v1";
const apiBase = process.env.PLAYWRIGHT_API_URL ?? "http://127.0.0.1:8000";
const apiOrigin = new URL(apiBase).origin;
const apiPaths = new Set(["/health", "/extract-skills", "/match", "/interview-prep"]);
const analyseButton = (page: Page) => page.getByRole("button", { name: "Phân tích gap", exact: true });
const score = (page: Page) => page.getByText(/^score \d/);
const cvInput = (page: Page) => page.getByRole("textbox", { name: "Nội dung CV", exact: true });
const jdInput = (page: Page) => page.getByRole("textbox", { name: "Nội dung tin tuyển dụng", exact: true });
const editor = (page: Page, side: "CV" | "JD") => page.getByRole("textbox", { name: `Thêm kỹ năng cho ${side}`, exact: true });

async function mockApi(page: Page) {
  const state = {
    matches: [] as { cv_skills: string[]; jd_skills: string[] }[],
    extracts: [] as string[],
    interviewStatus: 200,
    interviewError: "GOOGLE_API_KEY is not configured",
    matchStatus: 200,
    beforeMatch: null as (() => Promise<void>) | null,
    beforePdf: null as (() => Promise<void>) | null,
    pdfStatus: 200,
    pdfError: "PDF không đọc được; hãy xuất lại hoặc dán text.",
    pdfCalls: 0,
    pdfPageCount: 2,
    pdfText: "  \n\u{1F4BC} CV Python\nPython <script>alert('x')</script>",
    pdfWarnings: [] as string[],
    ocrEnabled: false as boolean | undefined,
  };
  // Same-origin API mocking must not intercept pages, Next chunks or navigation.
  await page.route((url) => url.origin === apiOrigin && apiPaths.has(url.pathname), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    const json = (body: unknown, status = 200) => route.fulfill({
      status, contentType: "application/json", headers: { "Access-Control-Allow-Origin": "*" }, body: JSON.stringify(body),
    });
    if (request.method() === "OPTIONS") {
      await route.fulfill({ status: 204, headers: { "Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "GET, POST" } });
    } else if (path === "/health") {
      await json({ status: "ok", backend: "onnx", model_loaded: true, gemini_configured: true, ocr_enabled: state.ocrEnabled, model_dir: "test", version: "test" });
    } else if (path === "/extract-skills" && request.headers()["content-type"]?.startsWith("multipart/form-data")) {
      state.pdfCalls += 1;
      await state.beforePdf?.();
      if (state.pdfStatus !== 200) {
        await json({ detail: state.pdfError }, state.pdfStatus);
        return;
      }
      const spans = [...state.pdfText.matchAll(/Python/g)].map((match) => ({
        skill: "python", start: Array.from(state.pdfText.slice(0, match.index)).length,
        end: Array.from(state.pdfText.slice(0, match.index)).length + 6,
      }));
      await json({ text: state.pdfText, skills: ["python"], spans, page_count: state.pdfPageCount, warnings: state.pdfWarnings,
        count: 1, latency_ms: 1, model: "test", backend: "onnx" });
    } else if (path === "/extract-skills") {
      const { text } = request.postDataJSON() as { text: string };
      state.extracts.push(text);
      const skills = text.includes("NO_SKILLS") ? [] : text.startsWith("CV") ? ["python"] : ["python", "sql"];
      await json({ text, page_count: null, warnings: [], skills, spans: [], count: skills.length, latency_ms: 1, model: "test", backend: "onnx" });
    } else if (path === "/match") {
      const input = request.postDataJSON() as { cv_skills: string[]; jd_skills: string[] };
      state.matches.push(input);
      await state.beforeMatch?.();
      if (state.matchStatus !== 200) {
        await json({ detail: "Match temporarily unavailable" }, state.matchStatus);
        return;
      }
      const cv = [...new Set(input.cv_skills.map((s) => s.toLowerCase()))];
      const jd = [...new Set(input.jd_skills.map((s) => s.toLowerCase()))];
      const matched = jd.filter((s) => cv.includes(s));
      const missing = jd.filter((s) => !cv.includes(s));
      const extra = cv.filter((s) => !jd.includes(s));
      const value = matched.length / jd.length;
      await json({ matched, missing, extra, score: value, matched_count: matched.length, missing_count: missing.length, extra_count: extra.length,
        score_breakdown: { tfidf_cosine: value, overlap_ratio: value, tfidf_weight: 0.6, overlap_weight: 0.4, formula: "0.6 * tfidf_cosine + 0.4 * overlap_ratio" } });
    } else if (path === "/interview-prep") {
      if (state.interviewStatus !== 200) {
        await json({ detail: state.interviewError }, state.interviewStatus);
        return;
      }
      const { num_questions } = request.postDataJSON() as { num_questions: number };
      await json({ questions: Array.from({ length: num_questions }, (_, i) => ({ skill: "sql", difficulty: "intermediate", question: `Câu hỏi kiểm thử ${i + 1}`, why: "Kiểm tra truy vấn." })), missing_skills: ["sql"], focus_skills: ["sql"], model: "test-gemini", latency_ms: 10 });
    } else {
      await route.abort();
    }
  });
  return state;
}

async function openAnalysis(page: Page, cv = "CV python", jd = "JD python sql") {
  await page.goto("/");
  await expect(page.getByText(/Gemini đã cấu hình/)).toBeVisible();
  await cvInput(page).fill(cv);
  await jdInput(page).fill(jd);
  await analyseButton(page).click();
}

async function stored(page: Page) {
  return page.evaluate((key) => localStorage.getItem(key), sessionKey);
}

test("extract, edit chips, persist and restore on navigation", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toHaveText("score 0.5000");
  await editor(page, "CV").fill("sql");
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toHaveText("score 1.0000");
  expect(api.matches.at(-1)?.cv_skills).toEqual(["python", "sql"]);
  await page.getByRole("link", { name: "Luyện theo kỹ năng JD" }).click();
  await expect(page.getByRole("button", { name: "Sinh câu hỏi", exact: true })).toBeEnabled();
  await page.getByRole("link", { name: "Analyzer", exact: true }).click();
  await expect(cvInput(page)).toHaveValue("CV python");
  await expect(score(page)).toHaveText("score 1.0000");
});

for (const side of ["CV", "JD"] as const) {
  test(`editing ${side} invalidates score and interview session`, async ({ page }) => {
    await mockApi(page);
    await openAnalysis(page);
    await expect(score(page)).toBeVisible();
    await (side === "CV" ? cvInput(page) : jdInput(page)).fill("Changed input");
    await expect(score(page)).toHaveCount(0);
    expect(await stored(page)).toBeNull();
    await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
    await expect(page.getByRole("button", { name: "Sinh câu hỏi", exact: true })).toHaveCount(0);
  });
}

test("reset clears saved interview data", async ({ page }) => {
  await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  await page.getByRole("button", { name: "Xoá", exact: true }).click();
  await expect(cvInput(page)).toBeEmpty();
  expect(await stored(page)).toBeNull();
  await page.goto("/interview");
  await expect(page.getByRole("link", { name: "Về Analyzer" })).toBeVisible();
});

test("empty CV and deleting the last chip keep correction available", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page, "");
  await expect(score(page)).toHaveText("score 0.0000");
  expect(api.extracts).toEqual(["JD python sql"]);
  await editor(page, "CV").fill("python");
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toHaveText("score 0.5000");
  await page.getByRole("button", { name: /Xoá python/ }).first().click();
  await expect(score(page)).toHaveText("score 0.0000");
  await expect(editor(page, "CV")).toBeEnabled();
  await expect(page.getByRole("link", { name: "Sinh câu hỏi từ 2 kỹ năng thiếu" })).toBeVisible();
});

test("no extracted skills on either side can be corrected", async ({ page }) => {
  await mockApi(page);
  await openAnalysis(page, "CV NO_SKILLS", "JD NO_SKILLS");
  await expect(page.locator("main [role='alert']")).toContainText("Chưa có kỹ năng JD");
  await expect(editor(page, "CV")).toBeEnabled();
  await editor(page, "JD").fill("python");
  await editor(page, "JD").press("Enter");
  await expect(score(page)).toHaveText("score 0.0000");
  await editor(page, "CV").fill("python");
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toHaveText("score 1.0000");
});

test("chip mutations serialize and late match cannot undo reset", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  let release!: () => void;
  api.beforeMatch = () => new Promise<void>((resolve) => { release = resolve; });
  await editor(page, "CV").fill("sql");
  await editor(page, "CV").press("Enter");
  await expect(editor(page, "CV")).toBeDisabled();
  await expect(editor(page, "JD")).toBeDisabled();
  await expect.poll(() => api.matches.length).toBe(2);
  await page.getByRole("button", { name: "Xoá", exact: true }).click();
  const response = page.waitForResponse((r) => r.url().endsWith("/match"));
  release();
  await response;
  await expect(analyseButton(page)).toBeEnabled();
  await expect(score(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
});

test("late match after navigation cannot repopulate a session", async ({ page }) => {
  const api = await mockApi(page);
  let release!: () => void;
  api.beforeMatch = () => new Promise<void>((resolve) => { release = resolve; });
  await openAnalysis(page);
  await expect.poll(() => api.matches.length).toBe(1);
  await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
  await expect(page.getByRole("link", { name: "Về Analyzer" })).toBeVisible();
  const response = page.waitForResponse((r) => r.url().endsWith("/match"));
  release();
  await response;
  expect(await stored(page)).toBeNull();
});

test("failed rematch hides old score and can be retried", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  api.matchStatus = 502;
  await editor(page, "CV").fill("sql");
  await editor(page, "CV").press("Enter");
  await expect(page.locator("main [role='alert']")).toContainText("Match temporarily unavailable");
  await expect(score(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  api.matchStatus = 200;
  await page.getByRole("button", { name: /Xoá sql/ }).first().click();
  await expect(score(page)).toHaveText("score 0.5000");
});

test("interview errors do not resurrect old questions", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
  await page.getByRole("button", { name: "Sinh câu hỏi", exact: true }).click();
  await expect(page.locator("ol li")).toHaveCount(5);
  api.interviewStatus = 503;
  await page.getByRole("button", { name: "Sinh câu hỏi", exact: true }).click();
  await expect(page.locator("main [role='alert']")).toContainText("GOOGLE_API_KEY");
  await expect(page.locator("ol li")).toHaveCount(0);
  api.interviewStatus = 200;
  await page.getByRole("button", { name: "Sinh câu hỏi", exact: true }).click();
  await expect(page.locator("ol li")).toHaveCount(5);
});

for (const [status, message] of [[503, "Máy chủ đang bận. Vui lòng thử lại sau."], [429, "Đã đạt giới hạn yêu cầu của bản demo."]] as const) {
  test(`interview ${status} guardrail is not misreported as a missing API key`, async ({ page }) => {
    const api = await mockApi(page);
    await openAnalysis(page);
    await expect(score(page)).toBeVisible();
    await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
    api.interviewStatus = status;
    api.interviewError = message;
    await page.getByRole("button", { name: "Sinh câu hỏi", exact: true }).click();
    const alert = page.locator("main [role='alert']");
    await expect(alert).toContainText(message);
    await expect(alert).not.toContainText("GOOGLE_API_KEY");
    await expect(page.locator("ol li")).toHaveCount(0);
    await expect(page.getByRole("button", { name: "Sinh câu hỏi", exact: true })).toBeEnabled();
  });
}

test("malformed storage does not crash either route", async ({ page }) => {
  await mockApi(page);
  await page.addInitScript((key) => localStorage.setItem(key, '{"jdSkills":null}'), sessionKey);
  await page.goto("/interview");
  await expect(page.getByRole("link", { name: "Về Analyzer" })).toBeVisible();
  await page.goto("/");
  await expect(analyseButton(page)).toBeEnabled();
});

test("equal overlap contributions have equal bar widths", async ({ page }) => {
  await mockApi(page);
  await openAnalysis(page);
  await editor(page, "CV").fill("sql");
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toHaveText("score 1.0000");
  const bars = page.locator("section").filter({ has: page.getByRole("heading", { name: "Độ khớp kỹ năng", exact: true }) }).locator("li [style]");
  const widths = await bars.evaluateAll((els) => els.map((el) => (el as HTMLElement).style.width));
  expect(widths).toHaveLength(2);
  expect(new Set(widths).size).toBe(1);
});

test("mobile layout has no page overflow", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test("removing the last JD skill hides score until corrected", async ({ page }) => {
  await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  await page.getByRole("button", { name: "Xoá sql khỏi JD", exact: true }).click();
  await expect(score(page)).toHaveText("score 1.0000");
  await page.getByRole("button", { name: "Xoá python khỏi JD", exact: true }).click();
  await expect(score(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  await expect(editor(page, "JD")).toBeEnabled();
  await editor(page, "JD").fill("python");
  await editor(page, "JD").press("Enter");
  await expect(score(page)).toHaveText("score 1.0000");
});

test("blank JD is rejected without extraction", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page, "CV python", " ");
  await expect(page.locator("main [role='alert']")).toContainText("Tin tuyển dụng đang trống");
  expect(api.extracts).toEqual([]);
  expect(api.matches).toEqual([]);
});

test("long skill chip stays inside the mobile viewport", async ({ page }) => {
  await page.setViewportSize({ width: 320, height: 740 });
  await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  await editor(page, "CV").fill("long-skill-".repeat(12));
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

const pdfInput = (page: Page) => page.getByLabel("Tải CV PDF/JPG/PNG hoặc kéo thả vào đây");
const pdfFile = { name: "cv.pdf", mimeType: "application/pdf", buffer: Buffer.from("%PDF-test") };
const cvHighlights = (page: Page) => page.getByLabel("Kỹ năng trong CV gốc", { exact: true });

test("configured document cap is displayed and enforced before upload", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  const limitMiB = MAX_DOCUMENT_BYTES / (1024 * 1024);
  await expect(page.getByText(`Một tệp tối đa ${limitMiB} MiB`, { exact: false })).toBeVisible();
  await pdfInput(page).setInputFiles({
    name: "at-limit.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(MAX_DOCUMENT_BYTES),
  });
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  expect(api.pdfCalls).toBe(1);
  await pdfInput(page).setInputFiles({
    name: "too-large.pdf", mimeType: "application/pdf", buffer: Buffer.alloc(MAX_DOCUMENT_BYTES + 1),
  });
  await expect(page.locator("main [role='alert']")).toContainText(`Tệp vượt quá ${limitMiB} MiB`);
  expect(api.pdfCalls).toBe(1);
  expect(api.matches).toHaveLength(0);
  expect(await stored(page)).toBeNull();
});

test("PDF preview preserves Unicode offsets, escapes HTML and waits for analysis", async ({ page }) => {
  const api = await mockApi(page);
  api.pdfWarnings = ["Trang 2 không có text; kiểm tra trước khi phân tích."];
  await page.goto("/");
  await pdfInput(page).setInputFiles(pdfFile);
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  await expect(cvHighlights(page)).toHaveText(api.pdfText);
  await expect(cvHighlights(page).locator("mark")).toHaveText(["Python", "Python"]);
  await expect(cvHighlights(page).locator("script")).toHaveCount(0);
  await expect(page.getByText("Trang 2 không có text; kiểm tra trước khi phân tích.")).toBeVisible();
  expect(api.matches).toHaveLength(0);
  expect(api.extracts).toHaveLength(0);
  expect(await stored(page)).toBeNull();
  await jdInput(page).fill("JD python sql");
  await analyseButton(page).click();
  await expect(score(page)).toHaveText("score 0.5000");
  expect(api.extracts).toEqual(["JD python sql"]);
  expect(api.pdfCalls).toBe(1);
  await editor(page, "CV").fill("sql");
  await editor(page, "CV").press("Enter");
  await expect(score(page)).toHaveText("score 1.0000");
  await expect(cvHighlights(page).locator("mark")).toHaveCount(2);
  await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
  await page.getByRole("link", { name: "Analyzer", exact: true }).click();
  await expect(cvHighlights(page)).toHaveText(api.pdfText);
  await expect(page.getByText("Trang 2 không có text; kiểm tra trước khi phân tích.")).toBeVisible();
  await cvInput(page).fill("CV python changed");
  await expect(cvHighlights(page)).toHaveCount(0);
  await expect(score(page)).toHaveCount(0);
  await analyseButton(page).click();
  await expect(score(page)).toBeVisible();
  expect(api.extracts).toContain("CV python changed");
});

test("PDF failures revoke old results and the same file can be retried", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  api.pdfStatus = 422;
  await pdfInput(page).setInputFiles(pdfFile);
  await expect(page.locator("main [role='alert']")).toContainText("PDF không đọc được");
  await expect(cvInput(page)).toHaveValue("CV python");
  await expect(score(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  await expect(page.getByText(/Đọc tài liệu.*— Lỗi/)).toBeVisible();
  api.pdfStatus = 200;
  await pdfInput(page).setInputFiles(pdfFile);
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  expect(api.pdfCalls).toBe(2);
});

for (const kind of ["wrong-type", "empty", "oversize"] as const) {
  test(`PDF client rejects ${kind} without uploading`, async ({ page }) => {
    const api = await mockApi(page);
    await openAnalysis(page);
    await expect(score(page)).toBeVisible();
    await pdfInput(page).setInputFiles({
      name: kind === "wrong-type" ? "cv.txt" : "cv.pdf",
      mimeType: kind === "wrong-type" ? "text/plain" : "application/pdf",
      buffer: kind === "oversize" ? Buffer.alloc(MAX_DOCUMENT_BYTES + 1) : Buffer.from(kind === "empty" ? "" : "text"),
    });
    await expect(page.locator("main [role='alert']")).toBeVisible();
    expect(api.pdfCalls).toBe(0);
    await expect(score(page)).toHaveCount(0);
    expect(await stored(page)).toBeNull();
  });
}

for (const action of ["reset", "edit", "navigate", "replace"] as const) {
  test(`late PDF cannot undo ${action}`, async ({ page }) => {
    const api = await mockApi(page);
    let release!: () => void;
    api.beforePdf = () => new Promise<void>((resolve) => { release = resolve; });
    await page.goto("/");
    await pdfInput(page).setInputFiles(pdfFile);
    await expect.poll(() => api.pdfCalls).toBe(1);
    await expect(page.getByText(/Đọc tài liệu.*— Đang chờ phản hồi/)).toBeVisible();
    if (action === "reset") await page.getByRole("button", { name: "Xoá", exact: true }).click();
    if (action === "edit") await cvInput(page).fill("Text thay thế");
    if (action === "navigate") {
      await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
      await expect(page.getByRole("link", { name: "Về Analyzer" })).toBeVisible();
    }
    if (action === "replace") {
      await pdfInput(page).setInputFiles({ name: "bad.txt", mimeType: "text/plain", buffer: Buffer.from("bad") });
      await expect(page.locator("main [role='alert']")).toBeVisible();
    }
    const response = page.waitForResponse((r) => r.url().endsWith("/extract-skills"));
    release();
    await (await response).finished();
    if (action === "reset") await expect(cvInput(page)).toBeEmpty();
    if (action === "edit") await expect(cvInput(page)).toHaveValue("Text thay thế");
    await expect(cvHighlights(page)).toHaveCount(0);
    expect(await stored(page)).toBeNull();
    expect(api.matches).toHaveLength(0);
  });
}

test("editing JD during PDF upload preserves the pending CV preview", async ({ page }) => {
  const api = await mockApi(page);
  let release!: () => void;
  api.beforePdf = () => new Promise<void>((resolve) => { release = resolve; });
  await page.goto("/");
  await pdfInput(page).setInputFiles(pdfFile);
  await expect.poll(() => api.pdfCalls).toBe(1);
  await jdInput(page).fill("JD python sql");
  await expect(page.getByText(/Đọc tài liệu.*— Đang chờ phản hồi/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Đang đọc tài liệu…" })).toBeDisabled();
  release();
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  await expect(jdInput(page)).toHaveValue("JD python sql");
  await expect(cvHighlights(page).locator("mark")).toHaveCount(2);
  expect(api.matches).toHaveLength(0);
  await analyseButton(page).click();
  await expect(score(page)).toHaveText("score 0.5000");
  expect(api.extracts).toEqual(["JD python sql"]);
});

test("PDF can be dropped and remains usable on a 320px screen", async ({ page }) => {
  const api = await mockApi(page);
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/");
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["%PDF-test"], "cv.pdf", { type: "application/pdf" }));
    return data;
  });
  await pdfInput(page).locator("..").dispatchEvent("drop", { dataTransfer: transfer });
  await transfer.dispose();
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  await expect(cvHighlights(page).locator("mark")).toHaveCount(2);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test("text limit counts Unicode codepoints and does not truncate", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page, "CV " + "a".repeat(8000));
  await expect(page.locator("main [role='alert']")).toContainText("vượt giới hạn 8000");
  expect(api.extracts).toHaveLength(0);
  const text = "CV " + "\u{1F4BC}".repeat(4000);
  await cvInput(page).fill(text);
  await analyseButton(page).click();
  await expect(score(page)).toBeVisible();
  expect(api.extracts).toContain(text);
  await expect(cvInput(page)).toHaveValue(text);
});

test("health check timeout recovers through refresh", async ({ page }) => {
  await mockApi(page);
  await page.route("**/health", () => {});
  await page.goto("/");
  await expect(page.getByText(/API quá thời gian chờ/)).toBeVisible({ timeout: 10_000 });
  await page.unroute("**/health");
  await page.getByRole("button", { name: "Kiểm tra lại API" }).click();
  await expect(page.getByText(/Gemini đã cấu hình/)).toBeVisible();
});

for (const format of ["png", "jpeg"] as const) {
  test(`${format} OCR preview shares highlights, cache and editable text flow`, async ({ page }) => {
    const api = await mockApi(page);
    api.pdfPageCount = 1;
    api.pdfWarnings = ["Đã dùng OCR cho ảnh. Hãy kiểm tra và sửa text trước khi phân tích."];
    await page.goto("/");
    await pdfInput(page).setInputFiles({ name: `cv.${format}`, mimeType: `image/${format}`, buffer: Buffer.from("image fixture") });
    await expect(cvInput(page)).toHaveValue(api.pdfText);
    await expect(page.getByText(`cv.${format} · 1 trang`)).toBeVisible();
    await expect(page.getByText(api.pdfWarnings[0])).toBeVisible();
    await expect(cvHighlights(page).locator("mark")).toHaveText(["Python", "Python"]);
    expect(api.matches).toHaveLength(0);
    expect(await stored(page)).toBeNull();
    await jdInput(page).fill("JD python sql");
    await analyseButton(page).click();
    await expect(score(page)).toHaveText("score 0.5000");
    expect(api.pdfCalls).toBe(1);
    expect(api.extracts).toEqual(["JD python sql"]);
    await cvInput(page).fill("CV Python corrected after OCR");
    await expect(cvHighlights(page)).toHaveCount(0);
    await expect(page.getByText(api.pdfWarnings[0])).toHaveCount(0);
    await expect(score(page)).toHaveCount(0);
    await analyseButton(page).click();
    await expect(score(page)).toBeVisible();
    expect(api.extracts).toContain("CV Python corrected after OCR");
  });
}

for (const kind of ["mime-mismatch", "empty", "oversize"] as const) {
  test(`image client rejects ${kind} with readable Vietnamese and no upload`, async ({ page }) => {
    const api = await mockApi(page);
    await openAnalysis(page);
    await expect(score(page)).toBeVisible();
    await pdfInput(page).setInputFiles({
      name: "cv.png", mimeType: kind === "mime-mismatch" ? "image/jpeg" : "image/png",
      buffer: kind === "oversize" ? Buffer.alloc(MAX_DOCUMENT_BYTES + 1) : Buffer.from(kind === "empty" ? "" : "image"),
    });
    await expect(page.locator("main [role='alert']")).toContainText(
      kind === "mime-mismatch" ? "không khớp" : kind === "empty" ? "Tệp đang trống"
        : `Tệp vượt quá ${MAX_DOCUMENT_BYTES / (1024 * 1024)} MiB`,
    );
    expect(api.pdfCalls).toBe(0);
    await expect(score(page)).toHaveCount(0);
    expect(await stored(page)).toBeNull();
  });
}

test("OCR configuration error keeps old text but revokes score and allows image retry", async ({ page }) => {
  const api = await mockApi(page);
  await openAnalysis(page);
  await expect(score(page)).toBeVisible();
  const image = { name: "scan.png", mimeType: "image/png", buffer: Buffer.from("image fixture") };
  api.pdfStatus = 422;
  api.pdfError = "OCR chưa bật. Hãy bật JOBMATCH_ENABLE_OCR=1 trên máy chủ hoặc dán text.";
  await pdfInput(page).setInputFiles(image);
  await expect(page.locator("main [role='alert']")).toContainText("JOBMATCH_ENABLE_OCR=1");
  await expect(cvInput(page)).toHaveValue("CV python");
  await expect(score(page)).toHaveCount(0);
  expect(await stored(page)).toBeNull();
  api.pdfStatus = 200;
  await pdfInput(page).setInputFiles(image);
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  expect(api.pdfCalls).toBe(2);
  expect(api.matches).toHaveLength(1);
});

test("late image OCR cannot overwrite a newer PDF preview", async ({ page }) => {
  const api = await mockApi(page);
  let release!: () => void;
  api.beforePdf = () => new Promise<void>((resolve) => { release = resolve; });
  await page.goto("/");
  await pdfInput(page).setInputFiles({ name: "old.png", mimeType: "image/png", buffer: Buffer.from("image fixture") });
  await expect.poll(() => api.pdfCalls).toBe(1);
  api.beforePdf = null;
  await pdfInput(page).setInputFiles(pdfFile);
  await expect(page.getByText("cv.pdf · 2 trang")).toBeVisible();
  api.pdfText = "Old OCR Python";
  const response = page.waitForResponse((r) => r.url().endsWith("/extract-skills"));
  release();
  await (await response).finished();
  await expect(cvInput(page)).not.toHaveValue("Old OCR Python");
  await expect(page.getByText("cv.pdf · 2 trang")).toBeVisible();
  expect(await stored(page)).toBeNull();
});

test("image OCR dropzone fits a real 320px viewport", async ({ page }) => {
  const api = await mockApi(page);
  api.pdfWarnings = ["Đã dùng OCR cho ảnh. Hãy kiểm tra và sửa text trước khi phân tích."];
  await page.setViewportSize({ width: 320, height: 740 });
  await page.goto("/");
  const transfer = await page.evaluateHandle(() => {
    const data = new DataTransfer();
    data.items.add(new File(["image fixture"], "cv.png", { type: "image/png" }));
    return data;
  });
  await pdfInput(page).locator("..").dispatchEvent("drop", { dataTransfer: transfer });
  await transfer.dispose();
  await expect(cvInput(page)).toHaveValue(api.pdfText);
  await expect(page.getByText(api.pdfWarnings[0])).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
});

test("header reports OCR opt-in separately from healthy model and refreshes", async ({ page }) => {
  const api = await mockApi(page);
  await page.goto("/");
  await expect(page.getByText(/model ok · OCR tắt/)).toBeVisible();
  api.ocrEnabled = true;
  await page.getByRole("button", { name: "Kiểm tra lại API" }).click();
  await expect(page.getByText(/OCR bật \(cấu hình\)/)).toBeVisible();
});

test("header identifies legacy APIs that do not report OCR support", async ({ page }) => {
  const api = await mockApi(page);
  api.ocrEnabled = undefined;
  await page.goto("/");
  await expect(page.getByText(/API cũ · chưa xác nhận OCR/)).toBeVisible();
});
