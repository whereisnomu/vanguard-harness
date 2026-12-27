// Read-only public research. Use a fresh, disposable Edge context.
const dns = require("node:dns/promises");
const net = require("node:net");
const { chromium } = require(process.argv[2]);

function publicIPv4(address) {
  const [a, b] = address.split(".").map(Number);
  return net.isIPv4(address) && a !== 0 && a !== 10 && a !== 127 && a < 224 &&
    !(a === 169 && b === 254) && !(a === 172 && b >= 16 && b <= 31) &&
    !(a === 192 && b === 168) && !(a === 100 && b >= 64 && b <= 127) &&
    !(a === 198 && (b === 18 || b === 19));
}

async function checkUrl(value) {
  const url = new URL(value);
  const host = url.hostname.toLowerCase().replace(/\.$/, "");
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password ||
      (url.port && !["80", "443"].includes(url.port)) || host === "localhost" ||
      host.endsWith(".localhost") || host.endsWith(".local") || host.endsWith(".internal") ||
      host.includes(":")) throw new Error("Non-public URL");
  const addresses = await dns.lookup(host, { all: true, family: 4 });
  if (!addresses.length || addresses.some(({ address }) => !publicIPv4(address))) {
    throw new Error("Non-public address");
  }
}

async function main() {
  await checkUrl(process.argv[3]);
  const browser = await chromium.launch({ channel: "msedge", headless: true });
  try {
    const context = await browser.newContext({ serviceWorkers: "block", acceptDownloads: false });
    await context.route("**/*", async route => {
      try {
        await checkUrl(route.request().url());
        await route.continue();
      } catch {
        await route.abort().catch(() => {});
      }
    });
    const page = await context.newPage();
    await page.goto(process.argv[3], { waitUntil: "domcontentloaded", timeout: 35000 });
    process.stdout.write(await page.content());
    await context.close();
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  process.stderr.write(String(error.message));
  process.exitCode = 1;
});
