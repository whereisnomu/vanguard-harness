// Optional browser smoke test. Uses the repository's existing Playwright Core.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { pathToFileURL } = require("node:url");
const { chromium } = require("../../integrations/fast-browser/node_modules/playwright-core");

const candidates = [process.env.CHROME_PATH,
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe",
  "C:/Program Files/Google/Chrome/Application/chrome.exe"].filter(Boolean);
const executablePath = candidates.find((candidate) => fs.existsSync(candidate));
if (!executablePath) throw new Error("Set CHROME_PATH to a Chromium browser executable.");

(async () => {
  const browser = await chromium.launch({ executablePath, headless: true });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, deviceScaleFactor: 1 });
    const errors = [];
    page.on("pageerror", (error) => errors.push(error.message));
    await page.goto(pathToFileURL(path.join(__dirname, "index.html")).href);
    await page.getByRole("heading", { name: "Поток разработки" }).waitFor();
    assert.equal(await page.getByRole("progressbar").getAttribute("aria-valuenow"), "60");
    if (process.argv.includes("--screenshot")) {
      await page.screenshot({ path: path.join(__dirname, "preview.png"), fullPage: true });
    }
    await page.getByRole("button", { name: "Открыть задачи" }).click();
    await page.getByRole("button", { name: "В работе", exact: true }).click();
    assert.equal(await page.locator("#all-tasks .task-row").count(), 1);
    await page.getByRole("button", { name: /Сборка рабочего экрана/ }).click();
    await page.getByRole("button", { name: "Завершить в примере" }).click();
    await page.getByRole("button", { name: "Обзор", exact: true }).click();
    assert.equal(await page.getByRole("progressbar").getAttribute("aria-valuenow"), "80");
    await page.getByRole("button", { name: "Настроить оформление" }).click();
    await page.getByRole("button", { name: "Светлая" }).click();
    await page.getByRole("button", { name: "Плотный" }).click();
    assert.equal(await page.locator("html").getAttribute("data-material"), "solid");
    await page.keyboard.press("Escape");
    assert.equal(await page.locator("dialog[open]").count(), 0);
    await page.getByRole("button", { name: "Все события" }).click();
    await page.getByRole("heading", { name: "События", exact: true }).waitFor();
    await page.setViewportSize({ width: 390, height: 844 });
    await page.getByRole("button", { name: "Обзор", exact: true }).click();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
    await page.emulateMedia({ reducedMotion: "reduce", forcedColors: "active" });
    await page.getByRole("button", { name: "Открыть задачи" }).click();
    await page.getByRole("heading", { name: "Задачи", exact: true }).waitFor();
    assert.deepEqual(errors, []);
    console.log("Liquid Glass browser smoke passed.");
  } finally {
    await browser.close();
  }
})().catch((error) => { console.error(error); process.exitCode = 1; });
