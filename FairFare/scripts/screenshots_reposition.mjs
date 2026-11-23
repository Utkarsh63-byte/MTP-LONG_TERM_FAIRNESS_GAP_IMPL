// Screenshots of live repositioning against a running FairFare server.
//
// Turns on a repositioning mode (default rl), runs the clock fast until cars are
// moving, then captures the Control room (map, panel), one repositioning decision
// and the Driver tab of a moving driver. Headless Chrome with SwiftShader (maps need WebGL).
//
//   node scripts/screenshots_reposition.mjs http://127.0.0.1:8765 docs/screenshots rl
import { spawn } from 'node:child_process';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const BASE = process.argv[2] || 'http://127.0.0.1:8000';
const OUT = process.argv[3] || 'docs/screenshots';
const MODE = process.argv[4] || 'rl';
const CHROME = '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';
const PORT = 9400 + Math.floor(Math.random() * 400);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

mkdirSync(OUT, { recursive: true });
const profile = mkdtempSync(join(tmpdir(), 'fairfare-chrome-'));
const chrome = spawn(CHROME, ['--headless=new', `--remote-debugging-port=${PORT}`,
  '--use-angle=swiftshader', '--enable-unsafe-swiftshader', '--hide-scrollbars',
  '--no-first-run', `--user-data-dir=${profile}`, 'about:blank'], { stdio: 'ignore' });

async function waitForChrome() {
  for (let i = 0; i < 80; i += 1) {
    try { await (await fetch(`http://127.0.0.1:${PORT}/json/version`)).json(); return; } catch { await sleep(250); }
  }
  throw new Error('Chrome did not start');
}

async function tab(path, { width = 1440, height = 900, mobile = false } = {}) {
  const info = await (await fetch(`http://127.0.0.1:${PORT}/json/new?about:blank`, { method: 'PUT' })).json();
  const ws = new WebSocket(info.webSocketDebuggerUrl);
  await new Promise((r, j) => { ws.onopen = r; ws.onerror = j; });
  let id = 0;
  const pending = new Map();
  const errors = [];
  ws.onmessage = (m) => {
    const msg = JSON.parse(m.data);
    if (msg.id && pending.has(msg.id)) { pending.get(msg.id)(msg); pending.delete(msg.id); }
    if (msg.method === 'Runtime.exceptionThrown') errors.push(msg.params.exceptionDetails.text);
  };
  const send = (method, params = {}) => new Promise((r) => { id += 1; pending.set(id, r); ws.send(JSON.stringify({ id, method, params })); });
  await send('Runtime.enable');
  await send('Page.enable');
  await send('Emulation.setDeviceMetricsOverride', { width, height, deviceScaleFactor: mobile ? 2 : 1, mobile });
  await send('Page.navigate', { url: BASE + path });
  return {
    errors,
    async shot(name) {
      await send('Page.bringToFront');
      await sleep(1500);
      const r = await send('Page.captureScreenshot', { format: 'png' });
      writeFileSync(join(OUT, `${name}.png`), Buffer.from(r.result.data, 'base64'));
      console.log(`wrote ${name}.png${errors.length ? `  (page errors: ${errors.join(' | ')})` : ''}`);
    },
    async eval(expr) {
      const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
      return r.result?.result?.value;
    },
  };
}

const api = async (method, path, body) => (await fetch(BASE + path, {
  method, headers: { 'Content-Type': 'application/json' }, body: body && JSON.stringify(body),
})).json();

try {
  await waitForChrome();
  let s = await api('GET', '/api/session');
  for (let i = 0; i < 90 && s.loading; i += 1) { await sleep(1000); s = await api('GET', '/api/session'); }
  await api('POST', '/api/session/control', { action: 'reposition', value: MODE });
  await api('POST', '/api/session/control', { action: 'speed', value: 30 });
  await api('POST', '/api/session/control', { action: 'play' });
  console.log(`session: ${s.city_name} ${s.clock}, repositioning ${MODE}`);
  const control = await tab('/control');
  let moving = [];
  for (let i = 0; i < 240 && moving.length < 2; i += 1) {
    await sleep(1000);
    moving = (await api('GET', '/api/drivers')).filter((d) => d.status === 'repositioning');
  }
  console.log(`${moving.length} drivers repositioning`);
  await api('POST', '/api/session/control', { action: 'speed', value: 5 });
  const driver = moving.length ? await tab(`/driver?id=${moving[0].id}`, { width: 390, height: 844, mobile: true }) : null;
  await sleep(6000);
  await control.shot('11_control_repositioning');
  if (driver) await driver.shot('12_driver_repositioning');
  const clicked = await control.eval(`(() => {
    const panel = document.querySelector('[data-testid="reposition-panel"]');
    panel?.scrollIntoView({ block: 'center' });
    const b = panel && [...panel.querySelectorAll('button')].find((x) => x.textContent.trim() === 'why');
    if (b) { b.click(); return true; } return false; })()`);
  if (clicked) {
    await sleep(2500);
    await control.shot('13_reposition_decision');
  }
  await api('POST', '/api/session/control', { action: 'speed', value: 10 });
  process.exitCode = 0;
} catch (e) {
  console.error(e);
  process.exitCode = 1;
} finally {
  chrome.kill();
  await sleep(300);
  rmSync(profile, { recursive: true, force: true });
}
