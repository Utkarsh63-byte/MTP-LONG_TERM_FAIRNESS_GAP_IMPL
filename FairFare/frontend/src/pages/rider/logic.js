// Pure Rider-tab rules, kept apart from the page so they are easy to test.

import { haversineKm } from '../../api/geo';
import { TICK_DRIVER } from '../../api/contract';
import { fmtKmLong } from '../../lib/format';

/** Rules that balance pay per hour between drivers (FairFare, FairFare + riders, optimal matching). */
const HOURS_FAIR = new Set(['ours', 'ours_riders', 'ours_hungarian']);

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

/** Straight-line radius of the home sheet's "free drivers nearby" line, in km. */
export const NEARBY_KM = 2;
const FREE = 1; // TICK_DRIVER_STATUS: idle

/**
 * How many free drivers (any driver, not only the demo ones) are within `km` of the
 * pickup in a straight line, from the tick's driver rows. Null while unknown.
 */
export function freeDriversNear(tickDrivers, pickup, km = NEARBY_KM) {
  if (!tickDrivers || !pickup) return null;
  let n = 0;
  for (const r of tickDrivers) {
    if (r[TICK_DRIVER.status] !== FREE) continue;
    if (haversineKm(pickup, { lat: r[TICK_DRIVER.lat], lon: r[TICK_DRIVER.lon] }) <= km) n += 1;
  }
  return n;
}

/** "3 free drivers within 2 km", as ride apps show the cars around you. */
export function nearbyLine(n, km = NEARBY_KM) {
  if (n == null) return null;
  if (n === 0) return `No free driver within ${km} km right now`;
  return `${n} free ${n === 1 ? 'driver' : 'drivers'} within ${km} km`;
}

/** "Ramesh, Suresh and Mohan". */
export function joinNames(names) {
  if (names.length <= 1) return names[0] ?? '';
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

/** The rule as riders read it: "FairFare" / "FairFare + riders" for the thesis rules, else its full name. */
export function ruleName(session) {
  if (!session || session.algorithm === 'ours') return 'FairFare';
  if (session.algorithm === 'ours_riders') return 'FairFare + riders';
  return session.algorithm_name || session.algorithm || 'FairFare';
}

/** What happens to a searching ride: every free driver nearby competes, and the rule chooses. */
export function searchingLine(ride, session) {
  const rule = ruleName(session);
  if (HOURS_FAIR.has(session?.algorithm ?? 'ours')) return `${rule} is choosing the driver nearby who keeps pay per hour fair`;
  return `${rule} is choosing a driver nearby`;
}
