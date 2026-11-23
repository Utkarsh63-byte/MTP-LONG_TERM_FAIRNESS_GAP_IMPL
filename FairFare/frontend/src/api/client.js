// REST helpers for every endpoint in CONTRACTS 7 and a WebSocket client with
// auto-reconnect. `makeApi(request)` is shared by the real HTTP backend and
// the in-browser mock, so both have exactly the same interface.

export class ApiError extends Error {
  constructor(status, detail) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

const enc = encodeURIComponent;

/** "?a=1&b=x" from the params that have a value (`keep` names params sent even when empty). */
function qs(params, keep = []) {
  const parts = Object.entries(params)
    .filter(([k, v]) => keep.includes(k) || (v != null && v !== ''))
    .map(([k, v]) => `${k}=${enc(v ?? '')}`);
  return parts.length ? `?${parts.join('&')}` : '';
}

export function makeApi(request) {
  return {
    health: () => request('GET', '/api/health'),
    cities: () => request('GET', '/api/cities'),
    cityGeo: (id) => request('GET', `/api/city/${enc(id)}/geo`),
    algorithms: (city) => request('GET', city ? `/api/algorithms?city=${enc(city)}` : '/api/algorithms'),
    session: () => request('GET', '/api/session'),
    startSession: (body = {}) => request('POST', '/api/session', body),
    control: (action, value) => request('POST', '/api/session/control', value === undefined ? { action } : { action, value }),
    quote: (pickup, dropoff) => request('POST', '/api/quote', { pickup, dropoff }),
    requestRide: (pickup, dropoff, riderName) => request('POST', '/api/rides',
      riderName ? { pickup, dropoff, rider_name: riderName } : { pickup, dropoff }),
    ride: (id) => request('GET', `/api/rides/${enc(id)}`),
    cancelRide: (id) => request('POST', `/api/rides/${enc(id)}/cancel`),
    personas: () => request('GET', '/api/drivers/personas'),
    drivers: () => request('GET', '/api/drivers'), // every driver, briefly (the Driver tab's picker)
    // the busiest destinations from a point's zone at this weekday and hour (trip data)
    suggestions: (lat, lon, limit) => request('GET', `/api/suggestions${qs({ lat, lon, limit })}`),
    driver: (id) => request('GET', `/api/drivers/${enc(id)}`),
    setOnline: (id, online) => request('POST', `/api/drivers/${enc(id)}/online`, { online: Boolean(online) }),
    acceptOffer: (id) => request('POST', `/api/offers/${enc(id)}/accept`),
    declineOffer: (id) => request('POST', `/api/offers/${enc(id)}/decline`),
    decision: (id) => request('GET', `/api/decisions/${enc(id)}`),
    // the repositioning layer: live view, one decision, the offline comparison
    repositioning: (limit) => request('GET', `/api/repositioning${qs({ limit })}`),
    repositionDecision: (id) => request('GET', `/api/repositioning/decisions/${enc(id)}`),
    repositionResults: (city) => request('GET', `/api/repositioning/results/${enc(city)}`),
    compare: (city, a, b) => request('GET', `/api/compare/${enc(city)}?a=${enc(a)}&b=${enc(b)}`),
    results: (city) => request('GET', `/api/results/${enc(city)}`),
    learn: () => request('GET', '/api/learn'),
    scenario: (name) => request('POST', `/api/scenario/${enc(name)}`),
    // place search: city places and zones first, then OpenStreetMap (city defaults to the session's)
    search: (q, city, limit) => request('GET', `/api/search${qs({ q, city, limit }, ['q'])}`),
    reverse: (lat, lon, city) => request('GET', `/api/reverse${qs({ lat, lon, city })}`),
  };
}

function detailOf(data, status) {
  const d = data && data.detail;
  if (typeof d === 'string' && d) return d;
  if (Array.isArray(d) && d[0] && typeof d[0].msg === 'string') return `The server could not read this request: ${d[0].msg}.`;
  if (status === 503) return 'The server is not ready yet.';
  if (status === 404) return 'Not found.';
  return `The request failed (${status}).`;
}

export function createHttpBackend({ base = '', fetchImpl, WebSocketImpl, wsUrl } = {}) {
  const doFetch = fetchImpl || ((...a) => globalThis.fetch(...a));
  async function request(method, path, body) {
    const init = { method, headers: { Accept: 'application/json' } };
    if (body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(body);
    }
    let res;
    try {
      res = await doFetch(base + path, init);
    } catch {
      throw new ApiError(0, 'Cannot reach the FairFare server.');
    }
    const text = await res.text();
    let data = null;
    if (text) {
      try { data = JSON.parse(text); } catch { data = null; }
    }
    if (!res.ok) throw new ApiError(res.status, detailOf(data, res.status));
    return data;
  }
  return {
    kind: 'http',
    request,
    ...makeApi(request),
    connect: (role, driverId) => connectWs({ role, driverId, url: wsUrl || defaultWsUrl(), WebSocketImpl }),
  };
}

export function defaultWsUrl() {
  const loc = globalThis.location;
  if (!loc) return 'ws://localhost:8000/ws';
  return `${loc.protocol === 'https:' ? 'wss:' : 'ws:'}//${loc.host}/ws`;
}

export function createEmitter() {
  const handlers = {};
  return {
    on(type, fn) {
      (handlers[type] ||= new Set()).add(fn);
      return () => handlers[type].delete(fn);
    },
    emit(type, msg) {
      for (const fn of [...(handlers[type] || [])]) {
        try { fn(msg); } catch (e) { console.error(e); } // one bad listener must not stop the rest
      }
    },
  };
}

export const RECONNECT_MS = [500, 1000, 2000, 4000, 5000];

/**
 * A WebSocket that says hello on every (re)connect and re-emits server
 * messages by `type` (session, tick, ride, persona, story) plus `status`.
 */
export function connectWs({ role, driverId, url, WebSocketImpl, setTimer = setTimeout, clearTimer = clearTimeout, backoff = RECONNECT_MS }) {
  const WS = WebSocketImpl || globalThis.WebSocket;
  const em = createEmitter();
  let ws = null;
  let closed = false;
  let attempt = 0;
  let timer = null;
  let status = 'connecting';
  const setStatus = (s) => {
    if (status === s) return;
    status = s;
    em.emit('status', { type: 'status', status: s });
  };

  function schedule() {
    if (closed) return;
    const delay = backoff[Math.min(attempt, backoff.length - 1)];
    attempt += 1;
    timer = setTimer(open, delay);
  }

  function open() {
    timer = null;
    if (closed) return;
    setStatus('connecting');
    let sock;
    try {
      sock = new WS(url);
    } catch {
      schedule();
      return;
    }
    ws = sock;
    sock.onopen = () => {
      attempt = 0;
      const hello = { type: 'hello', role };
      if (role === 'driver' && driverId != null) hello.driver_id = Number(driverId);
      sock.send(JSON.stringify(hello));
      setStatus('open');
    };
    sock.onmessage = (ev) => {
      let msg;
      try { msg = JSON.parse(ev.data); } catch { return; }
      if (msg && typeof msg.type === 'string') em.emit(msg.type, msg);
    };
    sock.onerror = () => {};
    sock.onclose = () => {
      if (ws === sock) ws = null;
      if (closed) return;
      setStatus('closed');
      schedule();
    };
  }

  open();
  return {
    on: em.on,
    get status() { return status; },
    close() {
      closed = true;
      if (timer) clearTimer(timer);
      timer = null;
      if (ws) {
        const s = ws;
        ws = null;
        try { s.close(); } catch { /* already closed */ }
      }
      setStatus('closed');
    },
  };
}

function withTimeout(promise, ms) {
  return new Promise((resolve, reject) => {
    const t = setTimeout(() => reject(new Error('timeout')), ms);
    promise.then((v) => { clearTimeout(t); resolve(v); }, (e) => { clearTimeout(t); reject(e); });
  });
}

/**
 * Live server when `/api/health` answers, else the in-browser mock (also
 * when the URL has `?mock=1`). The mock module is loaded only when needed.
 */
export async function chooseBackend({ search = globalThis.location?.search ?? '', fetchImpl, timeoutMs = 2500, loadMock } = {}) {
  const load = loadMock || (async () => (await import('./mock')).createMockBackend());
  const params = new URLSearchParams(search);
  if (params.get('mock') === '1') return { backend: await load(), mode: 'mock', reason: 'requested' };
  const http = createHttpBackend({ fetchImpl });
  try {
    const h = await withTimeout(http.health(), timeoutMs);
    if (h && h.ok) return { backend: http, mode: 'live', reason: null };
  } catch {
    /* fall through to the mock */
  }
  return { backend: await load(), mode: 'mock', reason: 'unreachable' };
}
