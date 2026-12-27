"use strict";

const { mkdtemp, rm } = require("node:fs/promises");
const { tmpdir } = require("node:os");
const { join } = require("node:path");
const { performance } = require("node:perf_hooks");
const { OriginProxy, loopbackURL } = require("./origin.cjs");

const MAX_SNAPSHOT = 8192;
const MAX_IMAGE_DATA = 350000;
const ACTION_TIMEOUT = 1500;
const SNAPSHOT_TIMEOUT = 500;

class ActionError extends Error {}

class BrowserSession {
  async open() {
    try {
      const { chromium } = require("playwright-core");
      this.profile = await mkdtemp(join(tmpdir(), "vanguard-fast-browser-"));
      this.proxy = new OriginProxy();
      const proxyURL = await this.proxy.open();
      this.context = await chromium.launchPersistentContext(this.profile, {
        channel: "msedge",
        headless: false,
        chromiumSandbox: true,
        timeout: 10000,
        handleSIGINT: false,
        handleSIGTERM: false,
        handleSIGHUP: false,
        acceptDownloads: false,
        serviceWorkers: "block",
        args: [
          "--no-first-run",
          "--disable-background-networking",
          `--proxy-server=${proxyURL}`,
          "--proxy-bypass-list=<-loopback>",
          "--disable-quic",
          "--disable-http2",
          "--dns-prefetch-disable",
          "--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1",
          "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
        ],
      });
      this.page = this.context.pages()[0] ?? await this.context.newPage();
      await this.context.route("**/*", (route) => this.route(route));
      await this.context.routeWebSocket("**/*", (socket) => socket.close());
      this.context.on("page", (page) => {
        if (page !== this.page) void page.close().catch(() => {});
      });
    } catch (error) {
      await this.close();
      throw new Error("Browser launch failed. Run project-local setup and check headed Edge availability.", {
        cause: error,
      });
    }
  }

  route(route) {
    const request = route.request();
    if (!this.proxy.allows(loopbackURL(request.url()))) return route.abort();
    try {
      // The first navigation of a popup may not yet have an associated frame.
      if (request.frame().page() !== this.page) return route.abort();
    } catch {
      return route.abort();
    }
    return route.continue();
  }

  async navigate(value) {
    const url = loopbackURL(value);
    const options = { timeout: 5000, waitUntil: "load" };
    if (this.proxy.origin !== url.origin) {
      this.proxy.select(undefined);
      await this.page.goto("about:blank", options);
      this.proxy.select(url.origin);
    }
    try {
      await this.page.goto(url.href, options);
    } catch (error) {
      this.proxy.select(undefined);
      throw error;
    }
  }

  async observe() {
    const snapshot = await this.page.locator("body").ariaSnapshot({ timeout: SNAPSHOT_TIMEOUT });
    return {
      snapshot: snapshot.slice(0, MAX_SNAPSHOT),
      snapshotTruncated: snapshot.length > MAX_SNAPSHOT,
    };
  }

  async act(step) {
    const { action, url, text, label, role, name, placeholder, value, timeoutMs, key, width, height } = step;
    const page = this.page;
    const options = { timeout: ACTION_TIMEOUT };
    if (action === "navigate") return this.navigate(url);
    if (action === "keyboard") return page.keyboard.press(key, options);
    if (action === "viewport") return page.setViewportSize({ width, height });
    if (action === "wait") {
      options.timeout = timeoutMs ?? ACTION_TIMEOUT;
      if (url !== undefined) {
        const expected = loopbackURL(url).href;
        return page.waitForURL((current) => current.href === expected, {
          ...options, waitUntil: "domcontentloaded",
        });
      }
      return page.getByText(text, { exact: true }).waitFor({ ...options, state: "visible" });
    }

    const locator = action === "click"
      ? page.getByRole(role, { name, exact: true })
      : label !== undefined
        ? page.getByLabel(label, { exact: true })
        : page.getByPlaceholder(placeholder, { exact: true });
    const matches = await locator.count();
    if (matches !== 1) {
      throw new ActionError(matches ? "Target is ambiguous." : "Target is missing or stale.");
    }
    // The action also resolves the strict locator, guarding against changes since the count.
    if (action === "click") return locator.click(options);
    if (action === "fill") return locator.fill(value, options);
    if (action === "select") return locator.selectOption({ value }, options);
    return locator.check(options);
  }

  async batch(actions) {
    const started = performance.now();
    if (!this.page) await this.open();
    const steps = [];
    const images = [];
    let imageBudget = MAX_IMAGE_DATA;
    let finalObservation;
    for (const step of actions) {
      const { action } = step;
      const stepStarted = performance.now();
      const result = { action };
      try {
        if (action === "inspect") {
          Object.assign(result, await this.observe());
        } else if (action === "screenshot") {
          const format = step.format ?? "jpeg";
          const buffer = await this.page.screenshot({
            type: format, ...(format === "jpeg" ? { quality: 55 } : {}),
            fullPage: false, timeout: ACTION_TIMEOUT,
          });
          const data = buffer.toString("base64");
          if (data.length > imageBudget) throw new ActionError("Batch screenshot data limit exceeded.");
          imageBudget -= data.length;
          result.imageIndex = images.length;
          images.push({ type: "image", data, mimeType: format === "png" ? "image/png" : "image/jpeg" });
        } else {
          await this.act(step);
        }
        if (steps.length === actions.length - 1) {
          finalObservation = action === "inspect"
            ? { snapshot: result.snapshot, snapshotTruncated: result.snapshotTruncated }
            : await this.observe();
        }
      } catch (cause) {
        let error = "Browser action failed, timed out, or its target changed.";
        if (cause instanceof ActionError) error = cause.message;
        else if (action === "navigate") {
          error = "Local navigation failed, timed out, or was blocked by the origin policy.";
        } else if (action === "inspect") error = "Accessibility inspection failed.";
        return {
          steps, images, failedIndex: steps.length, error,
          totalMs: Math.round(performance.now() - started),
        };
      }
      steps.push({ ...result, ms: Math.round(performance.now() - stepStarted) });
    }
    return {
      steps, images, ...finalObservation,
      totalMs: Math.round(performance.now() - started),
    };
  }

  async close() {
    this.page = undefined;
    try {
      if (this.proxy) await this.proxy.close();
      if (this.context) await this.context.close();
    } finally {
      this.proxy = undefined;
      this.context = undefined;
      if (this.profile) {
        await rm(this.profile, { recursive: true, force: true, maxRetries: 8, retryDelay: 100 });
        this.profile = undefined;
      }
    }
  }
}

module.exports = { BrowserSession };
