// Visual check of every screen against a running FairFare server, in real time.
//
// Maps need WebGL, so headless Chrome runs with SwiftShader. Phones are captured
// with mobile emulation (390 x 844). The script also books Rider-tab rides at the
// suggested pickup while three Driver tabs are open. Every ride competes with the
// whole fleet, so it books again (up to six times) until one reaches a Driver tab
// and shows the incoming offer card; a ride that went elsewhere shows the toast.
//
//   node scripts/screenshots.mjs http://127.0.0.1:8765 docs/screenshots
import { spawn } from 'node:child_process';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';

const BASE = process.argv[2] || 'http://127.0.0.1:8000';
const OUT = process.argv[3] || 'docs/screenshots';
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
      // a background tab is not repainted: bring it to the front and let it paint first
      await send('Page.bringToFront');
      await sleep(1500);
      const r = await send('Page.captureScreenshot', { format: 'png' });
      writeFileSync(join(OUT, `${name}.png`), Buffer.from(r.result.data, 'base64'));
      console.log(`wrote ${name}.png${errors.length ? `  (page errors: ${errors.join(' | ')})` : ''}`);
    },
    async text(expr) {
      const r = await send('Runtime.evaluate', { expression: expr, returnByValue: true });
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
  for (let i = 0; i < 60 && s.loading; i += 1) { await sleep(1000); s = await api('GET', '/api/session'); }
  console.log(`session: ${s.city_name} ${s.clock}, ${s.algorithm_name}, speed ${s.speed}`);

  const home = await tab('/');
  const control = await tab('/control');
  const rider = await tab('/rider', { width: 390, height: 844, mobile: true });
  const drivers = [];
  for (const pid of s.persona_ids) drivers.push(await tab(`/driver?id=${pid}`, { width: 390, height: 844, mobile: true }));
  await sleep(9000);
  await home.shot('01_home');
  await home.text("document.querySelector('[aria-label=\"Dispatch rule\"]').closest('section').scrollIntoView({ block: 'start' })");
  await sleep(800);
  await home.shot('01b_home_rules');
  await rider.shot('02_rider_home');
  await drivers[0].shot('03_driver_idle');
  await control.shot('04_control');

  const geo = await api('GET', `/api/city/${s.city}/geo`);
  let offered = -1;
  for (let attempt = 0; attempt < 6 && offered < 0; attempt += 1) {
    s = await api('GET', '/api/session');
    const pickup = s.suggested_pickup;
    const drops = geo.places.filter((p) => p.name !== pickup.name && ['shopping', 'landmark', 'station'].includes(p.kind));
    const drop = drops[attempt % drops.length];
    const ride = await api('POST', '/api/rides', { pickup, dropoff: { lat: drop.lat, lon: drop.lon, name: drop.name }, rider_name: 'Asha' });
    console.log(`booked ride #${ride.id}: ${pickup.name} -> ${drop.name}`);
    for (let i = 0; i < 20 && offered < 0; i += 1) {
      await sleep(500);
      for (const [k, pid] of s.persona_ids.entries()) {
        const p = await api('GET', `/api/drivers/${pid}`);
        if (p.offer && p.offer.ride_id === ride.id) offered = k;
      }
      const r = await api('GET', `/api/rides/${ride.id}`);
      if (offered < 0 && r.status !== 'searching') {
        console.log(`ride #${ride.id} went to ${r.driver?.name ?? 'another driver'}`);
        await sleep(1500);
        break;
      }
    }
  }
  await sleep(1200);
  if (offered >= 0) {
    console.log(`offer is on driver tab ${s.persona_ids[offered]}`);
    await drivers[offered].shot('05_driver_offer');
    const other = drivers.find((_, k) => k !== offered);
    await other.shot('06_driver_went_elsewhere');
  } else {
    console.log('no offer reached a Driver tab in six rides');
  }
  await rider.shot('07_rider_searching');

  for (const [name, path] of [['08_compare', '/compare'], ['09_learn', '/learn'], ['10_results', '/results']]) {
    const t = await tab(path);
    await sleep(5000);
    await t.shot(name);
  }
} finally {
  chrome.kill('SIGTERM');
  await sleep(500);
  rmSync(profile, { recursive: true, force: true });
}
