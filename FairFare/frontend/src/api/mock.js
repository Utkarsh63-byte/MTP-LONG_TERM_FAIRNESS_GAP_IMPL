// The mock backend: an in-browser server with the same REST routes and
// WebSocket messages as the FastAPI app (CONTRACTS 7), driven by MockEngine.
// `createMockBackend()` returns the same interface as createHttpBackend().

import { ApiError, createEmitter, makeApi } from './client';
import { MockEngine } from './mockEngine';
import { ALGORITHMS } from './mockRules';
import { MOCK_CITY_META, ZONE_LIST, geoPayload, cityCenter } from './mockCity';
import { comparePayload, resultsPayload } from './mockData';
import { learnPayload } from './mockLearn';
import { reversePayload, searchPayload } from './mockSearch';
import { CONTROL_ACTIONS } from './contract';

const clone = (x) => (x === undefined ? x : JSON.parse(JSON.stringify(x)));
const fail = (status, detail) => { throw new ApiError(status, detail); };

function cityPayload(nDrivers) {
  return {
    id: MOCK_CITY_META.id, name: MOCK_CITY_META.name, country: MOCK_CITY_META.country,
    kind: MOCK_CITY_META.kind, description: MOCK_CITY_META.description, currency: MOCK_CITY_META.currency,
    center: cityCenter(), zoom: MOCK_CITY_META.zoom, n_nodes: ZONE_LIST.length, n_drivers: nDrivers,
    limitations: [...MOCK_CITY_META.limitations], source: MOCK_CITY_META.source,
    source_url: MOCK_CITY_META.source_url, trained: true,
  };
}

function isLatLon(p) {
  return p && typeof p.lat === 'number' && typeof p.lon === 'number' && Number.isFinite(p.lat) && Number.isFinite(p.lon);
}

export class MockServer {
  constructor({ now = () => Date.now(), autoStart = true, tickHz = 5, loadingMs = 1200, searchOnline = true, ...engineOpts } = {}) {
    this.now = now;
    this.tickHz = tickHz;
    this.loadingMs = loadingMs;
    this.searchOnline = searchOnline; // false: map search answers as if OpenStreetMap were unreachable
    this.engine = new MockEngine({ ...engineOpts, now });
    this.conns = new Set();
    this.loading = false;
    this.lastMetricsAt = -Infinity;
    this.lastPersonaAt = -Infinity;
    this.lastRideRefreshAt = -Infinity;
    this.lastSessionKey = '';
    this.timer = null;
    this.cache = {};
    if (autoStart) this.start();
  }

  // ------------------------------------------------------------ loop
  start() {
    if (this.timer) return;
    this.lastPumpAt = this.now();
    this.timer = setInterval(() => {
      const now = this.now();
      const dt = Math.min(1, Math.max(0, (now - this.lastPumpAt) / 1000));
      this.lastPumpAt = now;
      this.pump(dt);
    }, 1000 / this.tickHz);
  }

  stop() {
    if (this.timer) clearInterval(this.timer);
    this.timer = null;
  }

  session() {
    return { ...this.engine.session(), loading: this.loading };
  }

  _sessionKey(s) {
    return JSON.stringify([s.city, s.algorithm, s.speed, s.running, s.loading, s.traffic, s.surge, s.local_start]);
  }

  _broadcast(type, msg, filter) {
    for (const c of this.conns) if (!filter || filter(c)) c.emitter.emit(type, clone(msg));
  }

  _broadcastSession() {
    const s = this.session();
    this.lastSessionKey = this._sessionKey(s);
    this._broadcast('session', { type: 'session', session: s });
  }

  /** Advance by `realDt` seconds of real time and send what the server would send. */
  pump(realDt) {
    const e = this.engine;
    e.advance(realDt);
    const now = this.now();
    let metrics = null;
    if (now - this.lastMetricsAt >= 1000) {
      this.lastMetricsAt = now;
      metrics = e.metrics();
    }
    const tick = e.tick();
    tick.metrics = metrics;
    tick.events = e.drainEvents();
    this._broadcast('tick', tick);

    const changed = new Map(e.drainRideUpdates().map((r) => [r.id, r]));
    if (now - this.lastRideRefreshAt >= 1000) {
      this.lastRideRefreshAt = now;
      for (const id of e.activeManualRideIds()) if (!changed.has(id)) changed.set(id, e.ride(id));
    }
    for (const ride of changed.values()) this._broadcast('ride', { type: 'ride', ride });

    if (now - this.lastPersonaAt >= 500) {
      this.lastPersonaAt = now;
      for (const c of this.conns) {
        if (c.driverId == null) continue;
        try { c.emitter.emit('persona', clone({ type: 'persona', driver: e.persona(c.driverId) })); } catch { /* unknown driver */ }
      }
    }
    const s = this.session();
    if (this._sessionKey(s) !== this.lastSessionKey) this._broadcastSession();
  }

  // ------------------------------------------------------------ websocket
  connect(role, driverId) {
    const emitter = createEmitter();
    const conn = { role, driverId: role === 'driver' && driverId != null ? Number(driverId) : null, emitter, closed: false };
    this.conns.add(conn);
    if (conn.driverId != null) this.engine.setManual(conn.driverId, true);
    let status = 'connecting';
    setTimeout(() => {
      if (conn.closed) return;
      status = 'open';
      emitter.emit('status', { type: 'status', status: 'open' });
      emitter.emit('session', clone({ type: 'session', session: this.session() }));
      if (conn.driverId != null) {
        try { emitter.emit('persona', clone({ type: 'persona', driver: this.engine.persona(conn.driverId) })); } catch { /* unknown */ }
      }
    }, 0);
    return {
      on: emitter.on,
      get status() { return status; },
      close: () => {
        if (conn.closed) return;
        conn.closed = true;
        this.conns.delete(conn);
        if (conn.driverId != null) this.engine.setManual(conn.driverId, false);
        status = 'closed';
        emitter.emit('status', { type: 'status', status: 'closed' });
      },
    };
  }

  // ------------------------------------------------------------ REST
  handle(method, path, body = {}) {
    try {
      return this._route(method.toUpperCase(), path, body ?? {});
    } catch (err) {
      if (err instanceof ApiError) throw err;
      if (err && err.status) throw new ApiError(err.status, err.message);
      throw new ApiError(500, err?.message || 'The demo server failed.');
    }
  }

  _route(method, path, body) {
    const url = new URL(path, 'http://mock.local');
    const p = url.pathname.replace(/\/+$/, '');
    const q = url.searchParams;
    const e = this.engine;
    const seg = p.split('/').filter(Boolean); // ['api', ...]
    if (seg[0] !== 'api') fail(404, 'Not found.');
    const [, a, b, c] = seg;
    const cityOk = (id) => { if (id !== MOCK_CITY_META.id) fail(404, `There is no city '${id}' in demo mode.`); };

    if (method === 'GET' && a === 'health') return { ok: true, app: 'FairFare' };
    if (method === 'GET' && a === 'cities') return [cityPayload(e.opts.backgroundDrivers)];
    if (method === 'GET' && a === 'city' && c === 'geo') { cityOk(decodeURIComponent(b)); return this._cached('geo', geoPayload); }
    if (method === 'GET' && a === 'algorithms') return ALGORITHMS.map((x) => ({ ...x, trained: true, available: true }));
    if (method === 'GET' && (a === 'search' || a === 'reverse')) {
      if (q.get('city')) cityOk(q.get('city'));
      if (a === 'search') return searchPayload(q.get('q') ?? '', q.get('limit') ?? 8, { online: this.searchOnline });
      const num = (k) => (q.get(k) == null || q.get(k).trim() === '' ? NaN : Number(q.get(k)));
      const lat = num('lat');
      const lon = num('lon');
      if (!Number.isFinite(lat) || !Number.isFinite(lon)) fail(400, 'lat and lon must be numbers.');
      if (Math.abs(lat) > 90 || Math.abs(lon) > 180) fail(400, 'That is not a valid position.');
      return reversePayload(lat, lon);
    }

    if (method === 'GET' && a === 'suggestions') {
      const lat = Number(q.get('lat'));
      const lon = Number(q.get('lon'));
      if (!q.get('lat') || !q.get('lon') || !Number.isFinite(lat) || !Number.isFinite(lon)) fail(400, 'lat and lon must be numbers.');
      const limit = Math.max(1, Math.min(Math.floor(Number(q.get('limit') ?? 4) || 4), 8));
      return e.suggestions(lat, lon, limit);
    }

    if (a === 'session' && !b) {
      if (method === 'GET') return this.session();
      if (method === 'POST') return this._startSession(body);
    }
    if (a === 'session' && b === 'control' && method === 'POST') return this._control(body.action, body.value);

    if (a === 'quote' && method === 'POST') {
      if (!isLatLon(body.pickup) || !isLatLon(body.dropoff)) fail(422, 'Pickup and drop-off need lat and lon.');
      return e.quote(body.pickup, body.dropoff);
    }
    if (a === 'rides') {
      if (!b && method === 'POST') {
        if (!isLatLon(body.pickup) || !isLatLon(body.dropoff)) fail(422, 'Pickup and drop-off need lat and lon.');
        return e.requestRide(body.pickup, body.dropoff, body.rider_name ?? null);
      }
      if (b && !c && method === 'GET') return e.ride(Number(b));
      if (b && c === 'cancel' && method === 'POST') return e.cancelRide(Number(b));
    }
    if (a === 'drivers') {
      if (!b && method === 'GET') return e.driverList();
      if (b === 'personas' && method === 'GET') return e.personas();
      if (b && !c && method === 'GET') return e.persona(Number(b));
      if (b && c === 'online' && method === 'POST') {
        if (typeof body.online !== 'boolean') fail(422, 'Send {"online": true} or {"online": false}.');
        return e.setOnline(Number(b), body.online);
      }
    }
    if (a === 'offers' && b && method === 'POST') {
      if (c === 'accept') return e.acceptOffer(Number(b));
      if (c === 'decline') return e.declineOffer(Number(b));
    }
    if (a === 'decisions' && b && method === 'GET') return e.decision(Number(b));
    if (a === 'repositioning' && method === 'GET') {
      if (!b) return e.repositionView();
      if (b === 'decisions' && c) fail(404, `There is no repositioning decision #${c} (demo mode moves no cars).`);
      if (b === 'results' && c) fail(404, 'No repositioning results in demo mode.');
    }
    if (a === 'compare' && b && method === 'GET') {
      cityOk(decodeURIComponent(b));
      const A = q.get('a') || 'kang';
      const B = q.get('b') || 'ours';
      const ids = new Set(ALGORITHMS.map((x) => x.id));
      if (!ids.has(A) || !ids.has(B)) fail(404, `No offline results for '${ids.has(A) ? B : A}'.`);
      return this._cached(`compare:${A}:${B}`, () => comparePayload(A, B));
    }
    if (a === 'results' && b && method === 'GET') { cityOk(decodeURIComponent(b)); return this._cached('results', resultsPayload); }
    if (a === 'learn' && method === 'GET') return this._cached('learn', learnPayload);
    if (a === 'scenario' && b && method === 'POST') {
      const story = e.story(decodeURIComponent(b));
      this._broadcast('story', { type: 'story', story });
      this.pump(0);
      return story;
    }
    return fail(404, 'Not found.');
  }

  _cached(key, fn) {
    if (!(key in this.cache)) this.cache[key] = fn();
    return this.cache[key];
  }

  _startSession(body) {
    const e = this.engine;
    if (body.city && body.city !== MOCK_CITY_META.id) fail(404, `There is no city '${body.city}' in demo mode.`);
    if (body.algorithm && !ALGORITHMS.some((x) => x.id === body.algorithm)) fail(400, `Unknown algorithm '${body.algorithm}'.`);
    if (body.speed != null && !(typeof body.speed === 'number' && body.speed > 0)) fail(400, 'Speed must be a positive number.');
    const build = () => {
      e.reset({ algorithm: body.algorithm || e.algorithm, speed: body.speed ?? e.speed });
      for (const c of this.conns) if (c.driverId != null) e.setManual(c.driverId, true);
      this.loading = false;
      this._broadcastSession();
    };
    if (this.loadingMs > 0) {
      this.loading = true;
      this._broadcastSession();
      setTimeout(build, this.loadingMs);
      return this.session();
    }
    build();
    return this.session();
  }

  _control(action, value) {
    const e = this.engine;
    if (!CONTROL_ACTIONS.includes(action)) fail(400, `Unknown action '${action}'.`);
    const num = (lo, hi) => {
      if (typeof value !== 'number' || !Number.isFinite(value) || value < lo || value > hi) {
        fail(400, `The ${action} value must be a number from ${lo} to ${hi}.`);
      }
      return value;
    };
    if (action === 'play') e.running = true;
    if (action === 'pause') e.running = false;
    if (action === 'speed') e.speed = num(0.1, 600);
    if (action === 'algorithm') {
      if (!ALGORITHMS.some((x) => x.id === value)) fail(400, `Unknown algorithm '${value}'.`);
      e.setAlgorithm(value);
    }
    if (action === 'traffic') e.traffic = num(0.5, 3);
    if (action === 'surge') e.surge = num(0.25, 4);
    if (action === 'reposition') e.setReposition(value);
    this._broadcastSession();
    return this.session();
  }
}

export function createMockBackend(opts = {}) {
  const server = new MockServer(opts);
  const request = async (method, path, body) => clone(server.handle(method, path, body));
  return {
    kind: 'mock',
    server,
    request,
    ...makeApi(request),
    connect: (role, driverId) => server.connect(role, driverId),
  };
}
