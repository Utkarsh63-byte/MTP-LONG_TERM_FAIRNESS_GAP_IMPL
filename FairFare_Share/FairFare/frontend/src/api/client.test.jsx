import { afterEach, describe, expect, test, vi } from 'vitest';
import { ApiError, chooseBackend, connectWs, createHttpBackend } from './client';

function fakeFetch(respond) {
  const calls = [];
  const fn = vi.fn(async (url, init) => {
    calls.push({ url, method: init.method, headers: init.headers, body: init.body ? JSON.parse(init.body) : undefined });
    const r = respond(url, init);
    return { ok: r.status < 400, status: r.status, text: async () => (r.body === undefined ? '' : JSON.stringify(r.body)) };
  });
  return { fn, calls };
}

describe('REST helpers', () => {
  test('every endpoint builds the right method, URL and body', async () => {
    const f = fakeFetch(() => ({ status: 200, body: { ok: true } }));
    const api = createHttpBackend({ fetchImpl: f.fn });
    const p = { lat: 40.75, lon: -73.98, name: 'Times Square' };
    const d = { lat: 40.71, lon: -74.01 };
    await api.health();
    await api.cities();
    await api.cityGeo('nyc');
    await api.algorithms('nyc');
    await api.algorithms();
    await api.session();
    await api.startSession({ city: 'nyc', algorithm: 'ours', speed: 10 });
    await api.control('pause');
    await api.control('speed', 30);
    await api.control('algorithm', 'kang');
    await api.quote(p, d);
    await api.requestRide(p, d, 'Asha');
    await api.requestRide(p, d);
    await api.ride(12);
    await api.cancelRide(12);
    await api.personas();
    await api.driver(201);
    await api.setOnline(201, true);
    await api.acceptOffer(7);
    await api.declineOffer(7);
    await api.decision(99);
    await api.compare('nyc', 'kang', 'ours');
    await api.results('nyc');
    await api.learn();
    await api.scenario('ramesh-or-suresh');
    expect(f.calls.map((c) => [c.method, c.url, c.body])).toEqual([
      ['GET', '/api/health', undefined],
      ['GET', '/api/cities', undefined],
      ['GET', '/api/city/nyc/geo', undefined],
      ['GET', '/api/algorithms?city=nyc', undefined],
      ['GET', '/api/algorithms', undefined],
      ['GET', '/api/session', undefined],
      ['POST', '/api/session', { city: 'nyc', algorithm: 'ours', speed: 10 }],
      ['POST', '/api/session/control', { action: 'pause' }],
      ['POST', '/api/session/control', { action: 'speed', value: 30 }],
      ['POST', '/api/session/control', { action: 'algorithm', value: 'kang' }],
      ['POST', '/api/quote', { pickup: p, dropoff: d }],
      ['POST', '/api/rides', { pickup: p, dropoff: d, rider_name: 'Asha' }],
      ['POST', '/api/rides', { pickup: p, dropoff: d }],
      ['GET', '/api/rides/12', undefined],
      ['POST', '/api/rides/12/cancel', undefined],
      ['GET', '/api/drivers/personas', undefined],
      ['GET', '/api/drivers/201', undefined],
      ['POST', '/api/drivers/201/online', { online: true }],
      ['POST', '/api/offers/7/accept', undefined],
      ['POST', '/api/offers/7/decline', undefined],
      ['GET', '/api/decisions/99', undefined],
      ['GET', '/api/compare/nyc?a=kang&b=ours', undefined],
      ['GET', '/api/results/nyc', undefined],
      ['GET', '/api/learn', undefined],
      ['POST', '/api/scenario/ramesh-or-suresh', undefined],
    ]);
    const post = f.calls.find((c) => c.url === '/api/quote');
    expect(post.headers['Content-Type']).toBe('application/json');
    expect(f.calls[0].headers['Content-Type']).toBeUndefined();
  });

  test('place search and reverse geocoding build query strings', async () => {
    const f = fakeFetch(() => ({ status: 200, body: { results: [] } }));
    const api = createHttpBackend({ fetchImpl: f.fn });
    await api.search('forum', 'nyc', 8);
    await api.search('Times Sq & 7th');
    await api.search('');
    await api.reverse(40.758, -73.9855, 'nyc');
    await api.reverse(12.97, 77.6);
    expect(f.calls.map((c) => [c.method, c.url, c.body])).toEqual([
      ['GET', '/api/search?q=forum&city=nyc&limit=8', undefined],
      ['GET', '/api/search?q=Times%20Sq%20%26%207th', undefined],
      ['GET', '/api/search?q=', undefined],
      ['GET', '/api/reverse?lat=40.758&lon=-73.9855&city=nyc', undefined],
      ['GET', '/api/reverse?lat=12.97&lon=77.6', undefined],
    ]);
  });

  test('a base URL is prefixed and ids are escaped', async () => {
    const f = fakeFetch(() => ({ status: 200, body: {} }));
    const api = createHttpBackend({ base: 'http://localhost:8000', fetchImpl: f.fn });
    await api.cityGeo('new york');
    expect(f.calls[0].url).toBe('http://localhost:8000/api/city/new%20york/geo');
  });

  test('4xx answers reject with ApiError and the plain detail', async () => {
    const f = fakeFetch(() => ({ status: 404, body: { detail: 'There is no ride 12.' } }));
    const api = createHttpBackend({ fetchImpl: f.fn });
    const err = await api.ride(12).catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(404);
    expect(err.message).toBe('There is no ride 12.');
  });

  test('validation errors and empty bodies still give a sentence', async () => {
    const f422 = fakeFetch(() => ({ status: 422, body: { detail: [{ msg: 'field required' }] } }));
    const e1 = await createHttpBackend({ fetchImpl: f422.fn }).quote({}, {}).catch((e) => e);
    expect(e1.message).toMatch(/field required/);
    const f503 = fakeFetch(() => ({ status: 503, body: undefined }));
    const e2 = await createHttpBackend({ fetchImpl: f503.fn }).session().catch((e) => e);
    expect(e2.status).toBe(503);
    expect(e2.message).toMatch(/not ready/);
  });

  test('a network failure is an ApiError with status 0', async () => {
    const api = createHttpBackend({ fetchImpl: async () => { throw new TypeError('Failed to fetch'); } });
    const err = await api.health().catch((e) => e);
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(0);
  });
});

class FakeWS {
  static all = [];
  constructor(url) { this.url = url; this.sent = []; FakeWS.all.push(this); }
  send(s) { this.sent.push(JSON.parse(s)); }
  close() { this.closed = true; this.onclose?.(); }
  open() { this.onopen?.(); }
  message(obj) { this.onmessage?.({ data: typeof obj === 'string' ? obj : JSON.stringify(obj) }); }
  drop() { this.onclose?.(); }
}

describe('WebSocket client', () => {
  afterEach(() => { FakeWS.all = []; vi.useRealTimers(); });

  test('a driver tab says hello with its driver id and gets messages by type', () => {
    const conn = connectWs({ role: 'driver', driverId: 201, url: 'ws://x/ws', WebSocketImpl: FakeWS });
    const ws = FakeWS.all[0];
    expect(ws.url).toBe('ws://x/ws');
    const got = [];
    conn.on('tick', (m) => got.push(m.type));
    conn.on('persona', (m) => got.push(m.driver.id));
    const statuses = [];
    conn.on('status', (s) => statuses.push(s.status));
    ws.open();
    expect(ws.sent).toEqual([{ type: 'hello', role: 'driver', driver_id: 201 }]);
    ws.message({ type: 'tick', t: 1 });
    ws.message({ type: 'persona', driver: { id: 201 } });
    ws.message('not json');
    expect(got).toEqual(['tick', 201]);
    expect(statuses).toEqual(['open']);
    expect(conn.status).toBe('open');
  });

  test('control and rider tabs send no driver id', () => {
    connectWs({ role: 'control', url: 'ws://x/ws', WebSocketImpl: FakeWS });
    FakeWS.all[0].open();
    expect(FakeWS.all[0].sent[0]).toEqual({ type: 'hello', role: 'control' });
  });

  test('reconnects with backoff and says hello again', () => {
    vi.useFakeTimers();
    const conn = connectWs({ role: 'rider', url: 'ws://x/ws', WebSocketImpl: FakeWS, backoff: [500, 1000] });
    FakeWS.all[0].open();
    FakeWS.all[0].drop();
    expect(conn.status).toBe('closed');
    vi.advanceTimersByTime(499);
    expect(FakeWS.all).toHaveLength(1);
    vi.advanceTimersByTime(1);
    expect(FakeWS.all).toHaveLength(2);
    FakeWS.all[1].drop(); // fails before opening: next wait is longer
    vi.advanceTimersByTime(999);
    expect(FakeWS.all).toHaveLength(2);
    vi.advanceTimersByTime(1);
    expect(FakeWS.all).toHaveLength(3);
    FakeWS.all[2].open();
    expect(FakeWS.all[2].sent[0]).toEqual({ type: 'hello', role: 'rider' });
    expect(conn.status).toBe('open');
  });

  test('close stops reconnecting', () => {
    vi.useFakeTimers();
    const conn = connectWs({ role: 'rider', url: 'ws://x/ws', WebSocketImpl: FakeWS });
    FakeWS.all[0].open();
    conn.close();
    vi.advanceTimersByTime(10_000);
    expect(FakeWS.all).toHaveLength(1);
    expect(FakeWS.all[0].closed).toBe(true);
    expect(conn.status).toBe('closed');
  });
});

describe('chooseBackend', () => {
  const loadMock = async () => ({ kind: 'mock' });

  test('?mock=1 uses the mock without asking the server', async () => {
    const fetchImpl = vi.fn();
    const r = await chooseBackend({ search: '?mock=1', fetchImpl, loadMock });
    expect(r.mode).toBe('mock');
    expect(r.reason).toBe('requested');
    expect(fetchImpl).not.toHaveBeenCalled();
  });

  test('a healthy server is used live', async () => {
    const f = fakeFetch(() => ({ status: 200, body: { ok: true, app: 'FairFare' } }));
    const r = await chooseBackend({ search: '', fetchImpl: f.fn, loadMock });
    expect(r.mode).toBe('live');
    expect(r.backend.kind).toBe('http');
    expect(f.calls[0].url).toBe('/api/health');
  });

  test('no server means demo mode', async () => {
    const r = await chooseBackend({ search: '', fetchImpl: async () => { throw new TypeError('down'); }, loadMock });
    expect(r.mode).toBe('mock');
    expect(r.reason).toBe('unreachable');
    const r2 = await chooseBackend({ search: '', fetchImpl: fakeFetch(() => ({ status: 500, body: {} })).fn, loadMock });
    expect(r2.mode).toBe('mock');
  });
});
