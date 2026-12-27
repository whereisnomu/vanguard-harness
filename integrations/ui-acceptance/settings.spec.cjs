const { test, expect } = require('@playwright/test');
const AxeBuilder = require('@axe-core/playwright').default;
const { spawn } = require('node:child_process');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const root = path.resolve(__dirname, '../..');
const python = process.env.VANGUARD_PYTHON || 'python';
const artifactRoot = process.env.VANGUARD_UI_ARTIFACTS || path.join(root, '.vanguard-ui-artifacts');
const sizes = [{ name: '1280x800', width: 1280, height: 800 }, { name: '390x844', width: 390, height: 844 }];

async function startApp(store) {
  const code = [
    'import json,sys,time',
    'from pathlib import Path',
    'from vanguard.app_runtime import AppRuntime',
    'root=Path.cwd()',
    'app=root/"tests"/"fixtures"/"outcome-ui"/"app.py"',
    'runtime=AppRuntime([sys.executable,str(app),"--host","{host}","--port","{port}","--store",sys.argv[1]],cwd=root,timeout=15)',
    'runtime.start()',
    'print(json.dumps({"origin":runtime.origin}),flush=True)',
    'sys.stdin.readline()',
    'runtime.stop()',
  ].join(';');
  const child = spawn(python, ['-u', '-c', code, store], { cwd: root, stdio: ['pipe', 'pipe', 'pipe'] });
  let output = '';
  const origin = await new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('AppRuntime readiness exceeded 15 seconds')), 16000);
    child.stdout.on('data', chunk => {
      output += chunk;
      const line = output.split(/\r?\n/)[0];
      try { clearTimeout(timer); resolve(JSON.parse(line).origin); } catch {}
    });
    child.once('error', error => { clearTimeout(timer); reject(error); });
    child.once('exit', code => { clearTimeout(timer); reject(new Error(`AppRuntime exited before readiness: ${code}`)); });
  });
  return { origin, stop: () => new Promise(resolve => { child.stdin.end('\n'); child.once('exit', resolve); }) };
}

async function evidence(page, testInfo, label) {
  const base = path.join(artifactRoot, testInfo.title.replace(/[^a-z0-9]+/gi, '-').toLowerCase(), label);
  fs.mkdirSync(base, { recursive: true });
  const screenshotPath = path.join(base, 'screen.png');
  await page.screenshot({ path: screenshotPath, fullPage: true });
  const baseline = path.join(process.env.VANGUARD_UI_BASELINES || path.join(__dirname, 'baselines'), `${label}.png`);
  let baselineResult = 'baseline_mismatch: approved baseline is absent';
  if (fs.existsSync(baseline)) {
    const crypto = require('node:crypto');
    const digest = file => crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex');
    baselineResult = digest(screenshotPath) === digest(baseline) ? 'match' : 'baseline_mismatch: screenshot differs';
  }
  fs.writeFileSync(path.join(base, 'dom.html'), await page.locator('html').evaluate(node => node.outerHTML));
  fs.writeFileSync(path.join(base, 'geometry.json'), JSON.stringify(await page.evaluate(() => ({
    viewport: { width: innerWidth, height: innerHeight }, document: { width: document.documentElement.scrollWidth, height: document.documentElement.scrollHeight },
    elements: [...document.querySelectorAll('main, h1, form, fieldset, #save')].map(e => ({ tag: e.tagName, id: e.id, rect: e.getBoundingClientRect().toJSON() })),
  })), null, 2));
  const axe = await new AxeBuilder({ page }).analyze();
  fs.writeFileSync(path.join(base, 'axe.json'), JSON.stringify(axe, null, 2));
  fs.writeFileSync(path.join(base, 'environment.json'), JSON.stringify({ criterion: 'AC-08/AC-09', viewport: page.viewportSize(), locale: 'ru-RU', timezone: 'Europe/Moscow', reducedMotion: 'reduce', deviceScaleFactor: 1, baseline: baselineResult }, null, 2));
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
  expect(axe.violations, JSON.stringify(axe.violations.map(v => v.id))).toHaveLength(0);
}

test('settings persistence, recovery, keyboard focus and responsive states', async ({ browser }, testInfo) => {
  fs.mkdirSync(artifactRoot, { recursive: true });
  const store = path.join(fs.mkdtempSync(path.join(os.tmpdir(), 'vanguard-ui-')), 'settings.json');
  let app = await startApp(store);
  try {
    for (const size of sizes) {
      const context = await browser.newContext({ viewport: { width: size.width, height: size.height } });
      const page = await context.newPage();
      await page.goto(app.origin);
      await expect(page.getByRole('status').first()).toHaveText('Ready');
      await evidence(page, testInfo, `${size.name}-ready`);

      await page.route('**/settings?fail=503', route => route.continue());
      await page.locator('#settings-form').evaluate(form => { form.action = '/settings?fail=503'; });
      await page.getByLabel('Dark').check();
      const before = fs.existsSync(store) ? fs.readFileSync(store, 'utf8') : null;
      await page.getByRole('button', { name: 'Save settings' }).click();
      await expect(page.getByRole('status').first()).toContainText('Error');
      expect(fs.existsSync(store) ? fs.readFileSync(store, 'utf8') : null).toBe(before);
      await evidence(page, testInfo, `${size.name}-error`);

      await page.locator('#settings-form').evaluate(form => { form.action = '/settings'; });
      await page.route('**/settings', async route => { await new Promise(resolve => setTimeout(resolve, 300)); await route.continue(); });
      await page.getByRole('button', { name: 'Save settings' }).click();
      await expect(page.locator('#pending')).toBeVisible();
      await evidence(page, testInfo, `${size.name}-loading`);
      await expect(page.getByRole('status').first()).toHaveText('Settings saved');
      expect(JSON.parse(fs.readFileSync(store, 'utf8')).theme).toBe('dark');
      await page.reload();
      await expect(page.getByLabel('Dark')).toBeChecked();
      await evidence(page, testInfo, `${size.name}-ready-persisted`);

      await page.getByLabel('Light').focus();
      await page.keyboard.press('ArrowDown');
      await page.keyboard.press('Tab');
      await expect(page.getByRole('button', { name: 'Save settings' })).toBeFocused();
      const focusVisible = await page.evaluate(() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2; });
      expect(focusVisible).toBe(true);
      await page.keyboard.press('Enter');
      await expect(page.getByRole('status').first()).toHaveText('Settings saved');
      expect(JSON.parse(fs.readFileSync(store, 'utf8')).theme).toBe('light');
      await context.close();
    }
    await app.stop();
    app = await startApp(store);
    const context = await browser.newContext({ viewport: sizes[0] });
    const page = await context.newPage();
    await page.goto(app.origin);
    await expect(page.getByLabel('Light')).toBeChecked();
    await evidence(page, testInfo, 'restart-persisted');
    await context.close();
  } finally { await app.stop(); }
});

test('controller negative checks detect overflow and missing visible focus', async ({ page }) => {
  const findings = async () => page.evaluate(() => ({
    horizontalOverflow: document.documentElement.scrollWidth > innerWidth,
    missingVisibleFocus: document.activeElement.matches(':focus') && (() => { const s = getComputedStyle(document.activeElement); return s.outlineStyle === 'none' || parseFloat(s.outlineWidth) < 2; })(),
  }));
  await page.setContent('<main style="width:1400px"><button>Save</button></main>');
  expect((await findings()).horizontalOverflow).toBe(true);
  await page.setContent('<button id="target" style="outline:none">Save</button>');
  await page.locator('#target').focus();
  expect((await findings()).missingVisibleFocus).toBe(true);
});
