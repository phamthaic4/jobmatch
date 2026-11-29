import { expect, test } from "@playwright/test";

// User-owned CVs stay outside the repository. No API mocks or Gemini calls here.
const documentPath = process.env.JOBMATCH_SMOKE_DOCUMENT;
const apiBase = process.env.PLAYWRIGHT_API_URL ?? "http://127.0.0.1:8000";

test("real document upload, OCR preview, match and session against the running API", async ({ page }, testInfo) => {
  test.skip(!documentPath, "Set JOBMATCH_SMOKE_DOCUMENT to a local PDF/JPG/PNG for a real-API smoke test.");
  const health = await page.request.get(`${apiBase}/health`);
  expect(health.ok()).toBe(true);
  const state = await health.json();
  expect(state.model_loaded).toBe(true);
  expect(state.ocr_enabled, "Start the current API with JOBMATCH_ENABLE_OCR=1 for scanned CVs").toBe(true);

  const errors: string[] = [];
  const calls: string[] = [];
  page.on("pageerror", (error) => errors.push(error.message));
  page.on("request", (request) => {
    if (request.method() === "POST" && request.url().startsWith(apiBase)) calls.push(new URL(request.url()).pathname);
  });
  await page.goto("/");
  const cv = page.getByRole("textbox", { name: "Nội dung CV", exact: true });
  const jd = page.getByRole("textbox", { name: "Nội dung tin tuyển dụng", exact: true });
  const file = page.getByLabel("Tải CV PDF/JPG/PNG hoặc kéo thả vào đây");
  const response = page.waitForResponse((result) => result.url() === `${apiBase}/extract-skills` && result.request().method() === "POST");
  await file.setInputFiles(documentPath!);
  const extraction = await response;
  expect(extraction.status()).toBe(200);
  const body = await extraction.json();
  await expect.poll(async () => (await cv.inputValue()) === body.text).toBe(true);
  expect(body.text.trim().length).toBeGreaterThan(0);
  expect(body.skills.length).toBeGreaterThan(0);
  await expect(page.getByLabel("Kỹ năng trong CV gốc", { exact: true }).locator("mark")).toHaveCount(body.spans.length);
  const codepoints = Array.from(body.text as string);
  expect(body.spans.every((span: { start: number; end: number }) => span.start >= 0 && span.end > span.start && span.end <= codepoints.length)).toBe(true);
  expect(calls).toEqual(["/extract-skills"]);
  expect(await page.evaluate(() => localStorage.getItem("jobmatch.session.v1"))).toBeNull();

  const expectedSkills = process.env.JOBMATCH_SMOKE_SKILLS?.split(",").map((skill) => skill.trim()).filter(Boolean) ?? [];
  for (const skill of expectedSkills) expect((body.skills as string[]).includes(skill), `expected skill: ${skill}`).toBe(true);
  await jd.fill("Tuyển lập trình viên Full-stack. Yêu cầu JavaScript, React, Node.js, MySQL, Docker, Git, Python và SQL.");
  await page.getByRole("button", { name: "Phân tích gap", exact: true }).click();
  await expect(page.getByText(/^score \d/)).toBeVisible();
  expect(calls).toEqual(["/extract-skills", "/extract-skills", "/match"]);
  await expect(page.locator("main [role=alert]")).toHaveCount(0);
  await page.screenshot({ path: testInfo.outputPath("real-document-desktop.png") });

  await page.getByRole("link", { name: "Luyện phỏng vấn", exact: true }).click();
  await expect(page.getByRole("button", { name: "Sinh câu hỏi", exact: true })).toBeVisible();
  await page.getByRole("link", { name: "Analyzer", exact: true }).click();
  await expect.poll(async () => (await cv.inputValue()) === body.text).toBe(true);
  for (const warning of body.warnings as string[]) await expect(page.getByText(warning, { exact: true })).toBeVisible();
  await page.setViewportSize({ width: 320, height: 740 });
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(320);
  await page.screenshot({ path: testInfo.outputPath("real-document-mobile.png") });
  await page.getByRole("button", { name: "Xoá", exact: true }).click();
  await expect(cv).toBeEmpty();
  expect(await page.evaluate(() => localStorage.getItem("jobmatch.session.v1"))).toBeNull();
  expect(calls.some((path) => path === "/interview-prep")).toBe(false);
  expect(errors).toEqual([]);
});
