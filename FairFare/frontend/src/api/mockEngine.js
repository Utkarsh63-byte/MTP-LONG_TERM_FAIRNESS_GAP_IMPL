// In-browser stand-in for the live engine (CONTRACTS 6.2). Like the real one, a
// session starts at the city's local time: the same weekday and time of day in a
// 7-day window of data that holds 5 to 6 days of history (adapter.live_window).
// Simulated time `t` is seconds since that window's first 00:00. It follows the
// same rules in a simpler form: requests wait up to 2 min, dispatch every 30 s,
// manual drivers get offers that wait 15 real seconds, cars drive L-shaped paths.

import { mulberry32, hashString } from './random';
import { haversineKm, lPath, pathLengthKm, pointAlong, round5, toLonLat } from './geo';
import {
  MAX_DROPOFF_OUT_KM, MOCK_CITY_META, ZONE_LIST, PLACE_LIST, zoneOf, randomPointInZone, serviceArea, ZONE_BY_NAME,
} from './mockCity';
import { ALGO_BY_ID, PROFILE, scoreCandidates, explainChoice, noRefusal, ruleKind, ruleLabel } from './mockRules';
import { REPOSITION_MODES, REPOSITION_MODE_NAMES } from './contract';
import { fmtHours, fmtKm, fmtMoney, fmtRate, firstName } from '../lib/format';

export const DAY = 86400;
const DAY_MS = DAY * 1000;
const DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'];
const DAYS_FULL = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
export const TIMEZONE = 'Asia/Kolkata';
const TZ_OFFSET_MIN = 330; // India: UTC+5:30, no daylight saving
const TZ_SUFFIX = '+05:30';
const DATA_WEEKS = ['2024-02-19', '2024-02-26', '2024-03-04']; // training week, then test week (the server's Bengaluru)
const WINDOW_DAYS = 7;
const HISTORY_DAYS = 5;
export const DISPATCH_S = 30;
export const PATIENCE_S = 120; // a rider gets a driver within 2 minutes or the ride expires
export const OFFER_TIMEOUT_S = 15;
export const MAX_PICKUP_KM = 4.5;
const SUBSTEP_S = 5;
const HISTORY_EVERY_S = 600;
const MAX_HISTORY = 1000;
const MAX_DECISIONS = 500;
const FPK = 30; // ₹ per km in the money utility
const MOCK_TRIP_VALUE = FPK * 4; // FairFare + riders' U: a typical trip's value (4 km) in the mock city
const BASE_RATE_FT = 85; // ₹ of value per hour, full-time drivers in the warm start
const BASE_PAY_FT = 150; // ₹ of take-home pay per hour, full-time drivers in the warm start
const CUR = MOCK_CITY_META.currency;
export const DRIVER_SHARE = MOCK_CITY_META.tariff.driver_share; // pay = share x fare (CONTRACTS 6.2 rule 11)

// km/h by hour of day, requests per minute (for 60 drivers) by hour of day
const SPEED_KMH = [30, 32, 32, 32, 30, 26, 22, 17, 15, 15, 17, 19, 20, 20, 20, 19, 17, 14, 13, 13, 15, 19, 23, 27];
const DEMAND = [0.35, 0.25, 0.15, 0.1, 0.1, 0.15, 0.35, 0.6, 0.85, 0.8, 0.65, 0.6, 0.65, 0.65, 0.6, 0.65, 0.75, 0.95, 1, 1, 0.95, 0.85, 0.75, 0.55];
const PEAK_REQ_PER_MIN = 1.7;

const FIRST = ['Manjunath', 'Venkatesh', 'Prakash', 'Ravi', 'Shivakumar', 'Nagaraj', 'Basavaraj', 'Lokesh',
  'Imran', 'Syed', 'Joseph', 'Arun', 'Kiran', 'Mahesh', 'Naveen', 'Raghu', 'Santosh', 'Srinivas', 'Umesh',
  'Vijay', 'Anand', 'Chandra', 'Darshan', 'Girish', 'Harish', 'Jagadish', 'Karthik', 'Lingaraju', 'Madhu',
  'Nandish', 'Pradeep', 'Rajesh', 'Sandeep', 'Sunil', 'Thimmaiah', 'Yogesh', 'Abdul', 'Farooq', 'Raju',
  'Shankar', 'Siddappa', 'Somashekar', 'Puneeth', 'Deepak', 'Gopal', 'Hanumantha', 'Krishna', 'Manoj', 'Nitin', 'Rakesh'];
const INITIALS = 'ABCDEGHJKLMNOPRSTVWY';
const CARS = [['Maruti Suzuki Dzire', 26], ['Toyota Etios', 14], ['Hyundai Aura', 10], ['Honda Amaze', 9],
  ['Maruti Suzuki Ertiga', 10], ['Tata Tigor EV', 9], ['Toyota Innova Crysta', 6], ['Hyundai Xcent', 8],
  ['Maruti Suzuki WagonR', 5], ['Kia Carens', 3]];
const COLOURS = ['White', 'White', 'Silver', 'White', 'Grey', 'Blue'];
const GROUP_NAMES = ['full-time', 'part-time', 'in-between']; // as the server writes group_name

// rate = value per hour so far (what the rules balance), pay = take-home pay per hour so far.
// Shifts are hours relative to the session start (0 = now), as the server's people.PERSONAS:
// all three start a fresh shift now, and their past shifts are the days before it.
// Homes within 0.8 x MAX_PICKUP_KM of each other (as the server picks them), so all three can compete.
const PERSONAS = [
  { name: 'Ramesh Kumar', group: 0, home: 'MG Road', shifts: [[-106, -96], [-82, -72], [-58, -48], [-34, -24], [0, 8]],
    rate: 78, pay: 132, busy: 0.64, text: (h) => `Full-time. Drives about ${h} hours a week to support his family.` },
  { name: 'Suresh Gowda', group: 1, home: 'Ulsoor', shifts: [[-99, -96], [-51, -48], [-27, -24], [0, 5]],
    rate: 142, pay: 176, busy: 0.58, text: (h) => `Part-time. Drives a few hours on some days, after his day job; about ${h} hours a week.` },
  { name: 'Mohan Rao', group: 1, home: 'Frazer Town', shifts: [[-76, -72], [-8, -2], [0, 6]],
    rate: 52, pay: 96, busy: 0.22, text: (h) => `Part-time, about ${h} hours a week. Often online for hours in a quiet area, waiting for a ride.` },
];

const DRIVER_CODE = { idle: 1, to_pickup: 2, on_trip: 3, offered: 4 };
const RIDE_CODE = { searching: 0, offered: 1, arriving: 2, on_trip: 3 };
const ACTIVE = new Set(['searching', 'offered', 'arriving', 'on_trip']);

const pad = (n) => String(n).padStart(2, '0');
/** "Fri 18:04" for `t` seconds into a window whose first day is weekday `day0` (0 = Monday). */
export function clockOf(t, day0 = 0) {
  const d = Math.floor(t / DAY);
  const s = t - d * DAY;
  return `${DAYS[(((d + day0) % 7) + 7) % 7]} ${pad(Math.floor(s / 3600))}:${pad(Math.floor((s % 3600) / 60))}`;
}
const ymd = (ms) => new Date(ms).toISOString().slice(0, 10);
const mondayIndex = (ms) => (new Date(ms).getUTCDay() + 6) % 7; // 0 = Monday

/**
 * The window a session started at wall clock `wallMs` replays (adapter.live_window): among the
 * data days with the city's local weekday that leave 5 days before them and 2 after, the latest;
 * the window runs 7 days from 00:00 five days earlier, and the clock starts at the local time.
 */
export function liveWindow(wallMs) {
  const local = new Date(wallMs + TZ_OFFSET_MIN * 60000); // the city's wall clock, read with getUTC*
  const weekday = mondayIndex(local.getTime());
  const d0 = Date.parse(`${DATA_WEEKS[0]}T00:00:00Z`);
  const span = Math.round((Date.parse(`${DATA_WEEKS[2]}T00:00:00Z`) - d0) / DAY_MS);
  let day = HISTORY_DAYS;
  for (let k = HISTORY_DAYS; k <= span - (WINDOW_DAYS - HISTORY_DAYS); k += 1) {
    if (mondayIndex(d0 + k * DAY_MS) === weekday) day = k;
  }
  const startMs = d0 + (day - HISTORY_DAYS) * DAY_MS;
  const tod = local.getUTCHours() * 3600 + local.getUTCMinutes() * 60 + local.getUTCSeconds();
  return {
    startMs, start: ymd(startMs), end: ymd(startMs + WINDOW_DAYS * DAY_MS), day0: mondayIndex(startMs),
    startT: HISTORY_DAYS * DAY + tod, local: `${local.toISOString().slice(0, 19)}${TZ_SUFFIX}`, timezone: TIMEZONE,
  };
}
const hourOf = (t) => Math.floor((t % DAY) / 3600);
const round = (x, d = 2) => Math.round(x * 10 ** d) / 10 ** d;
const mean = (a) => (a.length ? a.reduce((s, x) => s + x, 0) / a.length : 0);
const fmt = { rate: (x) => fmtRate(x, CUR), hours: (x) => fmtHours(x) };
const shortName = (name) => {
  const p = name.split(' ');
  return p.length > 1 && !p[1].endsWith('.') ? `${p[0]} ${p[1][0]}.` : name;
};
const latlon = (p) => (p.name ? { lat: round5(p.lat), lon: round5(p.lon), name: p.name } : { lat: round5(p.lat), lon: round5(p.lon) });

function gini(xs) {
  const a = xs.filter((x) => Number.isFinite(x)).map((x) => Math.max(0, x)).sort((p, q) => p - q);
  const n = a.length;
  const s = a.reduce((p, q) => p + q, 0);
  if (!n || s <= 0) return 0;
  let cum = 0;
  for (let i = 0; i < n; i += 1) cum += (i + 1) * a[i];
  return (2 * cum) / (n * s) - (n + 1) / n;
}

export class MockEngine {
  constructor(opts = {}) {
    // the server's default rule (api/app.py DEFAULT_RULES): FairFare + riders
    this.opts = { seed: 7, algorithm: 'ours_riders', speed: 10, backgroundDrivers: 60, backgroundDemand: true, ...opts };
    this.now = opts.now ?? (() => Date.now()); // real time, for offer time-outs
    this.wallClock = opts.wallClock ?? (() => Date.now()); // the wall clock a session starts from
    this.reset({ algorithm: this.opts.algorithm, speed: this.opts.speed });
  }

  // ------------------------------------------------------------ setup
  reset({ algorithm = this.algorithm ?? 'ours_riders', speed = this.speed ?? 10 } = {}) {
    this.rng = mulberry32(this.opts.seed);
    this.window = liveWindow(this.wallClock()); // every (re)start maps the current local time again
    this.startT = this.window.startT;
    this.t = this.startT;
    this.algorithm = algorithm;
    this.speed = speed;
    this.running = true;
    this.traffic = 1;
    this.surge = 1;
    // every ride competes with the whole fleet; the service guarantee is always on (as the server)
    this.rides = new Map();
    this.offers = new Map();
    this.decisions = new Map();
    this.nextRideId = 1001;
    this.nextOfferId = 1;
    this.nextDecisionId = 1;
    this.events = [];
    this.rideUpdates = new Set();
    this.waits = [];
    this._buildFleet();
    const trips = this.drivers.reduce((s, d) => s + d.trips, 0);
    this.served = trips + this.drivers.filter((d) => d.rideId != null).length;
    this.expired = Math.round(this.served * 0.045);
    for (let i = 0; i < 60; i += 1) this.waits.push(this.rng.uniform(3.5, 9.5));
    this.nextArrival = this.t + this._interArrival();
    this.history = this._warmHistory();
    this.nextHistoryT = (Math.floor(this.t / HISTORY_EVERY_S) + 1) * HISTORY_EVERY_S;
  }

  _buildFleet() {
    const r = this.rng;
    const n = this.opts.backgroundDrivers;
    const { ratio, pay: payRatio } = PROFILE[this.algorithm] ?? PROFILE.ours;
    const pr = mulberry32(this.opts.seed * 7919 + 13); // pay noise: its own stream, so the city layout does not move
    const nFt = Math.round(n * 0.4);
    const nPt = Math.round(n * 0.45);
    const groups = r.shuffle([...Array(nFt).fill(0), ...Array(nPt).fill(1), ...Array(Math.max(0, n - nFt - nPt)).fill(2)]);
    const carW = CARS.map((c) => c[1]);
    const homeW = ZONE_LIST.map((z) => Math.sqrt(z.weight));
    const used = new Set();
    this.drivers = [];
    for (let i = 0; i < n; i += 1) {
      const g = groups[i];
      let name;
      do { name = `${r.pick(FIRST)} ${INITIALS[r.int(0, INITIALS.length)]}.`; } while (used.has(name));
      used.add(name);
      const night = g !== 1 && r.next() < 0.12;
      let on;
      let off;
      if (night) { on = 20 + r.uniform(0, 2); off = on + 9; }
      else if (g === 0) { on = 7 + r.uniform(0, 3); off = on + 10 + r.uniform(0, 2.5); }
      else if (g === 1) { on = 17 + r.uniform(0, 2.5); off = on + 3 + r.uniform(0, 1.5); }
      else { on = 11 + r.uniform(0, 4); off = on + 6 + r.uniform(0, 2); }
      const shiftH = off - on;
      const before = g === 0 ? 4 * shiftH * r.uniform(0.85, 1) : g === 1 ? r.int(1, 3) * shiftH : r.int(3, 5) * shiftH * 0.9;
      const todH = (this.t % DAY) / 3600; // hours since midnight
      // online today up to now: today's shift so far, plus last night's shift after midnight
      const todayH = Math.max(0, Math.min(todH, off) - on) + (off > 24 ? Math.max(0, Math.min(todH, off - 24)) : 0);
      const factor = g === 0 ? 1 : g === 1 ? ratio : (1 + ratio) / 2;
      const rate = BASE_RATE_FT * factor * (1 + r.normal(0, g === 1 ? 0.12 : 0.09));
      const payFactor = g === 0 ? 1 : g === 1 ? payRatio : (1 + payRatio) / 2;
      const pay = BASE_PAY_FT * payFactor * (1 + pr.normal(0, 0.08));
      const d = this._newDriver({
        id: i, name, group: g, home: r.weighted(homeW), shift: { on, off }, scheduled: before + shiftH * (g === 0 ? 2 : 1.4),
        hours: before + todayH, todayH, rate, pay, busy: Math.min(0.85, Math.max(0.3, r.normal(0.57, 0.07))),
        car: { car: CARS[r.weighted(carW)][0], colour: r.pick(COLOURS), plate: this._plate(r), rating: round(r.uniform(4.62, 4.99), 2) },
        text: null, // the server's line for a fleet driver, built in persona()
      });
      this.drivers.push(d);
    }
    this.personaIds = [];
    const todH = (this.t % DAY) / 3600;
    PERSONAS.forEach((p, k) => {
      const pr = mulberry32(hashString(p.name));
      const id = n + k;
      const len = (xs) => xs.reduce((sum, [a, b]) => sum + (b - a), 0);
      const past = p.shifts.filter(([, b]) => b <= 0);
      const todayH = past.reduce((sum, [a, b]) => sum + Math.max(0, b - Math.max(a, -todH)), 0);
      const total = len(p.shifts);
      const d = this._newDriver({
        id, name: p.name, group: p.group, home: ZONE_BY_NAME[p.home], shift: null, scheduled: total,
        shifts: p.shifts.map(([a, b]) => [this.t + a * 3600, this.t + b * 3600]),
        hours: len(past), todayH, rate: p.rate, pay: p.pay, busy: p.busy, text: p.text(Math.round(total)), persona: k,
        car: { car: CARS[pr.weighted(carW)][0], colour: pr.pick(COLOURS), plate: this._plate(pr), rating: round(pr.uniform(4.78, 4.97), 2) },
      });
      this.drivers.push(d);
      this.personaIds.push(id);
    });
    // place everyone: online drivers are busy (mid-trip) or idle near home
    for (const d of this.drivers) {
      d.online = this._scheduledOnline(d, this.t);
      d.status = d.online ? 'idle' : 'offline';
      const z = d.persona != null ? d.home : r.weighted(ZONE_LIST.map((zz, i) => zz.weight * (i === d.home ? 4 : 1)));
      d.pos = d.persona != null ? { lat: ZONE_LIST[z].lat, lon: ZONE_LIST[z].lon } : randomPointInZone(z, r);
      d.zone = zoneOf(d.pos.lat, d.pos.lon);
      if (d.online && d.persona == null && r.next() < 0.55) this._warmTrip(d);
    }
  }

  /**
   * cum = value so far (the dispatch score the rules balance, counted at assignment);
   * earned = take-home pay so far (driver share x fare, credited at drop-off).
   */
  _newDriver({ id, name, group, home, shift, shifts = null, scheduled, hours, todayH, rate, pay, busy, car, text, persona = null }) {
    return {
      id, name, short: shortName(name), group, home, shift, shifts, scheduled: round(scheduled, 1), car, text, persona,
      online: false, override: null, manual: 0, pendingOffline: false,
      status: 'offline', pos: null, bearing: 0, zone: home, path: null, rideId: null, offerId: null,
      cum: rate * hours, earned: pay * hours, onlineSec: hours * 3600, busySec: hours * 3600 * busy,
      trips: Math.max(0, Math.round(hours * (0.6 + 1.6 * busy))),
      today: { day: Math.floor(this.t / DAY), onlineSec: todayH * 3600, earned: pay * todayH, trips: Math.round(todayH * (0.6 + 1.6 * busy)) },
      idleSince: this.t, recent: [],
    };
  }

  _plate(r) {
    const L = 'ABCDEFGHJKMNPRSTUVWXYZ';
    return `KA ${pad(r.int(1, 6))} ${L[r.int(0, L.length)]}${L[r.int(0, L.length)]} ${r.int(1000, 10000)}`;
  }

  _warmTrip(d) {
    const r = this.rng;
    const ride = this._newRide({ pickup: d.pos, dropoff: this._randomDropoff(d.zone, r), manual: false });
    const pickupMin = r.uniform(1, 8);
    const phase = r.next() < 0.35 ? 'arriving' : 'on_trip';
    ride.requested_at = this.t - (phase === 'arriving' ? 60 : pickupMin * 60 + r.uniform(60, ride.duration_min * 50));
    ride.assigned_at = Math.floor((ride.requested_at + 30) / 30) * 30;
    ride.driverId = d.id;
    ride.earn = this._utility(ride.distance_km, pickupMin * (SPEED_KMH[hourOf(this.t)] / 60), this.t);
    // the pay of a trip in progress is credited at its drop-off, so it is not in the warm total yet
    d.earned = Math.max(0, d.earned - ride.pay);
    d.today.earned = Math.max(0, d.today.earned - ride.pay);
    d.rideId = ride.id;
    if (phase === 'arriving') {
      ride.status = 'arriving';
      const start = randomPointInZone(d.zone, r, 1.6);
      const pts = lPath(start, ride.pickup, 0, r.next() < 0.5);
      d.path = { pts, t0: this.t - 60, t1: this.t - 60 + pickupMin * 60 };
      d.status = 'to_pickup';
    } else {
      ride.status = 'on_trip';
      ride.picked_at = ride.assigned_at + pickupMin * 60;
      const pts = lPath(ride.pickup, ride.dropoff, 0, r.next() < 0.5);
      d.path = { pts, t0: ride.picked_at, t1: ride.picked_at + ride.duration_min * 60 };
      if (d.path.t1 <= this.t + 30) d.path.t1 = this.t + 30 + r.uniform(0, 600);
      d.status = 'on_trip';
    }
    this.rides.set(ride.id, ride);
  }

  _warmHistory() {
    const target = (PROFILE[this.algorithm] ?? PROFILE.ours).ratio;
    const cur = this._historyPoint();
    const out = [];
    const step = HISTORY_EVERY_S;
    const nPts = Math.floor(this.t / step);
    const rng = mulberry32(this.opts.seed + 99);
    const phase = rng.uniform(0, 6);
    for (let k = 1; k <= nPts; k += 1) {
      const t = k * step;
      const h = t / 3600;
      if (h < 3) { out.push([t, null, null, round(cur[3] * (t / this.t), 2)]); continue; }
      let ratio = target + (1.12 - target) * Math.exp(-h / 26) + 0.05 * Math.sin(h / 5.3 + phase) * Math.exp(-h / 70);
      const blend = Math.max(0, 1 - (this.t - t) / (6 * 3600));
      if (cur[1] != null) ratio = ratio * (1 - blend) + cur[1] * blend;
      const between = 0.247 * (BASE_RATE_FT * (ratio - 1)) ** 2;
      out.push([t, round(ratio, 4), round(between, 3), round(cur[3] * (t / this.t), 2)]);
    }
    if (out.length && out[out.length - 1][0] === this.t) out.pop();
    out.push(cur);
    return out.slice(-MAX_HISTORY);
  }

  // ------------------------------------------------------------ model helpers
  _speed(t) { return SPEED_KMH[hourOf(t)]; }
  _cMult(t = this.t) { return Math.min(1.6, Math.max(0.7, 17 / this._speed(t))) * this.traffic; }
  _minutes(km, t = this.t) { return (km / this._speed(t)) * 60 * this.traffic; }
  _utility(tripKm, pickupKm, t = this.t) {
    const c = this._cMult(t);
    return (FPK * tripKm) / c - FPK * pickupKm * c;
  }
  _fare(km, min) {
    const tf = MOCK_CITY_META.tariff;
    // like the server: more demand than normal also raises fares; less demand does not lower them
    return Math.round(Math.max(tf.min_fare, tf.base + tf.per_km * km + tf.per_min * min) * Math.max(1, this.surge));
  }
  _interArrival() {
    const perMin = PEAK_REQ_PER_MIN * DEMAND[hourOf(this.t)] * this.surge * (this.opts.backgroundDrivers / 60);
    return perMin > 0 ? this.rng.exp(perMin / 60) : Infinity;
  }
  _scheduledOnline(d, t) {
    if (d.override != null) return d.override;
    if (d.shifts) return d.shifts.some(([a, b]) => t >= a && t < b); // the demo drivers' own shifts
    const day = Math.floor(t / DAY);
    for (const k of [day, day - 1]) {
      const a = k * DAY + d.shift.on * 3600;
      const b = k * DAY + d.shift.off * 3600;
      if (t >= a && t < b) return true;
    }
    return false;
  }
  _randomDropoff(o, r) {
    const oz = ZONE_LIST[o];
    const w = ZONE_LIST.map((z, i) => (i === o ? 0.05 : 1) * z.weight * Math.exp(-haversineKm(oz, z) / 7));
    const d = r.weighted(w);
    return { ...randomPointInZone(d, r), name: ZONE_LIST[d].name };
  }
  _posOf(d, t = this.t) {
    if (d.path) {
      const f = d.path.t1 > d.path.t0 ? (t - d.path.t0) / (d.path.t1 - d.path.t0) : 1;
      const p = pointAlong(d.path.pts, f);
      return { lat: p.lat, lon: p.lon, bearing: p.bearing };
    }
    return { lat: d.pos.lat, lon: d.pos.lon, bearing: d.bearing };
  }
  _event(kind, ride, driver, text, decisionId = null) {
    this.events.push({
      kind,
      ride_id: ride ? ride.id : null,
      driver_id: driver ? driver.id : null,
      decision_id: decisionId ?? ride?.decisionId ?? null,
      manual: Boolean(ride?.manual || (driver && driver.manual > 0)),
      t: round(this.t, 1),
      clock: this._clock(this.t),
      text,
    });
    if (this.events.length > 400) this.events.splice(0, this.events.length - 400);
  }
  _touch(ride) { if (ride.manual) this.rideUpdates.add(ride.id); }

  _newRide({ pickup, dropoff, manual, rider_name = null }) {
    const o = zoneOf(pickup.lat, pickup.lon);
    const d = zoneOf(dropoff.lat, dropoff.lon);
    const p = { lat: pickup.lat, lon: pickup.lon, name: pickup.name || ZONE_LIST[o].name };
    const q = { lat: dropoff.lat, lon: dropoff.lon, name: dropoff.name || ZONE_LIST[d].name };
    let km = pathLengthKm(lPath(p, q)) + 0.3;
    if (o === d) km = Math.max(km, 1.3 * haversineKm(p, q), 1.2);
    const min = this._minutes(km);
    const fare = this._fare(km, min);
    return {
      id: this.nextRideId++, manual, rider_name, status: 'searching', pickup: p, dropoff: q, o, d,
      requested_at: this.t, assigned_at: null, picked_at: null, dropped_at: null,
      fare, distance_km: round(km, 2), duration_min: round(min, 1),
      driverId: null, decisionId: null, offerId: null, excluded: new Set(),
      earn: 0, // value of the trip for its driver (the dispatch score), set at assignment
      pay: this._pay(fare), // what its driver takes home, credited at drop-off
    };
  }

  _pay(fare) { return round(DRIVER_SHARE * fare, 2); }

  // ------------------------------------------------------------ time
  advance(realDt) {
    if (this.running && realDt > 0) this.step(realDt * this.speed);
    const now = this.now();
    for (const o of [...this.offers.values()]) {
      if (now >= o.expiresAt) this._declineOffer(o, true);
    }
  }

  step(sim) {
    const end = this.t + Math.max(0, sim);
    while (this.t < end - 1e-9) {
      const nextDispatch = (Math.floor(this.t / DISPATCH_S + 1e-9) + 1) * DISPATCH_S;
      const tNext = Math.min(end, nextDispatch, this.t + SUBSTEP_S);
      this._advanceTo(tNext);
      if (Math.abs(tNext - nextDispatch) < 1e-6) this._dispatch();
    }
  }

  _advanceTo(t1) {
    const t0 = this.t;
    while (this.opts.backgroundDemand && this.nextArrival <= t1) {
      this.t = this.nextArrival;
      this._backgroundRequest();
      this.nextArrival = this.t + this._interArrival();
    }
    this.t = t1;
    const dt = t1 - t0;
    const newDay = Math.floor(t1 / DAY) !== Math.floor(t0 / DAY);
    for (const d of this.drivers) {
      if (newDay) d.today = { day: Math.floor(t1 / DAY), onlineSec: 0, earned: 0, trips: 0 };
      if (d.online) { d.onlineSec += dt; d.today.onlineSec += dt; }
      this._moveDriver(d, t1);
      this._applyShift(d, t1);
    }
    // as the server: a searching ride expires after PATIENCE_S; an offered one waits for the
    // Driver tab and expires only if the offer comes back after that (see _declineOffer)
    for (const ride of this.rides.values()) {
      if (ride.status === 'searching' && t1 - ride.requested_at >= PATIENCE_S) this._expire(ride);
    }
    while (this.nextHistoryT <= t1) {
      const pt = this._historyPoint();
      pt[0] = this.nextHistoryT;
      this.history.push(pt);
      if (this.history.length > MAX_HISTORY) this.history.splice(0, this.history.length - MAX_HISTORY);
      this.nextHistoryT += HISTORY_EVERY_S;
    }
    if (this.rides.size > 3000) this._pruneRides();
  }

  _moveDriver(d, t1) {
    let guard = 0;
    while (d.path && d.path.t1 <= t1 && guard < 4) {
      guard += 1;
      const at = d.path.t1;
      const end = d.path.pts[d.path.pts.length - 1];
      const last = d.path.pts[d.path.pts.length - 2] || end;
      const ride = this.rides.get(d.rideId);
      d.pos = { lat: end.lat, lon: end.lon };
      d.bearing = pointAlong([last, end], 1).bearing;
      d.zone = zoneOf(end.lat, end.lon);
      d.path = null;
      if (!ride) { d.status = d.online ? 'idle' : 'offline'; d.rideId = null; break; }
      const saveT = this.t;
      this.t = at;
      if (d.status === 'to_pickup') {
        ride.status = 'on_trip';
        ride.picked_at = at;
        this.waits.push((at - ride.requested_at) / 60);
        if (this.waits.length > 200) this.waits.shift();
        d.status = 'on_trip';
        const pts = lPath(ride.pickup, ride.dropoff, 0, (ride.id % 2) === 0);
        d.path = { pts, t0: at, t1: at + this._minutes(ride.distance_km - 0.3, at) * 60 };
        this._event('picked_up', ride, d, `${d.short} picked up ride #${ride.id} at ${ride.pickup.name}`);
        this._touch(ride);
      } else if (d.status === 'on_trip') {
        ride.status = 'completed';
        ride.dropped_at = at;
        d.earned += ride.pay;
        d.today.earned += ride.pay;
        d.trips += 1;
        d.today.trips += 1;
        d.recent.unshift({ t: round(at, 1), clock: this._clock(at), ride_id: ride.id, earn: ride.pay, from: ride.pickup.name, to: ride.dropoff.name });
        d.recent = d.recent.slice(0, 10);
        d.rideId = null;
        d.idleSince = at;
        d.status = 'idle';
        this._event('completed', ride, d, `${d.short} dropped off ride #${ride.id} at ${ride.dropoff.name} and earned ${fmtMoney(ride.pay, CUR)}`);
        this._touch(ride);
        if (d.pendingOffline || !this._scheduledOnline(d, at)) this._goOffline(d);
      }
      this.t = saveT;
    }
  }

  _applyShift(d, t) {
    const want = this._scheduledOnline(d, t);
    if (want && !d.online) {
      d.online = true;
      d.pendingOffline = false;
      d.status = 'idle';
      d.idleSince = t;
      if (d.override == null) {
        d.pos = randomPointInZone(d.home, this.rng);
        d.zone = d.home;
      }
    } else if (!want && d.online && !d.pendingOffline) {
      if (d.status === 'idle') this._goOffline(d);
      else if (d.status === 'offered') {
        const o = this.offers.get(d.offerId);
        if (o) this._declineOffer(o, false);
        this._goOffline(d);
      } else d.pendingOffline = true;
    }
  }

  _goOffline(d) {
    d.online = false;
    d.pendingOffline = false;
    d.status = 'offline';
    d.path = null;
  }

  _backgroundRequest() {
    const r = this.rng;
    const o = r.weighted(ZONE_LIST.map((z) => z.weight));
    const pickup = { ...randomPointInZone(o, r), name: ZONE_LIST[o].name };
    const dropoff = this._randomDropoff(o, r);
    const ride = this._newRide({ pickup, dropoff, manual: false });
    this.rides.set(ride.id, ride);
    this._event('requested', ride, null, `New request at ${ride.pickup.name} → ${ride.dropoff.name}`);
  }

  _expire(ride) {
    if (ride.offerId != null) {
      const o = this.offers.get(ride.offerId);
      if (o) {
        const d = this.drivers[o.driverId];
        d.status = d.online ? 'idle' : 'offline';
        d.offerId = null;
        this.offers.delete(o.id);
      }
      ride.offerId = null;
    }
    ride.status = 'expired';
    this.expired += 1;
    const mins = Math.round((this.t - ride.requested_at) / 60);
    this._event('expired', ride, null, `Ride #${ride.id} at ${ride.pickup.name} expired after ${mins} minutes without a driver`);
    this._touch(ride);
  }

  _pruneRides() {
    for (const [id, r] of this.rides) {
      if (!ACTIVE.has(r.status) && !r.manual && this.t - r.requested_at > 2 * 3600) this.rides.delete(id);
    }
  }

  // ------------------------------------------------------------ dispatch
  _fleetStats() {
    const rated = this.drivers.filter((d) => d.onlineSec >= 7200);
    const pool = rated.length ? rated : this.drivers;
    const rates = pool.map((d) => d.cum / Math.max(d.onlineSec / 3600, 0.5));
    const groupRate = [0, 1, 2].map((g) => {
      const xs = pool.filter((d) => d.group === g).map((d) => d.cum / Math.max(d.onlineSec / 3600, 0.5));
      return xs.length ? mean(xs) : mean(rates);
    });
    return {
      rate: mean(rates),
      groupRate,
      total: mean(pool.map((d) => d.cum)),
      busy: mean(pool.map((d) => d.busySec / Math.max(d.onlineSec, 1))),
      hours: mean(pool.map((d) => d.onlineSec / 3600)),
      w: mean(ZONE_LIST.map((z) => z.weight)),
    };
  }

  _candidates(ride, { include = [], maxKm = MAX_PICKUP_KM, taken = new Set(), only = null } = {}) {
    const out = [];
    for (const d of this.drivers) {
      if (only && !only.includes(d.id)) continue;
      const forced = include.includes(d.id);
      const free = d.online && d.status === 'idle' && !d.pendingOffline && !taken.has(d.id) && !ride.excluded.has(d.id);
      if (!free && !forced) continue;
      const pos = this._posOf(d);
      const pickupKm = pathLengthKm(lPath(pos, ride.pickup));
      if (pickupKm > maxKm && !forced) continue;
      out.push({ d, pickupKm });
    }
    return out;
  }

  /**
   * Score the candidates with `algo` (and the counterfactual rule `other`).
   * Live dispatch only sends drivers who would earn from the trip (`requireEarn`),
   * except for "nearest", which sends the closest driver whatever the trip is worth.
   * `force` ('guarantee'): when no driver qualifies, the best-ranked one still gets
   * the ride and the explanation says why (as the server does).
   */
  _decide(ride, cands, algo, other, { record = true, requireEarn = false, force = null } = {}) {
    const req = {
      tripKm: ride.distance_km, c: this._cMult(), destW: ZONE_LIST[ride.d].weight,
      wait: Math.min(1, Math.max(0, (this.t - ride.requested_at) / PATIENCE_S)), tripValue: MOCK_TRIP_VALUE,
    };
    const fleet = this._fleetStats();
    const info = cands.map(({ d, pickupKm }) => ({
      id: d.id, group: d.group, hours: d.onlineSec / 3600, cum: d.cum,
      busy: d.busySec / Math.max(d.onlineSec, 1), pickupKm, zoneW: ZONE_LIST[d.zone].weight,
    }));
    const rows = (id, needEarn = requireEarn) => {
      const scores = scoreCandidates(id, req, info, fleet, FPK);
      // FairFare + riders never refuses a rider next to a free driver: every candidate counts
      const eligible = (s) => !needEarn || ruleKind(id) === 'nearest' || noRefusal(id) || s.earn > 0;
      const best = scores.reduce((b, s) => (eligible(s) && (b == null || s.score > b.score) ? s : b), null);
      const list = scores.map((s, k) => {
        const d = cands[k].d;
        return {
          driver_id: d.id, name: d.name, group: d.group,
          pickup_km: round(cands[k].pickupKm, 2), pickup_min: round(this._minutes(cands[k].pickupKm), 1),
          value: s.value, pay_penalty: s.pay_penalty, access_penalty: s.access_penalty, future: s.future, rider: s.rider, score: s.score,
          hours_week: round(d.onlineSec / 3600, 2), rate: round(s.rate, 2),
          pay_rate: d.onlineSec > 180 ? round(d.earned / (d.onlineSec / 3600), 2) : null,
          busy_share: round(d.busySec / Math.max(d.onlineSec, 1), 3), chosen: s === best,
          _earn: s.earn, _persona: d.persona != null,
        };
      }).sort((a, b) => b.score - a.score);
      const keep = list.filter((c, i) => i < 8 || c.chosen || c._persona);
      return { best: list.find((c) => c.chosen) ?? null, list, keep };
    };
    let mine = rows(algo);
    let forced = false;
    if (!mine.best && force && requireEarn) {
      // the rule would let the ride wait (no driver earns from it); the service
      // guarantee sends its best-ranked driver instead
      mine = rows(algo, false);
      forced = mine.best != null;
    }
    if (!mine.best) return null;
    const runner = mine.list.find((c) => !c.chosen) ?? null;
    const clean = (c) => {
      const { _earn, _persona, ...rest } = c;
      return rest;
    };
    let counterfactual = null;
    let cf = other ? rows(other) : null;
    if (cf && !cf.best && force) cf = rows(other, false);
    if (cf?.best) {
      counterfactual = {
        algorithm: other, algorithm_name: ALGO_BY_ID[other].name,
        chosen_driver_id: cf.best.driver_id, chosen_name: cf.best.name, candidates: cf.keep.map(clean),
      };
    }
    const dec = {
      id: this.nextDecisionId++, t: round(this.t, 1), clock: this._clock(this.t), ride_id: ride.id,
      algorithm: algo, algorithm_name: ALGO_BY_ID[algo]?.name ?? algo,
      chosen_driver_id: mine.best.driver_id, chosen_name: mine.best.name,
      candidates: mine.keep.map(clean), counterfactual,
      explanation: explainChoice(algo, mine.best, runner, fmt),
    };
    if (forced) {
      const label = ruleLabel(algo, true);
      let why;
      if (ride.manual) why = 'a rider is never left waiting while a driver is free within reach, so it goes to the best-ranked one';
      else {
        why = `before its ${PATIENCE_S / 60} minutes run out a rider is never left waiting `
          + 'while a driver is free within reach, so it goes to the best-ranked one';
      }
      dec.explanation = `Every score was at or below zero, so ${label} would normally let the ride wait; ${why}. ${dec.explanation}`;
    }
    if (record) {
      this.decisions.set(dec.id, dec);
      if (this.decisions.size > MAX_DECISIONS) this.decisions.delete(this.decisions.keys().next().value);
    }
    return { decision: dec, earn: mine.best._earn, pickupKm: mine.best.pickup_km };
  }

  _otherRule(algo) { return algo === 'kang' ? 'ours' : 'kang'; }

  /** Where a driver will be free: the drop-off of the current ride, else where the car is. */
  _freeAt(d) {
    const ride = d.rideId != null ? this.rides.get(d.rideId) : null;
    return ride ? ride.dropoff : this._posOf(d);
  }

  /** True when this dispatch round is the ride's last: it expires before the next one. */
  _lastRound(ride) {
    return this.t + DISPATCH_S > ride.requested_at + PATIENCE_S + 1e-9;
  }

  /**
   * The Rider tab's default pickup: next to the drivers open in a Driver tab (free ones first),
   * else where most demo drivers can reach; ties go to the place nearest to all of them.
   */
  suggestedPickup() {
    const manual = this.drivers.filter((d) => d.manual > 0);
    const all = this.personaIds.map((id) => this.drivers[id]);
    const pick = [manual.filter((d) => d.online && d.status === 'idle'), manual.filter((d) => d.online),
      all.filter((d) => d.online), all];
    const use = pick.find((g) => g.length) ?? [];
    if (!use.length || !PLACE_LIST.length) return PLACE_LIST[0] ? latlon(PLACE_LIST[0]) : null;
    const free = use.map((d) => this._freeAt(d));
    const now = use.map((d) => this._posOf(d));
    let best = null;
    let key = null;
    for (const pl of PLACE_LIST) {
      const reach = free.filter((p) => pathLengthKm(lPath(p, pl)) <= MAX_PICKUP_KM).length;
      const far = Math.max(...now.map((p) => haversineKm(p, pl)));
      if (!best || reach > key[0] || (reach === key[0] && far < key[1])) { best = pl; key = [reach, far]; }
    }
    return latlon({ lat: best.lat, lon: best.lon, name: best.name });
  }

  _dispatch() {
    const waiting = [...this.rides.values()].filter((r) => r.status === 'searching')
      .sort((a, b) => a.requested_at - b.requested_at || a.id - b.id);
    if (!waiting.length) return;
    const taken = new Set();
    for (const ride of waiting) {
      if (ride.status !== 'searching') continue;
      const cands = this._candidates(ride, { taken });
      if (!cands.length) continue;
      // the service guarantee: a rider-tab ride at once, a background ride at its last round
      const guaranteed = ride.manual || this._lastRound(ride);
      const res = this._decide(ride, cands, this.algorithm, this._otherRule(this.algorithm),
        { requireEarn: true, force: guaranteed ? 'guarantee' : null });
      if (!res) continue;
      const d = this.drivers[res.decision.chosen_driver_id];
      taken.add(d.id);
      ride.decisionId = res.decision.id;
      if (d.manual > 0) this._makeOffer(ride, d, res);
      else this._assign(ride, d, res.earn);
    }
  }

  /** Start the trip; `accepted` when a Driver tab accepted the offer (that event is already logged). */
  _assign(ride, d, earn, accepted = false) {
    const pos = this._posOf(d);
    const pts = lPath(pos, ride.pickup, 0, (ride.id % 3) === 0);
    const km = pathLengthKm(pts);
    const pickupMin = this._minutes(km);
    ride.status = 'arriving';
    ride.assigned_at = round(this.t, 1);
    ride.driverId = d.id;
    ride.offerId = null;
    ride.earn = earn;
    d.status = 'to_pickup';
    d.rideId = ride.id;
    d.offerId = null;
    d.path = { pts, t0: this.t, t1: this.t + Math.max(20, pickupMin * 60) };
    d.cum += earn;
    d.busySec += Math.ceil((pickupMin + ride.duration_min) / 5) * 300;
    this.served += 1;
    if (!accepted) this._event('assigned', ride, d, `Ride #${ride.id} at ${ride.pickup.name} goes to ${d.short}, ${fmtKm(km)} away`);
    this._touch(ride);
  }

  _makeOffer(ride, d, res) {
    const now = this.now();
    const offer = {
      id: this.nextOfferId++, rideId: ride.id, driverId: d.id, decisionId: res.decision.id,
      createdAt: now, expiresAt: now + OFFER_TIMEOUT_S * 1000, value: res.earn, pickupKm: res.pickupKm,
    };
    this.offers.set(offer.id, offer);
    ride.status = 'offered';
    ride.offerId = offer.id;
    d.status = 'offered';
    d.offerId = offer.id;
    this._event('offer', ride, d, `${d.short} got an offer for ride #${ride.id} at ${ride.pickup.name}`);
    this._touch(ride);
  }

  _declineOffer(o, timeout) {
    const ride = this.rides.get(o.rideId);
    const d = this.drivers[o.driverId];
    this.offers.delete(o.id);
    d.offerId = null;
    if (d.status === 'offered') d.status = d.online ? 'idle' : 'offline';
    if (ride && ride.status === 'offered') {
      ride.status = 'searching';
      ride.offerId = null;
      ride.excluded.add(d.id);
      this._event('declined', ride, d, timeout
        ? `${d.short} let the offer for ride #${ride.id} run out`
        : `${d.short} declined ride #${ride.id}`);
      this._touch(ride);
      if (this.t - ride.requested_at >= PATIENCE_S) this._expire(ride);
    }
  }

  // ------------------------------------------------------------ public actions
  _driverOr404(id) {
    const d = this.drivers[id];
    if (!d) throw Object.assign(new Error(`There is no driver ${id}.`), { status: 404 });
    return d;
  }
  _rideOr404(id) {
    const r = this.rides.get(Number(id));
    if (!r) throw Object.assign(new Error(`There is no ride ${id}.`), { status: 404 });
    return r;
  }

  /**
   * CONTRACTS 6.2 rules 10 and 14: a ride whose pickup and drop-off are under 50 m apart is
   * refused; pickups must be inside the service area, drop-offs at most 30 km outside it.
   * Returns the km the drop-off lies outside the area (0 inside).
   */
  _checkTrip(pickup, dropoff) {
    const bad = (msg) => Object.assign(new Error(msg), { status: 400 });
    if (haversineKm(pickup, dropoff) < 0.05) {
      throw bad('The pickup and the drop-off are the same place; choose somewhere to go.');
    }
    const city = MOCK_CITY_META.name;
    const out0 = serviceArea(pickup.lat, pickup.lon).outside_km;
    if (out0 > 0) throw bad(`Pickups must be inside FairFare's ${city} area; this point is ${Math.round(out0)} km outside it.`);
    const out = serviceArea(dropoff.lat, dropoff.lon).outside_km;
    if (out > MAX_DROPOFF_OUT_KM) {
      throw bad(`That drop-off is ${Math.round(out)} km outside FairFare's ${city} area; drop-offs can be at most ${MAX_DROPOFF_OUT_KM} km outside it.`);
    }
    return out;
  }

  quote(pickup, dropoff) {
    const out = this._checkTrip(pickup, dropoff);
    const ride = this._newRide({ pickup, dropoff, manual: true });
    this.nextRideId -= 1; // a quote is not a ride
    const cands = this._candidates(ride);
    const best = cands.reduce((b, c) => (b == null || c.pickupKm < b.pickupKm ? c : b), null);
    return {
      fare: ride.fare, currency: CUR, distance_km: ride.distance_km, duration_min: ride.duration_min,
      pickup_eta_min: best ? round(this._minutes(best.pickupKm), 1) : null,
      traffic_factor: round(this._cMult(), 2),
      pickup: latlon(ride.pickup), dropoff: latlon(ride.dropoff),
      pickup_zone: ZONE_LIST[ride.o].name, dropoff_zone: ZONE_LIST[ride.d].name,
      dropoff_outside_km: round(out, 2), driver_pay: ride.pay, driver_share: DRIVER_SHARE,
    };
  }

  requestRide(pickup, dropoff, riderName = null, { manual = true } = {}) {
    const out = this._checkTrip(pickup, dropoff);
    const ride = this._newRide({ pickup, dropoff, manual, rider_name: riderName });
    ride.outsideKm = out;
    this.rides.set(ride.id, ride);
    this._event('requested', ride, null, `${riderName || 'A rider'} requested a ride at ${ride.pickup.name} → ${ride.dropoff.name}`);
    this._touch(ride);
    return this.ride(ride.id);
  }

  cancelRide(id) {
    const ride = this._rideOr404(id);
    if (!ACTIVE.has(ride.status)) return this.ride(id);
    if (ride.offerId != null) {
      const o = this.offers.get(ride.offerId);
      if (o) { this.offers.delete(o.id); const d = this.drivers[o.driverId]; d.offerId = null; d.status = d.online ? 'idle' : 'offline'; }
    }
    if (ride.driverId != null && (ride.status === 'arriving' || ride.status === 'on_trip')) {
      const d = this.drivers[ride.driverId];
      const pos = this._posOf(d);
      d.pos = { lat: pos.lat, lon: pos.lon };
      d.bearing = pos.bearing;
      d.path = null;
      d.rideId = null;
      d.status = d.online ? 'idle' : 'offline';
      d.idleSince = this.t;
      if (d.pendingOffline) this._goOffline(d);
    }
    ride.status = 'cancelled';
    this._event('cancelled', ride, null, `Ride #${ride.id} was cancelled by the rider`);
    this._touch(ride);
    return this.ride(id);
  }

  setOnline(id, online) {
    const d = this._driverOr404(id);
    d.override = Boolean(online);
    if (online && !d.online) {
      d.online = true;
      d.status = 'idle';
      d.pendingOffline = false;
      d.idleSince = this.t;
    } else if (!online && d.online) {
      if (d.status === 'offered') {
        const o = this.offers.get(d.offerId);
        if (o) this._declineOffer(o, false);
      }
      if (d.status === 'idle') this._goOffline(d);
      else d.pendingOffline = true;
    }
    return this.persona(id);
  }

  setManual(id, manual) {
    const d = this.drivers[id];
    if (!d) return;
    d.manual = Math.max(0, d.manual + (manual ? 1 : -1));
  }

  acceptOffer(offerId) {
    const o = this.offers.get(Number(offerId));
    if (!o) throw Object.assign(new Error('This offer is no longer open.'), { status: 404 });
    const ride = this.rides.get(o.rideId);
    const d = this.drivers[o.driverId];
    this.offers.delete(o.id);
    d.offerId = null;
    this._event('accepted', ride, d, `${d.short} accepted ride #${ride.id} at ${ride.pickup.name}`);
    this._assign(ride, d, o.value, true);
    return this.persona(d.id);
  }

  declineOffer(offerId) {
    const o = this.offers.get(Number(offerId));
    if (!o) throw Object.assign(new Error('This offer is no longer open.'), { status: 404 });
    this._declineOffer(o, false);
    return this.persona(o.driverId);
  }

  setAlgorithm(id) {
    if (!ALGO_BY_ID[id]) throw Object.assign(new Error(`Unknown algorithm '${id}'.`), { status: 400 });
    this.algorithm = id;
  }

  // ------------------------------------------------------------ views
  ride(id) {
    const r = this._rideOr404(id);
    const d = r.driverId != null ? this.drivers[r.driverId] : null;
    let eta = null;
    let route = [];
    let card = null;
    if (d && (r.status === 'arriving' || r.status === 'on_trip')) {
      const pos = this._posOf(d);
      if (d.path) {
        eta = round(Math.max(0, d.path.t1 - this.t) / 60, 1);
        const f = d.path.t1 > d.path.t0 ? (this.t - d.path.t0) / (d.path.t1 - d.path.t0) : 1;
        route = this._remaining(d.path.pts, f, pos);
      }
      card = this._card(d, pos);
    } else if (d && r.status === 'completed') {
      card = this._card(d, this._posOf(d));
    }
    return {
      id: r.id, status: r.status, manual: r.manual, rider_name: r.rider_name,
      pickup: latlon(r.pickup), dropoff: latlon(r.dropoff),
      requested_at: r.requested_at, assigned_at: r.assigned_at, picked_at: r.picked_at, dropped_at: r.dropped_at,
      fare: r.fare, currency: CUR, distance_km: r.distance_km, duration_min: r.duration_min,
      eta_min: eta, driver: card, decision_id: r.decisionId, route,
      dropoff_outside_km: round(r.outsideKm ?? 0, 2),
    };
  }

  _remaining(pts, f, pos) {
    const total = pathLengthKm(pts);
    let acc = 0;
    const out = [toLonLat(pos)];
    for (let i = 1; i < pts.length; i += 1) {
      acc += haversineKm(pts[i - 1], pts[i]);
      if (acc / Math.max(total, 1e-9) > f + 1e-9) out.push(toLonLat(pts[i]));
    }
    if (out.length === 1) out.push(toLonLat(pts[pts.length - 1]));
    return out;
  }

  _card(d, pos) {
    return {
      id: d.id, name: d.name, car: d.car.car, colour: d.car.colour, plate: d.car.plate, rating: d.car.rating,
      lat: round5(pos.lat), lon: round5(pos.lon), bearing: round(pos.bearing, 1), group: d.group,
    };
  }

  _offerView(o) {
    const ride = this.rides.get(o.rideId);
    const d = this.drivers[o.driverId];
    const pickupMin = this._minutes(o.pickupKm);
    return {
      id: o.id, ride_id: ride.id, driver_id: d.id, decision_id: o.decisionId,
      pickup: latlon(ride.pickup), dropoff: latlon(ride.dropoff),
      pickup_km: round(o.pickupKm, 2), pickup_min: round(pickupMin, 1),
      trip_km: ride.distance_km, trip_min: ride.duration_min,
      // earn is the driver's pay (share x fare, always positive); dispatch_value is the rule's
      // score, trip value minus the empty drive at the same rate (it can be negative)
      earn: ride.pay, fare: ride.fare, driver_share: DRIVER_SHARE,
      traffic_factor: round(this._cMult(), 2),
      expires_in_s: round(Math.max(0, (o.expiresAt - this.now()) / 1000), 1),
      dispatch_value: round(o.value, 2),
      deadhead_cost: round(FPK * o.pickupKm * this._cMult(), 2),
      trip_value: round(o.value + FPK * o.pickupKm * this._cMult(), 2),
    };
  }

  persona(id) {
    const d = this._driverOr404(Number(id));
    const pos = d.pos ? this._posOf(d) : { lat: ZONE_LIST[d.home].lat, lon: ZONE_LIST[d.home].lon, bearing: 0 };
    const hours = d.onlineSec / 3600;
    const ft = this.drivers.filter((x) => x.group === 0 && x.onlineSec >= 7200).map((x) => x.earned / (x.onlineSec / 3600));
    const pt = this.drivers.filter((x) => x.group === 1 && x.onlineSec >= 7200).map((x) => x.earned / (x.onlineSec / 3600));
    const all = this.drivers.filter((x) => x.onlineSec >= 7200).map((x) => x.earned / (x.onlineSec / 3600));
    const offer = d.offerId != null && this.offers.get(d.offerId) ? this._offerView(this.offers.get(d.offerId)) : null;
    const ride = d.rideId != null && this.rides.get(d.rideId) ? this.ride(d.rideId) : null;
    const g = GROUP_NAMES[d.group];
    const text = d.text ?? `${g.charAt(0).toUpperCase()}${g.slice(1)} driver, about ${Math.round(d.scheduled)} hours this week.`;
    return {
      id: d.id, name: d.name, persona: text, group: d.group, group_name: g,
      online: d.online, manual: d.manual > 0, status: d.status,
      lat: round5(pos.lat), lon: round5(pos.lon), bearing: round(pos.bearing, 1),
      car: { ...d.car },
      week: {
        hours: round(hours, 2), earnings: round(d.earned, 2), rate: round(d.earned / Math.max(hours, 0.5), 2),
        busy_share: round(d.busySec / Math.max(d.onlineSec, 1), 3), trips: d.trips, scheduled_hours: d.scheduled,
      },
      today: { hours: round(d.today.onlineSec / 3600, 2), earnings: round(d.today.earned, 2), trips: d.today.trips },
      fleet: { rate_avg: round(mean(all), 2), rate_ft: round(mean(ft), 2), rate_pt: round(mean(pt), 2) },
      offer, ride, recent: d.recent.map((x) => ({ ...x })), reposition: null,
    };
  }

  personas() { return this.personaIds.map((id) => this.persona(id)); }

  /**
   * GET /api/suggestions: the busiest destinations from the point's zone at this hour,
   * from the mock's own demand model (the server uses the city's trip data): background
   * requests per hour x the origin zone's share x the destination's share.
   */
  suggestions(lat, lon, limit = 4) {
    const at = { lat, lon };
    const o = serviceArea(lat, lon).zone;
    const perHour = this.opts.backgroundDemand
      ? PEAK_REQ_PER_MIN * DEMAND[hourOf(this.t)] * (this.opts.backgroundDrivers / 60) * 60 : 0;
    const oShare = ZONE_LIST[o].weight / ZONE_LIST.reduce((s, z) => s + z.weight, 0);
    const w = ZONE_LIST.map((z, i) => (i === o ? 0.05 : 1) * z.weight * Math.exp(-haversineKm(ZONE_LIST[o], z) / 7));
    const wSum = w.reduce((s, x) => s + x, 0);
    const order = ZONE_LIST.map((z, i) => [i, perHour * oShare * (w[i] / wSum)]).sort((a, b) => b[1] - a[1]);
    const out = [];
    const seen = new Set();
    for (const [d, rate] of order) {
      if (rate <= 0 || out.length >= limit) break;
      const pl = PLACE_LIST.find((p) => p.node_id === d && haversineKm(p, at) > 0.3);
      const z = ZONE_LIST[d];
      const pick = pl ? { name: pl.name, lat: pl.lat, lon: pl.lon, kind: pl.kind } : { name: z.name, ...z.centroid, kind: 'area' };
      if (!pl && haversineKm(pick, at) <= 0.3) continue;
      if (seen.has(pick.name)) continue;
      seen.add(pick.name);
      out.push({ name: pick.name, lat: round5(pick.lat), lon: round5(pick.lon), kind: pick.kind, zone: z.name, rides_per_hour: round(rate, 1) });
    }
    return out.filter((s) => s.rides_per_hour > 0);
  }

  /** GET /api/drivers: every driver, briefly (DriverSummary), in id order. */
  driverList() {
    return this.drivers.map((d) => {
      const h = d.onlineSec / 3600;
      const pos = d.pos ? this._posOf(d) : ZONE_LIST[d.home];
      return {
        id: d.id, name: d.name, group: d.group, group_name: GROUP_NAMES[d.group],
        status: d.status, online: d.status !== 'offline', manual: d.manual > 0, persona: d.persona != null,
        zone: ZONE_LIST[zoneOf(pos.lat, pos.lon)].name,
        hours_week: round(h, 2), pay_week: round(d.earned, 2), pay_rate: h >= 0.05 ? round(d.earned / h, 2) : null,
        trips: d.trips, car: d.car.car, rating: d.car.rating,
      };
    });
  }

  decision(id) {
    const d = this.decisions.get(Number(id));
    if (!d) throw Object.assign(new Error(`There is no decision ${id}.`), { status: 404 });
    return d;
  }

  session() {
    return {
      city: MOCK_CITY_META.id, city_name: MOCK_CITY_META.name,
      algorithm: this.algorithm, algorithm_name: ALGO_BY_ID[this.algorithm]?.name ?? this.algorithm,
      speed: this.speed, running: this.running, loading: false,
      t: round(this.t, 1), clock: this._clock(this.t), sim_iso: this._iso(this.t), currency: CUR,
      traffic: this.traffic, surge: this.surge, persona_ids: [...this.personaIds],
      demo_start_t: this.startT, n_drivers: this.drivers.length,
      dispatch_interval_s: DISPATCH_S, offer_timeout_s: OFFER_TIMEOUT_S,
      suggested_pickup: this.suggestedPickup(), driver_share: DRIVER_SHARE,
      timezone: this.window.timezone, local_start: this.window.local, data_window: [this.window.start, this.window.end],
      reposition: this.repositionInfo(),
    };
  }

  // ------------------------------------------------------------ repositioning
  // Demo mode has no learned model and moves no cars: the mode can be switched and
  // every shape is there, but repositioning itself runs only on the live server.
  repositionInfo() {
    return {
      mode: this.repoMode ?? 'off', trained: false, model: null,
      modes: REPOSITION_MODES.map((id) => ({ id, name: REPOSITION_MODE_NAMES[id], available: id === 'off' })),
    };
  }

  setReposition(mode) {
    if (!REPOSITION_MODES.includes(mode)) {
      throw Object.assign(new Error(`Unknown repositioning mode '${mode}'.`), { status: 400 });
    }
    if (mode !== 'off') {
      throw Object.assign(new Error('Demo mode has no trained repositioning model; start the FairFare server.'), { status: 400 });
    }
    this.repoMode = mode;
  }

  repositionStats() {
    return {
      mode: this.repoMode ?? 'off', moving: 0, started: 0, arrived: 0, interrupted: 0, cancelled: 0,
      decisions: 0, stays: 0, km: 0, minutes: 0, cost: 0, idle_share: null, idle_min_per_hour: null,
      coverage_requests: null, coverage_demand: null, avg_pickup_km: null,
    };
  }

  repositionView() {
    const info = this.repositionInfo();
    return { mode: info.mode, trained: false, model: null, stats: this.repositionStats(), decisions: [] };
  }

  /** "Fri 18:04": the simulated clock (the city's local weekday and time when the session began). */
  _clock(t) { return clockOf(t, this.window.day0); }

  /** The data's own date and time at `t` ("2024-03-01T18:04:00"). */
  _iso(t) { return new Date(this.window.startMs + t * 1000).toISOString().slice(0, 19); }

  tick() {
    const drivers = [];
    for (const d of this.drivers) {
      if (!d.online) continue;
      const p = this._posOf(d);
      drivers.push([d.id, round5(p.lat), round5(p.lon), DRIVER_CODE[d.status] ?? 1, round(p.bearing, 1), d.group, d.persona != null ? 1 : 0]);
    }
    const rides = [];
    for (const r of this.rides.values()) {
      if (!(r.status in RIDE_CODE)) continue;
      const drv = r.status === 'offered' ? this.offers.get(r.offerId)?.driverId ?? -1 : r.driverId ?? -1;
      rides.push([r.id, RIDE_CODE[r.status], round5(r.pickup.lat), round5(r.pickup.lon), round5(r.dropoff.lat), round5(r.dropoff.lon),
        r.status === 'searching' ? -1 : drv]);
    }
    return {
      type: 'tick', t: round(this.t, 1), clock: this._clock(this.t), speed: this.speed, running: this.running,
      algorithm: this.algorithm, drivers, rides, metrics: null, events: [], repositions: [],
    };
  }

  _rateStats() {
    const rated = this.drivers.filter((d) => d.onlineSec >= 7200);
    const rates = rated.map((d) => d.cum / (d.onlineSec / 3600));
    const m = mean(rates);
    let within = 0;
    let between = 0;
    const byGroup = [0, 1, 2].map((g) => rated.map((d, i) => (d.group === g ? rates[i] : null)).filter((x) => x != null));
    for (const xs of byGroup) {
      if (!xs.length) continue;
      const mg = mean(xs);
      const w = xs.length / Math.max(rates.length, 1);
      within += w * mean(xs.map((x) => (x - mg) ** 2));
      between += w * (mg - m) ** 2;
    }
    const ft = byGroup[0].length ? mean(byGroup[0]) : null;
    const pt = byGroup[1].length ? mean(byGroup[1]) : null;
    return { rated, rates, m, within, between, ft, pt, ratio: ft && pt ? pt / ft : null };
  }

  _historyPoint() {
    const s = this._rateStats();
    const total = this.drivers.reduce((a, d) => a + d.cum, 0);
    return [round(this.t, 1), s.ratio == null ? null : round(s.ratio, 4), round(s.between, 3), round(total, 2)];
  }

  /** Take-home pay per hour by group (drivers with 2 h or more; a ratio once each group has 3). */
  _payStats() {
    const rated = this.drivers.filter((d) => d.onlineSec >= 7200);
    const by = (g) => rated.filter((d) => d.group === g).map((d) => d.earned / (d.onlineSec / 3600));
    const ft = by(0);
    const pt = by(1);
    const mft = ft.length ? mean(ft) : null;
    const mpt = pt.length ? mean(pt) : null;
    const ratio = Math.min(ft.length, pt.length) >= 3 && mft ? mpt / mft : null;
    return {
      pay_ratio: ratio == null ? null : round(ratio, 4),
      pay_ft: mft == null ? null : round(mft, 2),
      pay_pt: mpt == null ? null : round(mpt, 2),
    };
  }

  metrics() {
    const s = this._rateStats();
    const util = s.rated.map((d) => d.busySec / Math.max(d.onlineSec, 1));
    const mu = mean(util);
    const online = this.drivers.filter((d) => d.online);
    const busy = online.filter((d) => d.status === 'to_pickup' || d.status === 'on_trip').length;
    const waiting = [...this.rides.values()].filter((r) => r.status === 'searching' || r.status === 'offered').length;
    return {
      rate_ratio: s.ratio == null ? null : round(s.ratio, 4),
      rate_ft: s.ft == null ? null : round(s.ft, 2),
      rate_pt: s.pt == null ? null : round(s.pt, 2),
      rate_var: round(s.within + s.between, 3),
      rate_within: round(s.within, 3),
      rate_between: round(s.between, 3),
      gini_rate: round(gini(s.rates), 4),
      util_var: round(mean(util.map((x) => (x - mu) ** 2)), 5),
      idle_now: online.filter((d) => d.status === 'idle').length,
      avg_wait_min: round(mean(this.waits.slice(-100)), 2),
      service_rate: round(this.served / Math.max(1, this.served + this.expired), 4),
      total_value: round(this.drivers.reduce((a, d) => a + d.cum, 0), 2),
      served: this.served,
      expired: this.expired,
      waiting,
      online: online.length,
      busy,
      scatter: this.drivers.filter((d) => d.onlineSec > 0)
        .map((d) => [round(d.onlineSec / 3600, 2), round(d.cum, 1), d.group, d.id]),
      history: this.history.map((h) => [...h]),
      ...this._payStats(),
      reposition: this.repositionStats(),
    };
  }

  drainEvents() {
    const out = this.events;
    this.events = [];
    return out;
  }

  drainRideUpdates() {
    const out = [];
    for (const id of this.rideUpdates) if (this.rides.has(id)) out.push(this.ride(id));
    this.rideUpdates.clear();
    return out;
  }

  activeManualRideIds() {
    return [...this.rides.values()].filter((r) => r.manual && ACTIVE.has(r.status)).map((r) => r.id);
  }

  // ------------------------------------------------------------ stories
  story(name) {
    const [R, S, M] = this.personaIds.map((id) => this.drivers[id]);
    for (const d of [R, S, M]) if (!d.online) this.setOnline(d.id, true);
    const posR = this._posOf(R);
    const posS = this._posOf(S);
    const posM = this._posOf(M);
    let pickup;
    let dropoff;
    let involved;
    let title;
    if (name === 'ramesh-or-suresh') {
      const [dd, hhmm] = this._clock(this.t).split(' ');
      title = `${DAYS_FULL[dd]} ${hhmm}: ${firstName(R.name)} or ${firstName(S.name)}?`;
      const mid = { lat: (posR.lat + posS.lat) / 2, lon: (posR.lon + posS.lon) / 2 };
      const place = PLACE_LIST.reduce((b, p) => (haversineKm(p, mid) < haversineKm(b, mid) ? p : b));
      pickup = { lat: place.lat, lon: place.lon, name: place.name };
      const far = PLACE_LIST.filter((p) => p.name !== place.name)
        .reduce((b, p) => (Math.abs(haversineKm(p, place) - 6) < Math.abs(haversineKm(b, place) - 6) ? p : b));
      dropoff = { lat: far.lat, lon: far.lon, name: far.name };
      involved = [R, S];
    } else if (name === 'rush-hour') {
      title = 'Rush hour: traffic 1.6×, demand +50%';
      this.traffic = 1.6;
      this.surge = 1.5;
      const west = PLACE_LIST.reduce((b, p) => (p.lon < b.lon ? p : b));
      const east = PLACE_LIST.reduce((b, p) => (p.lon > b.lon ? p : b));
      pickup = { lat: west.lat, lon: west.lon, name: west.name };
      dropoff = { lat: east.lat, lon: east.lon, name: east.name };
      involved = [R, S, M];
    } else if (name === 'mohan-waiting') {
      title = 'Mohan has been waiting';
      const z = ZONE_LIST[zoneOf(posM.lat, posM.lon)];
      pickup = { lat: posM.lat + 0.004, lon: posM.lon + 0.003, name: z.name };
      const busy = PLACE_LIST[0];
      dropoff = { lat: busy.lat, lon: busy.lon, name: busy.name };
      involved = [M, R];
    } else {
      throw Object.assign(new Error(`There is no story '${name}'.`), { status: 404 });
    }
    const ride = this._newRide({ pickup, dropoff, manual: false, rider_name: 'Story rider' });
    this.rides.set(ride.id, ride);
    this._event('requested', ride, null, `Story: a rider at ${ride.pickup.name} → ${ride.dropoff.name}`);
    const cands = this._candidates(ride, { include: involved.map((d) => d.id), maxKm: 12 });
    const k = this._decide(ride, cands, 'kang', 'ours').decision;
    const o = this._decide(ride, cands, 'ours', 'kang').decision;
    const info = (d) => {
      const h = d.onlineSec / 3600;
      return `${firstName(d.name)} has ${fmtHours(h)} online and ${fmtMoney(d.cum, CUR)} of trip value (${fmtRate(d.cum / Math.max(h, 0.5), CUR)})`;
    };
    const picks = `The old rule (equal weekly totals of value) sends ${firstName(k.chosen_name)}; FairFare (equal value per hour) sends ${firstName(o.chosen_name)}.`;
    let text;
    if (name === 'ramesh-or-suresh') {
      text = `${this._clock(this.t)}. A rider waits at ${pickup.name}. ${info(R)}; ${info(S)}. ${picks}`;
    } else if (name === 'rush-hour') {
      text = `Traffic is 1.6× slower and demand is 50% higher. A long trip across the city: ${pickup.name} to ${dropoff.name}, ${fmtKm(ride.distance_km)}. ${picks}`;
    } else {
      const idle = M.status === 'idle' ? Math.max(0, (this.t - M.idleSince) / 60) : 0;
      const first = idle >= 1
        ? `${firstName(M.name)} has waited ${Math.round(idle)} min without a trip near ${pickup.name}.`
        : `${firstName(M.name)} has just started a shift near ${pickup.name}, a quiet part of town.`;
      text = `${first} ${info(M)}. A rider appears nearby. ${picks}`;
    }
    const pk = Object.fromEntries(cands.map((c) => [c.d.id, c.pickupKm]));
    return {
      name, title, text, center: [round5(pickup.lat), round5(pickup.lon)], t: round(this.t, 1), clock: this._clock(this.t),
      drivers: involved.map((d) => ({
        id: d.id, name: d.name, group: d.group, hours: round(d.onlineSec / 3600, 2), earnings: round(d.cum, 2),
        rate: round(d.cum / Math.max(d.onlineSec / 3600, 0.5), 2), busy_share: round(d.busySec / Math.max(d.onlineSec, 1), 3),
        pickup_km: pk[d.id] != null ? round(pk[d.id], 2) : null,
      })),
      rider: { pickup: latlon(ride.pickup), dropoff: latlon(ride.dropoff) },
      decisions: { kang: k, ours: o },
      ride_id: ride.id,
    };
  }

  zoneName(i) { return ZONE_LIST[i]?.name; }
  ruleKind(id) { return ruleKind(id); }
}
