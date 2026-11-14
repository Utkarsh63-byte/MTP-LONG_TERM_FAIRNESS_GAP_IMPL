// Pure Rider-tab rules, kept apart from the page so they are easy to test.

import { haversineKm } from '../../api/geo';
import { SPOTLIGHT_FALLBACK_S, TICK_DRIVER } from '../../api/contract';
import { fmtKm } from '../../lib/format';

export const SPOTLIGHT_WINDOW_S = SPOTLIGHT_FALLBACK_S;

/**
 * The field a tap on the map sets: the drop-off by default, the pickup only
 * while the rider is editing it (search phase). Null when taps do nothing.
 */
export function mapTapField(phase, field) {
  if (phase === 'search') return field === 'pickup' ? 'pickup' : 'dropoff';
  if (phase === 'home' || phase === 'quote') return 'dropoff';
  return null;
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
  return `Demo drivers nearby: ${list.map((d) => `${d.name}${nb}${fmtKm(d.km).replace(' ', nb)}`).join(' · ')}`;
}

/** "Ramesh, Suresh and Mohan". */
export function joinNames(names) {
  if (names.length <= 1) return names[0] ?? '';
  return `${names.slice(0, -1).join(', ')} and ${names[names.length - 1]}`;
}

/** Searching with the spotlight on: who the ride is offered to, by how long it has waited. */
export function offeringLine(names, waitedS) {
  if (!names?.length) return null;
  if (waitedS >= SPOTLIGHT_WINDOW_S) return 'Offering your ride to every driver nearby';
  return `Offering your ride to ${joinNames(names)}`;
}
