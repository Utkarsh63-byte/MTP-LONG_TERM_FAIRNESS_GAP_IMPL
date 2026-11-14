// Pure Rider-tab rules, kept apart from the page so they are easy to test.

import { haversineKm } from '../../api/geo';
import { TICK_DRIVER } from '../../api/contract';
import { fmtKm, fmtKmLong, shortName } from '../../lib/format';

/** Rules that balance pay per hour between drivers (FairFare and its optimal-matching variant). */
const HOURS_FAIR = new Set(['ours', 'ours_hungarian']);

/**
 * The field a tap on the map sets: the drop-off by default, the pickup only
 * while the rider is editing it (search phase). Null when taps do nothing.
 */
export function mapTapField(phase, field) {
  if (phase === 'search') return field === 'pickup' ? 'pickup' : 'dropoff';
  if (phase === 'home' || phase === 'quote') return 'dropoff';
  return null;
}

/**
 * Whether a tapped spot (the /api/reverse answer) can be the pickup or the drop-off:
 * {ok: true}, or {ok: false, text} with the reason. Pickups only inside the service
 * area, drop-offs also outside it up to the server's limit (`can_dropoff`). An older
 * server without these fields allows the area only.
 */
export function tapVerdict(r, field, cityName) {
  if (!r) return { ok: true };
  const city = cityName || 'the city';
  const inArea = r.in_area !== false;
  const km = Number.isFinite(r.outside_km) && r.outside_km > 0 ? fmtKmLong(r.outside_km) : null;
  const can = (k) => (typeof r[k] === 'boolean' ? r[k] : inArea);
  if (field === 'pickup') {
    if (can('can_pickup')) return { ok: true };
    return { ok: false, text: `Pickups only inside FairFare's ${city} area${km ? `: that spot is ${km} outside it` : ''}` };
  }
  if (can('can_dropoff')) return { ok: true };
  return { ok: false, text: km ? `Too far: that spot is ${km} outside FairFare's ${city} area` : `That spot is outside FairFare's ${city} area` };
}

/** "about 23 rides an hour" for a Suggestion's rides_per_hour. */
export function ridesPerHourText(x) {
  if (!Number.isFinite(x)) return null;
  const n = Math.round(x);
  if (n < 1) return 'less than 1 ride an hour';
  return `about ${n} ${n === 1 ? 'ride' : 'rides'} an hour`;
}

/** The Rider's default pickup: the session's suggested pickup, else the city's first place. */
export function defaultPickup(suggested, places) {
  if (suggested && Number.isFinite(suggested.lat) && Number.isFinite(suggested.lon)) {
    return { lat: suggested.lat, lon: suggested.lon, name: suggested.name ?? 'Pickup' };
  }
  const p = places?.[0];
  return p ? { lat: p.lat, lon: p.lon, name: p.name } : null;
}

/**
 * Online demo drivers and their straight-line distance to `pickup`, from the
 * tick's driver rows, in persona order. `names` is [[id, first name], ...].
 * Null while something is unknown (no tick, no pickup, names not loaded).
 */
export function demoDriversNearby(tickDrivers, names, pickup) {
  if (!tickDrivers || !pickup || !names?.length) return null;
  const rows = new Map();
  for (const r of tickDrivers) rows.set(r[TICK_DRIVER.id], r);
  const out = [];
  for (const [id, name] of names) {
    const r = rows.get(id);
    if (!r) continue; // offline drivers are not in the tick
    out.push({ id, name, km: haversineKm(pickup, { lat: r[TICK_DRIVER.lat], lon: r[TICK_DRIVER.lon] }) });
  }
  return out;
}

/**
 * "Demo drivers nearby: Ramesh 0.8 km · Suresh 1.4 km · Mohan 2.1 km". Each name
 * and its distance are joined by no-break spaces so a narrow sheet wraps between drivers.
 */
export function demoDriversLine(list) {
  if (!list) return null;
  if (!list.length) return 'The demo drivers are offline';
  const nb = '\u00a0';
  return `Demo drivers from your pickup (straight line): ${list.map((d) => `${d.name}${nb}${fmtKm(d.km).replace(' ', nb)}`).join(' · ')}`;
}

/** "Ramesh, Suresh and Mohan". */
export function joinNames(names) {
  if (names.length <= 1) return names[0] ?? '';
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

/** The rule as riders read it: "FairFare" for the thesis rule, else the rule's full name. */
export function ruleName(session) {
  if (!session || session.algorithm === 'ours') return 'FairFare';
  return session.algorithm_name || session.algorithm || 'FairFare';
}

/**
 * What happens to a searching ride. `ride.searching_among` (from the server) names
 * the demo-focus drivers who can reach it; null means every driver nearby competes.
 */
export function searchingLine(ride, session) {
  const rule = ruleName(session);
  const among = Array.isArray(ride?.searching_among) ? ride.searching_among.filter(Boolean) : [];
  const focus = '(demo focus: the drivers you can watch)';
  if (among.length === 1) return `${rule} is offering your ride to ${shortName(among[0])} first ${focus}`;
  if (among.length > 1) return `${rule} is choosing between ${joinNames(among.map(shortName))} ${focus}`;
  if (HOURS_FAIR.has(session?.algorithm ?? 'ours')) return `${rule} is choosing the driver nearby who keeps pay per hour fair`;
  return `${rule} is choosing a driver nearby`;
}
