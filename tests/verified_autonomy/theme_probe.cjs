const { chromium } = require("playwright-core");
const assert = require("node:assert/strict");

async function observe() {
  const [origin, phase] = process.argv.slice(2);
  assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
  const browser = await chromium.launch({channel: process.env.VANGUARD_TEST_BROWSER, headless: true});
  try {
    const page = await browser.newPage({viewport: {width: phase === "save" ? 320 : 1280, height: 720}});
    await page.route("**/*", route => new URL(route.request().url()).origin === origin
      ? route.continue() : route.abort());
    const response = await page.goto(origin);
    assert.equal(response.status(), 200);
    page.setDefaultTimeout(5000);

    const select = page.getByRole("combobox", {name: "Theme"});
    if (phase === "save") {
      assert.equal(await select.inputValue(), "light");
      await page.keyboard.press("Tab");
      assert.equal(await page.locator("select:focus-visible").count(), 1);
      await page.keyboard.press("ArrowDown");
      assert.equal(await select.inputValue(), "dark");
      await page.getByText("Current theme: light").waitFor();
      await page.keyboard.press("Tab");
      await page.keyboard.press("Enter");
      await page.getByText("Saved").waitFor();
      await page.getByText("Current theme: dark").waitFor();
      await page.goto(origin);
      assert.equal(await select.inputValue(), "dark");
    }
    const value = await select.inputValue();
    await page.getByText("Current theme: " + value).waitFor();
    for (const control of [select, page.getByRole("button", {name: "Save"})]) {
      const box = await control.boundingBox();
      assert(box && box.x >= 0 && box.x + box.width <= page.viewportSize().width);
    }
    console.log(value);
  } finally {
    await browser.close();
  }
}
observe().catch(error => { console.error(error); process.exitCode = 1; });
