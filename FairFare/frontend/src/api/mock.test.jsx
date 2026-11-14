import { describe, expect, test, beforeEach } from 'vitest';
import { createMockBackend } from './mock';
import { MAX_PICKUP_KM } from './mockEngine';
import { haversineKm, lPath, pathLengthKm } from './geo';
import {
  SHAPES, LATLON_REQUIRED, LATLON_OPTIONAL, RIDE_STATUSES, PERSONA_STATUSES, EVENT_KINDS,
  STORIES, TICK_DRIVER_STATUS, TICK_RIDE_STATUS,
} from './contract';

// ------------------------------------------------------------------ helpers
const sorted = (a) => [...a].sort();
function expectShape(obj, name) {
  expect(obj, `${name} missing`).toBeTruthy();
  expect(sorted(Object.keys(obj)), name).toEqual(sorted(SHAPES[name]));
}
function expectLatLon(p) {
  expect(p).toBeTruthy();
  for (const k of LATLON_REQUIRED) expect(typeof p[k]).toBe('number');
  for (const k of Object.keys(p)) expect([...LATLON_REQUIRED, ...LATLON_OPTIONAL]).toContain(k);
}
const flush = () => new Promise((r) => setTimeout(r, 0));

let clock;
function make(opts = {}) {
  clock = 1_000_000;
  const backend = createMockBackend({
    autoStart: false, now: () => clock, loadingMs: 0, seed: 3, ...opts,
  });
  return { backend, server: backend.server, engine: backend.server.engine };
}
function recorder(conn) {
  const got = { session: [], tick: [], ride: [], persona: [], story: [] };
  for (const k of Object.keys(got)) conn.on(k, (m) => got[k].push(m));
  return got;
}
async function personasOnly() {
  const ctx = make({ backgroundDrivers: 0, backgroundDemand: false });
  const s = await ctx.backend.session();
  const geo = await ctx.backend.cityGeo(s.city);
  return { ...ctx, s, geo, ids: s.persona_ids };
}
function stepUntil(engine, ride, pred, maxSeconds = 4 * 3600, dt = 10) {
  for (let i = 0; i < maxSeconds / dt; i += 1) {
    if (pred(engine.ride(ride))) return engine.ride(ride);
    engine.step(dt);
  }
  return engine.ride(ride);
}

// ------------------------------------------------------------------ shapes
describe('mock backend: REST shapes follow CONTRACTS section 7', () => {
  let ctx;
  beforeEach(() => { ctx = make(); });

  test('health, cities, geo, algorithms', async () => {
    const { backend } = ctx;
    expect(backend.kind).toBe('mock');
    const h = await backend.health();
    expectShape(h, 'Health');
    expect(h.app).toBe('FairFare');

    const cities = await backend.cities();
    expect(cities.length).toBeGreaterThan(0);
    for (const c of cities) expectShape(c, 'City');
    const city = cities[0];
    expect(['real', 'synthetic']).toContain(city.kind);
    expect(city.center).toHaveLength(2);

    const geo = await backend.cityGeo(city.id);
    expectShape(geo, 'Geo');
    expect(geo.zones.type).toBe('FeatureCollection');
    expect(geo.zones.features.length).toBeGreaterThanOrEqual(25);
    for (const f of geo.zones.features) {
      expect(typeof f.properties.node_id).toBe('number');
      expect(typeof f.properties.name).toBe('string');
      expect(['Polygon', 'MultiPolygon']).toContain(f.geometry.type);
    }
    expect(geo.nodes).toHaveLength(geo.zones.features.length);
    for (const n of geo.nodes) expectShape(n, 'GeoNode');
    expect(geo.places.length).toBeGreaterThanOrEqual(15);
    for (const p of geo.places) expectShape(p, 'Place');
    expect(geo.bbox).toHaveLength(4);

    const algos = await backend.algorithms(city.id);
    for (const a of algos) expectShape(a, 'Algorithm');
    const ids = algos.map((a) => a.id);
    for (const id of ['nearest', 'greedy_eff', 'hungarian', 'greedy', 'reassign', 'laf', 'brp',
      'kang', 'ours', 'ours_hungarian', 'nash_hours', 'maxmin_rate']) expect(ids).toContain(id);
    expect(new Set(algos.map((a) => a.family))).toEqual(new Set(['apps', 'paper', 'yours', 'new']));
  });

  test('session, reset and every control action', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    expectShape(s, 'Session');
    expect(s.persona_ids).toHaveLength(3);
    expect(s.loading).toBe(false);
    expect(s.clock).toMatch(/^[A-Z][a-z]{2} \d{2}:\d{2}$/);
    expect(s.offer_timeout_s).toBe(15);
    expect(s.dispatch_interval_s).toBe(30);

    const r = await backend.startSession({ algorithm: 'kang', speed: 5 });
    expectShape(r, 'Session');
    expect(r.algorithm).toBe('kang');
    expect(r.speed).toBe(5);

    expect((await backend.control('pause')).running).toBe(false);
    expect((await backend.control('play')).running).toBe(true);
    expect((await backend.control('speed', 30)).speed).toBe(30);
    const a = await backend.control('algorithm', 'ours');
    expect(a.algorithm).toBe('ours');
    expect(a.algorithm_name).toMatch(/FairFare/);
    expect((await backend.control('traffic', 1.6)).traffic).toBe(1.6);
    expect((await backend.control('surge', 1.5)).surge).toBe(1.5);
    await expect(backend.control('fly')).rejects.toMatchObject({ status: 400 });
    await expect(backend.control('algorithm', 'nope')).rejects.toMatchObject({ status: 400 });
  });

  test('quote and ride', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const [a, b] = [geo.places[0], geo.places[5]];
    const pickup = { lat: a.lat, lon: a.lon, name: a.name };
    const dropoff = { lat: b.lat, lon: b.lon, name: b.name };
    const q = await backend.quote(pickup, dropoff);
    expectShape(q, 'Quote');
    expectLatLon(q.pickup);
    expectLatLon(q.dropoff);
    expect(q.fare).toBeGreaterThanOrEqual(100); // tariff minimum
    expect(q.currency).toBe(s.currency);
    expect(q.distance_km).toBeGreaterThan(0);

    const ride = await backend.requestRide(pickup, dropoff, 'Asha');
    expectShape(ride, 'Ride');
    expect(ride.status).toBe('searching');
    expect(ride.manual).toBe(true);
    expect(ride.rider_name).toBe('Asha');
    expect(ride.driver).toBeNull();
    expect(Array.isArray(ride.route)).toBe(true);
    expectShape(await backend.ride(ride.id), 'Ride');
    await expect(backend.ride(987654)).rejects.toMatchObject({ status: 404 });
  });

  test('the service area: pickups inside, drop-offs up to 30 km outside, priced to the point', async () => {
    const { backend } = ctx;
    const geo = await backend.cityGeo((await backend.session()).city);
    const p = geo.places[0];
    const inside = await backend.quote(p, geo.places[5]);
    expect(inside.dropoff_outside_km).toBe(0);
    expect(inside.driver_share).toBe(0.8);
    expect(inside.driver_pay).toBeCloseTo(0.8 * inside.fare, 2);
    const north = { lat: 13.1, lon: 77.596, name: 'Yelahanka' };
    const q = await backend.quote(p, north);
    expect(q.dropoff_outside_km).toBeGreaterThan(1.5);
    expect(q.distance_km).toBeGreaterThan(q.dropoff_outside_km);
    const ride = await backend.requestRide(p, north);
    expect(ride.dropoff_outside_km).toBeCloseTo(q.dropoff_outside_km, 6);
    await expect(backend.quote(north, p)).rejects.toMatchObject({ status: 400, message: expect.stringMatching(/^Pickups must be inside FairFare's Bengaluru area; this point is \d+ km outside it\.$/) });
    await expect(backend.requestRide(north, p)).rejects.toMatchObject({ status: 400 });
    const mysuru = { lat: 12.3052, lon: 76.6552, name: 'Mysore Palace' };
    await expect(backend.quote(p, mysuru)).rejects.toMatchObject({ status: 400, message: expect.stringMatching(/^That drop-off is \d+ km outside FairFare's Bengaluru area; drop-offs can be at most 30 km outside it\.$/) });
  });

  test('a pickup and a drop-off under 50 m apart are refused (CONTRACTS 6.2 rule 10)', async () => {
    const { backend } = ctx;
    const geo = await backend.cityGeo((await backend.session()).city);
    const p = geo.places[0];
    const near = { lat: p.lat + 0.0002, lon: p.lon, name: 'Next door' }; // about 22 m
    await expect(backend.quote(p, near)).rejects.toMatchObject({ status: 400, message: expect.stringMatching(/same place/) });
    await expect(backend.requestRide(p, near)).rejects.toMatchObject({ status: 400 });
    await expect(backend.quote(p, { lat: p.lat + 0.0006, lon: p.lon })).resolves.toBeTruthy(); // about 66 m
  });

  test('personas and any driver', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const ps = await backend.personas();
    expect(ps.map((p) => p.id)).toEqual(s.persona_ids);
    expect(ps.map((p) => p.name.split(' ')[0])).toEqual(['Ramesh', 'Suresh', 'Mohan']);
    for (const p of ps) {
      expectShape(p, 'Persona');
      expectShape(p.car, 'PersonaCar');
      expectShape(p.week, 'PersonaWeek');
      expectShape(p.today, 'PersonaToday');
      expectShape(p.fleet, 'PersonaFleet');
      for (const r of p.recent) expectShape(r, 'RecentTrip');
      expect(PERSONA_STATUSES).toContain(p.status);
    }
    expect(ps[0].group).toBe(0);
    expect(ps[1].group).toBe(1);
    const any = await backend.driver(3);
    expectShape(any, 'Persona');
    await expect(backend.driver(99999)).rejects.toMatchObject({ status: 404 });
  });

  test('every driver, briefly, for the Driver tab picker (GET /api/drivers)', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const rows = await backend.drivers();
    expect(rows).toHaveLength(s.n_drivers);
    expect(rows.map((r) => r.id)).toEqual([...Array(s.n_drivers).keys()]);
    for (const r of rows) {
      expectShape(r, 'DriverSummary');
      expect(PERSONA_STATUSES).toContain(r.status);
      expect(r.online).toBe(r.status !== 'offline');
      expect(['full-time', 'part-time', 'in-between']).toContain(r.group_name);
      expect(r.pay_week).toBeGreaterThan(0);
      expect(Math.abs(r.pay_rate / (r.pay_week / r.hours_week) - 1)).toBeLessThan(0.005); // hours are rounded
      expect(typeof r.zone).toBe('string');
    }
    expect(rows.filter((r) => r.persona).map((r) => r.id)).toEqual(s.persona_ids);
    expect(rows.every((r) => !r.manual)).toBe(true);
    const conn = backend.connect('driver', 5); // a Driver tab opened for driver 5
    await flush();
    expect((await backend.drivers())[5].manual).toBe(true);
    conn.close();
    expect((await backend.drivers())[5].manual).toBe(false);
  });

  test('popular destinations from a point at this hour (GET /api/suggestions)', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const at = s.suggested_pickup;
    const rows = await backend.suggestions(at.lat, at.lon, 3);
    expect(rows.length).toBeGreaterThan(0);
    expect(rows.length).toBeLessThanOrEqual(3);
    for (const r of rows) {
      expectShape(r, 'Suggestion');
      expect(r.rides_per_hour).toBeGreaterThan(0);
      expect(haversineKm(r, at)).toBeGreaterThan(0.3); // not where the rider already is
    }
    for (let i = 1; i < rows.length; i += 1) expect(rows[i].rides_per_hour).toBeLessThanOrEqual(rows[i - 1].rides_per_hour);
    expect(new Set(rows.map((r) => r.name)).size).toBe(rows.length);
    expect(await backend.suggestions(at.lat, at.lon, 8)).toHaveLength(8);
    await expect(backend.suggestions('x', at.lon)).rejects.toMatchObject({ status: 400 });
    // no background demand, no trip data: nothing is popular
    const quiet = make({ backgroundDrivers: 0, backgroundDemand: false }).backend;
    expect(await quiet.suggestions(at.lat, at.lon, 3)).toEqual([]);
  });

  test('compare: 168 hours of frames and a scatter every 6 h', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const c = await backend.compare(s.city, 'kang', 'ours');
    expectShape(c, 'Compare');
    expect(c.hours).toBe(168);
    // like the server: one frame at the end of every hour, h = 1..168
    expect(c.frames).toHaveLength(168);
    expect(c.frames[0].h).toBe(1);
    expect(c.frames[167].h).toBe(168);
    expect(Number.isInteger(c.summary.a.idle)).toBe(true); // drivers who got no trip all week
    for (const f of [c.frames[0], c.frames[100]]) {
      expectShape(f, 'CompareFrame');
      expectShape(f.a, 'CompareFramePart');
      expectShape(f.b, 'CompareFramePart');
    }
    expect(c.scatter.a).toHaveLength(28);
    expect(c.scatter.b).toHaveLength(28);
    expect(c.scatter.a[0][0]).toHaveLength(3);
    expectShape(c.summary.a, 'ResultRow');
    expectShape(c.summary.b, 'ResultRow');
    expect(c.summary.a.rate_ratio).toBeGreaterThan(c.summary.b.rate_ratio);
    // take-home pay per hour, PT / FT, next to the value ratio
    expect(c.summary.a.pay_ratio).toBeGreaterThan(c.summary.b.pay_ratio);
    expect(c.summary.b.pay_ratio).toBeCloseTo(c.summary.b.pay_pt / c.summary.b.pay_ft, 3);
    expect(c.summary.a.pay_total).toBeGreaterThan(0);
    expect(c.frames[167].b.pay_ratio).toBeCloseTo(c.summary.b.pay_ratio, 3);
    expect(c.frames[0].a.pay_ratio).toBeNull();
    await expect(backend.compare(s.city, 'kang', 'zzz')).rejects.toMatchObject({ status: 404 });
  });

  test('results and learn', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    const res = await backend.results(s.city);
    expectShape(res, 'Results');
    expect(res.rows.length).toBe(12);
    for (const r of res.rows) {
      expectShape(r, 'ResultRow');
      expect(Number.isInteger(r.idle)).toBe(true);
    }
    if (res.research_reference) {
      expectShape(res.research_reference, 'ResearchReference');
      for (const r of res.research_reference.rows) expectShape(r, 'ResearchRow');
    }
    await expect(backend.results('atlantis')).rejects.toMatchObject({ status: 404 });

    const learn = await backend.learn();
    expectShape(learn, 'Learn');
    expect(learn.concepts.length).toBeGreaterThanOrEqual(6);
    for (const c of learn.concepts) expectShape(c, 'Concept');
    expect(learn.algorithms).toHaveLength(12);
    for (const a of learn.algorithms) {
      expectShape(a, 'LearnAlgorithm');
      for (const st of a.steps) expectShape(st, 'LearnStep');
    }
    const kang = learn.algorithms.find((a) => a.id === 'kang');
    const ours = learn.algorithms.find((a) => a.id === 'ours');
    expect(kang.choice).not.toBe(ours.choice);
    expect(learn.td_demo).toBeTruthy();
  });

  test('stories return two decisions and create a ride', async () => {
    const { backend } = ctx;
    for (const name of STORIES) {
      const st = await backend.scenario(name);
      expectShape(st, 'Story');
      expect(st.name).toBe(name);
      expect(st.center).toHaveLength(2);
      for (const d of st.drivers) expectShape(d, 'StoryDriver');
      expectLatLon(st.rider.pickup);
      expectLatLon(st.rider.dropoff);
      expectShape(st.decisions.kang, 'Decision');
      expectShape(st.decisions.ours, 'Decision');
      expect(typeof st.ride_id === 'number' || st.ride_id === null).toBe(true);
    }
    await expect(backend.scenario('moon-landing')).rejects.toMatchObject({ status: 404 });
  });

  test('returned objects are copies', async () => {
    const { backend } = ctx;
    const s = await backend.session();
    s.city = 'changed';
    expect((await backend.session()).city).not.toBe('changed');
  });
});

// ------------------------------------------------------------------ search
describe('mock backend: place search and reverse geocoding (CONTRACTS 7 Search)', () => {
  test('city places and zones first, then OpenStreetMap-like hits', async () => {
    const { backend } = make();
    const s = await backend.session();
    const res = await backend.search('forum', s.city, 8);
    expectShape(res, 'Search');
    expect(res.query).toBe('forum');
    expect(res.city).toBe(s.city);
    expect(res.online).toBe(true);
    for (const r of res.results) {
      expectShape(r, 'SearchResult');
      expect(['place', 'zone', 'osm']).toContain(r.source);
      expect(typeof r.label).toBe('string');
    }
    expect(res.results[0]).toMatchObject({ name: 'Forum Mall', source: 'place', in_area: true });
    expect(res.results[0].zone).toBe('Koramangala');
    expect(res.results[0].node_id).toEqual(expect.any(Number));
    const osm = res.results.filter((r) => r.source === 'osm');
    expect(osm.length).toBeGreaterThan(0);
    expect(osm[0].label).toMatch(/Bengaluru/);
    // local results never repeat as OSM hits
    expect(new Set(res.results.map((r) => r.name.toLowerCase())).size).toBe(res.results.length);
  });

  test('zones are searchable and a short query stays local', async () => {
    const { backend } = make();
    const zone = await backend.search('indira');
    expect(zone.results[0]).toMatchObject({ name: 'Indiranagar', source: 'zone', kind: 'area', in_area: true });
    const short = await backend.search('k');
    expect(short.results.every((r) => r.source !== 'osm')).toBe(true);
    const empty = await backend.search('', undefined, 4);
    expect(empty.results).toHaveLength(4);
    expect(empty.results.every((r) => r.source === 'place')).toBe(true);
  });

  test('a place outside the service area comes back with in_area false', async () => {
    const { backend } = make();
    const res = await backend.search('airport');
    const out = res.results.filter((r) => !r.in_area);
    expect(out.length).toBeGreaterThan(0);
    expect(out[0]).toMatchObject({ source: 'osm', zone: null, node_id: null });
  });

  test('where a result can be used: pickups inside, drop-offs up to 30 km outside (CONTRACTS 6.2 rule 14)', async () => {
    const { backend } = make();
    const forum = (await backend.search('forum')).results.find((r) => r.name === 'Forum Mall');
    expect(forum).toMatchObject({ in_area: true, outside_km: 0, can_pickup: true, can_dropoff: true });
    const airport = (await backend.search('kempegowda')).results.find((r) => /Kempegowda/.test(r.name));
    expect(airport).toMatchObject({ in_area: false, can_pickup: false, can_dropoff: true });
    expect(airport.outside_km).toBeGreaterThan(1.5);
    expect(airport.outside_km).toBeLessThanOrEqual(30);
    const mysore = (await backend.search('mysore')).results.find((r) => r.name === 'Mysore Palace');
    expect(mysore).toMatchObject({ in_area: false, can_pickup: false, can_dropoff: false });
    expect(mysore.outside_km).toBeGreaterThan(30);
    // the server ranks: exact names first, then inside the area, then drop-offs, then too far
    const ranked = (await backend.search('palace')).results;
    const rank = (r) => (r.in_area ? 0 : r.can_dropoff ? 1 : 2);
    for (let i = 1; i < ranked.length; i += 1) expect(rank(ranked[i])).toBeGreaterThanOrEqual(rank(ranked[i - 1]));
  });

  test('offline map search answers with city places only', async () => {
    const { backend, server } = make();
    server.searchOnline = false;
    const res = await backend.search('forum');
    expect(res.online).toBe(false);
    expect(res.results.map((r) => r.source)).toEqual(['place']);
  });

  test('reverse names a tapped point, inside or outside the area', async () => {
    const { backend } = make();
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const p = geo.places[0];
    const at = await backend.reverse(p.lat + 0.0004, p.lon, s.city);
    expectShape(at, 'SearchResult');
    expect(at).toMatchObject({ name: p.name, in_area: true });
    expect(at.lat).toBeCloseTo(p.lat + 0.0004, 5);

    const z = geo.nodes.find((n) => n.name === 'Jayanagar');
    const near = await backend.reverse(z.lat + 0.003, z.lon - 0.002);
    expect(near.in_area).toBe(true);
    expect(near.zone).toBe('Jayanagar');
    expect(near.name).toMatch(/Jayanagar/);

    const far = await backend.reverse(12.3, 76.65);
    expectShape(far, 'SearchResult');
    expect(far).toMatchObject({ in_area: false, zone: null, node_id: null });

    await expect(backend.reverse('x', 'y')).rejects.toMatchObject({ status: 400 });
    await expect(backend.search('forum', 'atlantis')).rejects.toMatchObject({ status: 404 });
  });
});

// ------------------------------------------------------------------ flows
describe('mock backend: ride status flow', () => {
  test('searching -> arriving -> on_trip -> completed with consistent times', async () => {
    const { backend, engine, geo } = await personasOnly();
    const p = geo.places[0];
    const d = geo.places[geo.places.length - 1];
    const ride = await backend.requestRide({ lat: p.lat, lon: p.lon, name: p.name }, { lat: d.lat, lon: d.lon, name: d.name });
    const seen = [ride.status];
    let r = ride;
    for (let i = 0; i < 2000 && r.status !== 'completed'; i += 1) {
      engine.step(5);
      r = engine.ride(ride.id);
      if (seen[seen.length - 1] !== r.status) seen.push(r.status);
    }
    expect(seen).toEqual(['searching', 'arriving', 'on_trip', 'completed']);
    expect(r.requested_at).toBeLessThanOrEqual(r.assigned_at);
    expect(r.assigned_at).toBeLessThanOrEqual(r.picked_at);
    expect(r.picked_at).toBeLessThan(r.dropped_at);
    // dispatch happens on 30 s boundaries
    expect(r.assigned_at % 30).toBe(0);
    expectShape(r.driver, 'DriverCard');
    const dec = await backend.decision(r.decision_id);
    expectShape(dec, 'Decision');
    expect(dec.ride_id).toBe(ride.id);
    expect(dec.chosen_driver_id).toBe(r.driver.id);
    for (const c of dec.candidates) {
      expectShape(c, 'Candidate');
      expect(c.score).toBeCloseTo(c.value - c.pay_penalty - c.access_penalty + c.future, 9);
      // rate = value per hour (what the rule balances), pay_rate = take-home pay per hour
      expect(c.pay_rate).toBeGreaterThan(0);
      expect(c.pay_rate).not.toBeCloseTo(c.rate, 0);
    }
    expect(dec.candidates.filter((c) => c.chosen)).toHaveLength(1);
    expectShape(dec.counterfactual, 'Counterfactual');
  });

  test('a ride with no driver expires after 900 s', async () => {
    const { backend, engine, geo, ids } = await personasOnly();
    for (const id of ids) await backend.setOnline(id, false);
    const p = geo.places[0];
    const ride = await backend.requestRide(p, geo.places[1]);
    engine.step(890);
    expect(engine.ride(ride.id).status).toBe('searching');
    engine.step(20);
    expect(engine.ride(ride.id).status).toBe('expired');
  });

  test('cancel works', async () => {
    const { backend, geo } = await personasOnly();
    const ride = await backend.requestRide(geo.places[0], geo.places[1]);
    const c = await backend.cancelRide(ride.id);
    expect(c.status).toBe('cancelled');
    const events = backend.server.engine.drainEvents();
    expect(events.map((e) => e.kind)).toContain('cancelled');
    for (const e of events) {
      expectShape(e, 'Event');
      expect(EVENT_KINDS).toContain(e.kind);
    }
  });

  test('a driver is never on two trips at once (full city, one hour)', () => {
    const { engine } = make();
    for (let i = 0; i < 120; i += 1) {
      engine.step(30);
      const tick = engine.tick();
      const active = tick.rides.filter((r) => r[6] !== -1).map((r) => r[6]);
      expect(new Set(active).size).toBe(active.length);
    }
  });
});

describe('mock backend: manual drivers and offers', () => {
  async function offerFor(ctx) {
    const { backend, engine, geo, ids } = ctx;
    const [ramesh, suresh, mohan] = ids;
    const conn = backend.connect('driver', ramesh);
    await flush();
    await backend.setOnline(suresh, false);
    await backend.setOnline(mohan, false);
    expect((await backend.driver(ramesh)).manual).toBe(true);
    const ride = await backend.requestRide(geo.places[0], geo.places[4]);
    engine.step(31);
    return { conn, ramesh, ride };
  }

  test('an offer waits for Accept, then the trip starts', async () => {
    const ctx = await personasOnly();
    const { conn, ramesh, ride } = await offerFor(ctx);
    const { backend } = ctx;
    let me = await backend.driver(ramesh);
    expect(me.status).toBe('offered');
    expectShape(me.offer, 'Offer');
    expectLatLon(me.offer.pickup);
    expect(me.offer.ride_id).toBe(ride.id);
    expect(me.offer.expires_in_s).toBeGreaterThan(14);
    expect(me.offer.expires_in_s).toBeLessThanOrEqual(15);
    // CONTRACTS 6.2 rule 11: earn is the pay (driver share x fare), dispatch_value the rule's score
    expect(me.offer.driver_share).toBe(0.8);
    expect(me.offer.earn).toBeCloseTo(me.offer.driver_share * me.offer.fare, 2);
    expect(me.offer.dispatch_value).toBeCloseTo(me.offer.trip_value - me.offer.deadhead_cost, 1);
    expect((await backend.ride(ride.id)).status).toBe('offered');
    // still waiting after more simulated time (offers use real seconds)
    ctx.engine.step(120);
    expect((await backend.ride(ride.id)).status).toBe('offered');
    me = await backend.acceptOffer(me.offer.id);
    expectShape(me, 'Persona');
    expect(me.status).toBe('to_pickup');
    expectShape(me.ride, 'Ride');
    const r = await backend.ride(ride.id);
    expect(r.status).toBe('arriving');
    expect(r.driver.id).toBe(ramesh);
    conn.close();
    expect((await backend.driver(ramesh)).manual).toBe(false);
  });

  test('decline puts the ride back and that driver is not offered it again', async () => {
    const ctx = await personasOnly();
    const { ramesh, ride } = await offerFor(ctx);
    const { backend, engine } = ctx;
    const me = await backend.driver(ramesh);
    const after = await backend.declineOffer(me.offer.id);
    expect(after.offer).toBeNull();
    expect(after.status).toBe('idle');
    expect((await backend.ride(ride.id)).status).toBe('searching');
    engine.step(120);
    expect((await backend.driver(ramesh)).offer).toBeNull();
    expect(engine.drainEvents().map((e) => e.kind)).toContain('declined');
  });

  test('pay is credited at drop-off: the driver share of the fare, whatever the dispatch value', async () => {
    const ctx = await personasOnly();
    const { conn, ramesh, ride } = await offerFor(ctx);
    const { backend, engine } = ctx;
    const before = await backend.driver(ramesh);
    const { offer } = before;
    await backend.acceptOffer(offer.id);
    const done = stepUntil(engine, ride.id, (r) => r.status === 'completed');
    expect(done.status).toBe('completed');
    const after = await backend.driver(ramesh);
    expect(after.recent[0]).toMatchObject({ ride_id: ride.id, earn: offer.earn });
    expect(after.recent[0].earn).toBeCloseTo(0.8 * done.fare, 2);
    expect(after.week.earnings).toBeCloseTo(before.week.earnings + offer.earn, 1);
    expect(after.today.earnings).toBeCloseTo(before.today.earnings + offer.earn, 1);
    const completed = engine.drainEvents().find((e) => e.kind === 'completed' && e.ride_id === ride.id);
    expect(completed.text).toContain(`earned ₹${Math.round(offer.earn)}`);
    conn.close();
  });

  test('every driver starts the demo with a positive pay this week', async () => {
    const { backend } = make();
    const s = await backend.session();
    for (const id of [0, 7, 31, ...s.persona_ids]) {
      const p = await backend.driver(id);
      expect(p.week.earnings).toBeGreaterThan(0);
      expect(p.week.rate).toBeGreaterThan(0);
      expect(p.today.earnings).toBeGreaterThanOrEqual(0);
    }
  });

  test('an offer times out after 15 real seconds', async () => {
    const ctx = await personasOnly();
    const { ramesh, ride } = await offerFor(ctx);
    const { backend, server } = ctx;
    clock += 14_000;
    server.pump(0.2);
    expect((await backend.driver(ramesh)).offer).not.toBeNull();
    clock += 2_000;
    server.pump(0.2);
    expect((await backend.driver(ramesh)).offer).toBeNull();
    expect((await backend.ride(ride.id)).status).toBe('searching');
  });
});

// ------------------------------------------------------------------ spotlight
describe('mock backend: spotlight (CONTRACTS 6.2 rule 9)', () => {
  const placeNamed = (geo, name) => {
    const p = geo.places.find((x) => x.name === name);
    return { lat: p.lat, lon: p.lon, name: p.name };
  };

  test('on by default; the suggested pickup is a place every demo driver can reach', async () => {
    const { backend, s, geo } = await personasOnly();
    expect(s.spotlight).toBe(true);
    expectLatLon(s.suggested_pickup);
    expect(geo.places.map((p) => p.name)).toContain(s.suggested_pickup.name);
    for (const id of s.persona_ids) {
      const p = await backend.driver(id);
      expect(pathLengthKm(lPath(p, s.suggested_pickup))).toBeLessThanOrEqual(MAX_PICKUP_KM);
    }
  });

  test('a rider-tab ride is matched only among the demo drivers', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const ride = await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Forum Mall'));
    engine.step(31);
    const r = engine.ride(ride.id);
    expect(r.status).toBe('arriving');
    expect(s.persona_ids).toContain(r.driver.id);
    const dec = await backend.decision(r.decision_id);
    expectShape(dec, 'Decision');
    expect(dec.spotlight).toBe(true);
    expect(dec.candidates.length).toBeGreaterThan(1);
    expect(dec.candidates.every((c) => s.persona_ids.includes(c.driver_id))).toBe(true);
    expect(s.persona_ids).toContain(dec.counterfactual.chosen_driver_id);
  });

  test('background rides never use the spotlight', async () => {
    const { backend, engine } = make();
    for (let i = 0; i < 20; i += 1) engine.step(30);
    const assigned = engine.drainEvents().filter((e) => e.kind === 'assigned' && !e.manual);
    expect(assigned.length).toBeGreaterThan(0);
    for (const e of assigned.slice(0, 5)) expect((await backend.decision(e.decision_id)).spotlight).toBe(false);
  });

  test('with the spotlight off a rider-tab ride competes with the whole fleet', async () => {
    const { backend, engine } = make();
    const off = await backend.control('spotlight', false);
    expect(off.spotlight).toBe(false);
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const ride = await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Forum Mall'));
    engine.step(31);
    const dec = await backend.decision(engine.ride(ride.id).decision_id);
    expect(dec.spotlight).toBe(false);
    expect(dec.candidates.some((c) => !s.persona_ids.includes(c.driver_id))).toBe(true);
    await expect(backend.control('spotlight', 'yes')).rejects.toMatchObject({ status: 400 });
  });

  test('a ride is held for busy demo drivers, then opens to the fleet after 60 s', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    const near = placeNamed(geo, 'Cubbon Park');
    const first = [];
    for (let k = 0; k < 3; k += 1) first.push(await backend.requestRide(s.suggested_pickup, near));
    const fourth = await backend.requestRide(s.suggested_pickup, near);
    engine.step(31);
    expect(first.map((r) => engine.ride(r.id).driver?.id).sort()).toEqual([...s.persona_ids].sort());
    expect(engine.ride(fourth.id).status).toBe('searching'); // held for the demo drivers
    engine.step(60);
    const r4 = engine.ride(fourth.id);
    expect(r4.status).toBe('arriving');
    expect(s.persona_ids).not.toContain(r4.driver.id);
    expect((await backend.decision(r4.decision_id)).spotlight).toBe(false);
  });

  test('turning the spotlight off is broadcast as a session message', async () => {
    const { backend } = make();
    const conn = backend.connect('control');
    const got = recorder(conn);
    await flush();
    expect(got.session.at(-1).session.spotlight).toBe(true);
    await backend.control('spotlight', false);
    expect(got.session.at(-1).session.spotlight).toBe(false);
    conn.close();
  });

  test('a Driver tab on a demo driver gets the spotlight ride as an offer', async () => {
    const { backend, engine, s, geo, ids } = await personasOnly();
    const conn = backend.connect('driver', ids[1]);
    await flush();
    await backend.setOnline(ids[0], false);
    await backend.setOnline(ids[2], false);
    const ride = await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Forum Mall'));
    engine.step(31);
    const me = await backend.driver(ids[1]);
    expect(me.offer?.ride_id).toBe(ride.id);
    expect((await backend.decision(me.offer.decision_id)).spotlight).toBe(true);
    conn.close();
  });

  test('when the rule would let the ride wait, the best-ranked demo driver still gets it', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    // far from every demo driver and a short trip: no demo driver would earn from it
    const ride = await backend.requestRide(placeNamed(geo, 'Vidhana Soudha'), placeNamed(geo, 'Cubbon Park'));
    engine.step(31);
    const r = engine.ride(ride.id);
    expect(s.persona_ids).toContain(r.driver.id);
    const dec = await backend.decision(r.decision_id);
    expect(dec.spotlight).toBe(true);
    expect(dec.explanation).toMatch(/^Every score was at or below zero, so FairFare would normally let the ride wait; it goes to the best-ranked of the drivers you are watching \(demo focus\)\. /);
  });
});

describe('mock backend: demo focus (CONTRACTS 6.2 rule 13)', () => {
  const placeNamed = (geo, name) => {
    const p = geo.places.find((x) => x.name === name);
    return { lat: p.lat, lon: p.lon, name: p.name };
  };

  test('the focus drivers are the demo drivers plus any driver open in a Driver tab', async () => {
    const { backend } = make();
    const s = await backend.session();
    expect(s.focus_ids).toEqual(s.persona_ids);
    const tab = backend.connect('driver', 7);
    await flush();
    expect((await backend.session()).focus_ids).toEqual([7, ...s.persona_ids].sort((a, b) => a - b));
    tab.close();
    expect((await backend.session()).focus_ids).toEqual(s.persona_ids);
  });

  test('a searching rider-tab ride names the focus drivers who can reach it, for the first minute', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    const geo = await backend.cityGeo(s.city);
    // every demo driver busy: the ride is held for them, and the server says who they are
    for (let k = 0; k < 3; k += 1) await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Cubbon Park'));
    engine.step(31);
    const ride = await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Forum Mall'));
    const names = (await backend.personas()).map((p) => p.name);
    expect(ride.searching_among).toEqual(names);
    engine.step(30);
    expect(engine.ride(ride.id).searching_among).toEqual(names);
    engine.step(31);
    expect(engine.ride(ride.id).searching_among).toBeNull(); // after a minute every driver competes
    await backend.control('spotlight', false);
    const other = await backend.requestRide(s.suggested_pickup, placeNamed(geo, 'Forum Mall'));
    expect(other.searching_among).toBeNull();
  });

  test('a fleet driver open in a Driver tab gets a rider-tab ride first', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    for (const id of s.persona_ids) await backend.setOnline(id, false); // the demo drivers cannot take it
    const v = (await backend.drivers()).find((d) => !d.persona && d.status === 'idle');
    const me = await backend.driver(v.id);
    const tab = backend.connect('driver', v.id);
    await flush();
    const geo = await backend.cityGeo(s.city);
    const ride = await backend.requestRide({ lat: me.lat, lon: me.lon, name: v.zone }, placeNamed(geo, 'Lalbagh'));
    expect(ride.searching_among).toEqual([v.name]);
    engine.step(31);
    const p = await backend.driver(v.id);
    expect(p.offer?.ride_id).toBe(ride.id);
    expect((await backend.decision(p.offer.decision_id)).spotlight).toBe(true);
    tab.close();
  });
});

describe('mock backend: the service guarantee (CONTRACTS 6.2 rule 12)', () => {
  const placeNamed = (geo, name) => {
    const p = geo.places.find((x) => x.name === name);
    return { lat: p.lat, lon: p.lon, name: p.name };
  };

  test('on by default; a rider-tab ride no trip pays for still goes to the best-ranked driver at once', async () => {
    const { backend, engine } = make();
    const s = await backend.session();
    expect(s.guarantee).toBe(true);
    await backend.control('spotlight', false);
    const geo = await backend.cityGeo(s.city);
    const ride = await backend.requestRide(placeNamed(geo, 'Vidhana Soudha'), placeNamed(geo, 'Cubbon Park'));
    engine.step(31);
    const r = engine.ride(ride.id);
    expect(r.status).toBe('arriving');
    const dec = await backend.decision(r.decision_id);
    if (/^Every score/.test(dec.explanation)) {
      expect(dec.explanation).toMatch(/a rider is never left waiting while a driver is free within reach, so it goes to the best-ranked one\. /);
    }
  });

  test('nobody in reach: the pickup radius grows 50% a minute, up to twice the usual', async () => {
    const { backend, engine, geo } = await personasOnly();
    // Jayanagar is beyond the usual pickup reach of all three demo drivers
    const z = geo.nodes.find((n) => n.name === 'Jayanagar');
    const ride = await backend.requestRide({ lat: z.lat, lon: z.lon, name: 'Jayanagar' }, placeNamed(geo, 'Lalbagh'));
    engine.step(31);
    expect(engine.ride(ride.id).status).toBe('searching');
    const r = stepUntil(engine, ride.id, (x) => x.status !== 'searching', 240, 10);
    expect(r.status).toBe('arriving');
    expect(r.assigned_at - r.requested_at).toBeGreaterThanOrEqual(60);
    const dec = await backend.decision(r.decision_id);
    expect(dec.candidates.find((c) => c.chosen).pickup_km).toBeGreaterThan(MAX_PICKUP_KM);
  });

  test('switched off, a ride no trip pays for may wait', async () => {
    const { backend } = make();
    const off = await backend.control('guarantee', false);
    expect(off.guarantee).toBe(false);
    await expect(backend.control('guarantee', 'sometimes')).rejects.toMatchObject({ status: 400 });
  });
});

// ------------------------------------------------------------------ live messages
describe('mock backend: WebSocket-like messages', () => {
  test('hello gives a session, pumping gives ticks with contract rows', async () => {
    const { backend, server } = make();
    const conn = backend.connect('control');
    const got = recorder(conn);
    await flush();
    expect(got.session).toHaveLength(1);
    expectShape(got.session[0], 'WsSession');
    expectShape(got.session[0].session, 'Session');

    for (let i = 0; i < 5; i += 1) { clock += 200; server.pump(0.2); }
    expect(got.tick.length).toBe(5);
    for (const t of got.tick) {
      expectShape(t, 'WsTick');
      for (const d of t.drivers) {
        expect(d).toHaveLength(7);
        expect(Object.keys(TICK_DRIVER_STATUS).map(Number)).toContain(d[3]);
      }
      for (const r of t.rides) {
        expect(r).toHaveLength(7);
        expect(Object.keys(TICK_RIDE_STATUS).map(Number)).toContain(r[1]);
      }
      for (const e of t.events) expectShape(e, 'Event');
    }
    // metrics at most once per (real) second
    const withMetrics = got.tick.filter((t) => t.metrics);
    expect(withMetrics.length).toBe(1);
    const m = withMetrics[0].metrics;
    expectShape(m, 'Metrics');
    // take-home pay per hour by group (rate_* = value per hour, what the rules balance)
    expect(m.pay_ft).toBeGreaterThan(0);
    expect(m.pay_pt).toBeGreaterThan(0);
    expect(m.pay_ratio).toBeCloseTo(m.pay_pt / m.pay_ft, 2);
    expect(m.pay_ratio).not.toBeCloseTo(m.rate_ratio, 2);
    expect(m.scatter[0]).toHaveLength(4);
    expect(m.history[0]).toHaveLength(4);
    expect(m.online).toBeGreaterThan(0);
    conn.close();
  });

  test('driver tabs get persona messages about twice a second, riders get ride messages', async () => {
    const { backend, server, geo, ids } = await personasOnly();
    const driverConn = backend.connect('driver', ids[0]);
    const riderConn = backend.connect('rider');
    const dGot = recorder(driverConn);
    const rGot = recorder(riderConn);
    await flush();
    await backend.control('play');
    const ride = await backend.requestRide(geo.places[0], geo.places[2]);
    for (let i = 0; i < 10; i += 1) { clock += 200; server.pump(0.2); }
    expect(dGot.persona.length).toBeGreaterThanOrEqual(4);
    expect(dGot.persona.length).toBeLessThanOrEqual(6);
    expectShape(dGot.persona[0], 'WsPersona');
    expect(dGot.persona[0].driver.id).toBe(ids[0]);
    expect(rGot.ride.length).toBeGreaterThan(0);
    expectShape(rGot.ride[0], 'WsRide');
    expect(rGot.ride.some((m) => m.ride.id === ride.id)).toBe(true);
    expect(RIDE_STATUSES).toContain(rGot.ride[0].ride.status);
  });

  test('a story is broadcast to every tab', async () => {
    const { backend } = make();
    const conn = backend.connect('control');
    const got = recorder(conn);
    await flush();
    await backend.scenario('rush-hour');
    expect(got.story).toHaveLength(1);
    expectShape(got.story[0], 'WsStory');
    expect((await backend.session()).traffic).toBeCloseTo(1.6, 6);
  });

  test('metrics drift as the city runs', () => {
    const { engine } = make();
    const m0 = engine.metrics();
    for (let i = 0; i < 60; i += 1) engine.step(30);
    const m1 = engine.metrics();
    expect(m1.served).toBeGreaterThan(m0.served);
    expect(m1.history.length).toBeGreaterThanOrEqual(m0.history.length + 3);
    expect(m1.total_value).toBeGreaterThan(m0.total_value);
    expect(m1.rate_ratio).not.toBe(m0.rate_ratio);
  });
});
