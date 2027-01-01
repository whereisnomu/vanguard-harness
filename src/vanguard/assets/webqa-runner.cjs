// Local browser QA. The Python entry point validates the manifest first.
const http = require("node:http");
const path = require("node:path");
const { createRequire } = require("node:module");

function proxyFor(origin, allowMutations) {
  const sockets = new Set();
  const server = http.createServer((req, res) => {
    let url;
    try { url = new URL(req.url); } catch { res.writeHead(403).end(); return; }
    const methods = allowMutations ? ["GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"] : ["GET", "HEAD"];
    if (url.origin !== origin || !methods.includes(req.method)) {
      res.writeHead(403).end(); return;
    }
    const headers = { ...req.headers, host: url.host };
    for (const key of ["proxy-authorization", "proxy-connection", "connection", "upgrade"]) delete headers[key];
    const upstream = http.request(url, { method: req.method, headers, timeout: 10000 }, response => {
      res.writeHead(response.statusCode, response.headers);
      response.pipe(res);
    });
    upstream.on("timeout", () => upstream.destroy());
    upstream.on("error", () => { if (!res.headersSent) res.writeHead(502); res.end(); });
    req.pipe(upstream);
  });
  server.on("connect", (_, socket) => socket.destroy());
  server.on("upgrade", (_, socket) => socket.destroy());
  server.on("connection", socket => {
    sockets.add(socket);
    socket.on("close", () => sockets.delete(socket));
  });
  return {
    async open() {
      await new Promise((resolve, reject) => {
        server.once("error", reject);
        server.listen(0, "127.0.0.1", resolve);
      });
      return "http://127.0.0.1:" + server.address().port;
    },
    async close() {
      for (const socket of sockets) socket.destroy();
      await new Promise(resolve => server.close(resolve));
    },
  };
}

async function stepCheck(page, step) {
  const timeout = 2000;
  const locator = step.role ? page.getByRole(step.role, { name: step.name, exact: true }) : null;
  switch (step.action) {
    case "visible": await locator.waitFor({ state: "visible", timeout }); break;
    case "hidden": await locator.waitFor({ state: "hidden", timeout }); break;
    case "focused": {
      const end = Date.now() + timeout;
      while (Date.now() < end) {
        if (await locator.evaluate(el => el === document.activeElement, null, { timeout: 250 }).catch(() => false)) return;
        await page.waitForTimeout(50);
      }
      throw new Error("Focus assertion failed");
    }
    case "click": await locator.click({ timeout }); break;
    case "fill": await locator.fill(step.value, { timeout }); break;
    case "press": await page.keyboard.press(step.key); break;
    default: throw new Error("Unsupported step");
  }
}

async function inspect(browser, manifest, viewport, axe) {
  const checks = [];
  let blocked = 0;
  const context = await browser.newContext({ viewport, serviceWorkers: "block", acceptDownloads: false });
  try {
    await context.route("**/*", async route => {
      const request = route.request();
      let permitted = false;
      try {
        permitted = new URL(request.url()).origin === manifest.origin &&
          (["GET", "HEAD"].includes(request.method()) || manifest.allow_mutations);
      } catch {}
      if (permitted) await route.continue();
      else { blocked++; await route.abort(); }
    });
    await context.routeWebSocket("**/*", socket => { blocked++; socket.close(); });
    const page = await context.newPage();
    try {
      const response = await page.goto(manifest.origin + manifest.path, { waitUntil: "domcontentloaded", timeout: 10000 });
      if (!response || response.status() >= 400) throw new Error("Navigation failed");
      checks.push({ id: "navigation", status: "pass" });
    } catch {
      checks.push({ id: "navigation", status: "fail" });
      checks.push({ id: "network", status: blocked ? "unknown" : "pass" });
      return { ...viewport, checks };
    }
    let stopped = false;
    for (const [index, step] of manifest.steps.entries()) {
      const id = "step-" + (index + 1) + "-" + step.action;
      if (stopped) { checks.push({ id, status: "unknown" }); continue; }
      try { await stepCheck(page, step); checks.push({ id, status: "pass" }); }
      catch { checks.push({ id, status: "fail" }); stopped = true; }
    }
    try {
      const fit = await page.evaluate(() => ({
        content: document.documentElement.scrollWidth,
        viewport: window.innerWidth,
      }));
      checks.push({ id: "horizontal-fit", status: fit.content <= fit.viewport ? "pass" : "fail" });
    } catch { checks.push({ id: "horizontal-fit", status: "unknown" }); }
    try {
      await page.evaluate(axe.source);
      const result = await page.evaluate(async () => {
        const scan = await window.axe.run(document, {
          runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"] },
        });
        return { violations: scan.violations.map(item => item.id), incomplete: scan.incomplete.length };
      });
      checks.push({ id: "axe", status: result.violations.length ? "fail" : result.incomplete ? "unknown" : "pass",
        rules: result.violations.filter(id => /^[a-z0-9-]{1,80}$/.test(id)), incomplete: result.incomplete });
    } catch { checks.push({ id: "axe", status: "unknown" }); }
    checks.push({ id: "network", status: blocked ? "unknown" : "pass" });
    return { ...viewport, checks };
  } finally { await context.close(); }
}

async function main() {
  const chunks = [];
  for await (const chunk of process.stdin) chunks.push(chunk);
  const manifest = JSON.parse(Buffer.concat(chunks).toString("utf8"));
  const localRequire = createRequire(path.join(path.resolve(process.argv[2]), "package.json"));
  const { chromium } = localRequire("playwright-core");
  const axe = localRequire("axe-core");
  const proxy = proxyFor(manifest.origin, manifest.allow_mutations);
  const proxyUrl = await proxy.open();
  let browser;
  let deadline;
  try {
    browser = await chromium.launch({
      channel: "msedge", headless: true, chromiumSandbox: true, timeout: 15000,
      args: ["--proxy-server=" + proxyUrl, "--proxy-bypass-list=<-loopback>",
        "--disable-background-networking", "--disable-quic", "--dns-prefetch-disable"],
    });
    const results = await Promise.race([
      (async () => {
        const items = [];
        for (const viewport of manifest.viewports) items.push(await inspect(browser, manifest, viewport, axe));
        return items;
      })(),
      new Promise((_, reject) => {
        deadline = setTimeout(() => reject(new Error("Run budget exceeded")), 135000);
      }),
    ]);
    process.stdout.write(JSON.stringify(results));
  } finally {
    clearTimeout(deadline);
    if (browser) await browser.close();
    await proxy.close();
  }
}

main().catch(() => { process.exitCode = 1; });
