// Mock-mode place search and reverse geocoding (CONTRACTS 7 Search), shaped
// like the server's fairfare.geocode: the city's places and zone names first,
// then a few fake OpenStreetMap hits. Places outside the demo city come back
// with in_area false, as the real search does.

import { haversineKm } from './geo';
import { MAX_DROPOFF_OUT_KM, MOCK_CITY_META, PLACE_LIST, ZONE_LIST, serviceArea } from './mockCity';

const MIN_QUERY = 2; // shorter queries are answered from local places only
const DUP_KM = 0.15;

// name, label, lat, lon, kind: stand-ins for Photon answers
const OSM = [
  ['Toit Brewpub', '100 Feet Road, Indiranagar, Bengaluru', 12.9791, 77.6408, 'place'],
  ['Indiranagar Metro Station', 'Chinmaya Mission Hospital Road, Indiranagar, Bengaluru', 12.9784, 77.6386, 'station'],
  ['Commercial Street', 'Tasker Town, Shivajinagar, Bengaluru', 12.9822, 77.6083, 'shopping'],
  ['Brigade Road', 'Ashok Nagar, Bengaluru', 12.9719, 77.607, 'shopping'],
  ['Church Street Social', 'Church Street, Ashok Nagar, Bengaluru', 12.9755, 77.603, 'place'],
  ['Forum Rex Walk', 'Brigade Road, Ashok Nagar, Bengaluru', 12.9728, 77.6067, 'shopping'],
  ["St. John's Medical College Hospital", 'Sarjapur Road, Koramangala, Bengaluru', 12.9298, 77.6197, 'hospital'],
  ['Bangalore Turf Club', 'Race Course Road, Gandhi Nagar, Bengaluru', 12.985, 77.585, 'landmark'],
  ['Mantri Square Mall', 'Sampige Road, Malleshwaram, Bengaluru', 12.9917, 77.5707, 'shopping'],
  ['Koramangala Indoor Stadium', '8th Block, Koramangala, Bengaluru', 12.9389, 77.626, 'stadium'],
  ['Kempegowda International Airport', 'Devanahalli, Bengaluru', 13.1986, 77.7066, 'airport'],
  ['Electronic City', 'Hosur Road, Bengaluru', 12.8452, 77.6602, 'business'],
  ['Mysore Palace', 'Sayyaji Rao Road, Mysuru, Karnataka', 12.3052, 76.6552, 'landmark'],
  ['Nandi Hills', 'Chikkaballapur, Karnataka', 13.3702, 77.6835, 'park'],
].map(([name, label, lat, lon, kind]) => ({ name, label, lat, lon, kind }));

const round6 = (x) => Math.round(x * 1e6) / 1e6;

/**
 * Where a point is in the service area: {node_id, zone, in_area, outside_km,
 * can_pickup, can_dropoff}. Pickups only inside, drop-offs up to 30 km outside.
 */
export function locate(lat, lon) {
  const { zone, outside_km: out } = serviceArea(lat, lon);
  const inside = out === 0;
  return {
    node_id: inside ? zone : null, zone: inside ? ZONE_LIST[zone].name : null, in_area: inside,
    outside_km: Math.round(out * 10) / 10, can_pickup: inside, can_dropoff: out <= MAX_DROPOFF_OUT_KM,
  };
}

function nearestZone(lat, lon) {
  return ZONE_LIST.reduce((b, z) => (haversineKm({ lat, lon }, z) < haversineKm({ lat, lon }, b) ? z : b));
}

function result(name, lat, lon, kind, source, label = '') {
  const where = locate(lat, lon);
  return {
    name, label: label || where.zone || '', lat: round6(lat), lon: round6(lon), kind, source,
    node_id: where.node_id, zone: where.zone, in_area: where.in_area,
    outside_km: where.outside_km, can_pickup: where.can_pickup, can_dropoff: where.can_dropoff,
  };
}

/** 0 starts with, 1 a word starts with, 2 contains, null no match (as the server ranks). */
export function matchRank(name, q) {
  const n = name.toLowerCase();
  if (n.startsWith(q)) return 0;
  if (n.replace(/,/g, ' ').split(/\s+/).some((w) => w.startsWith(q))) return 1;
  if (n.includes(q)) return 2;
  return null;
}

function local(q, limit) {
  if (!q) return PLACE_LIST.slice(0, limit).map((p) => result(p.name, p.lat, p.lon, p.kind, 'place'));
  const ranked = [];
  PLACE_LIST.forEach((p, i) => {
    const r = matchRank(p.name, q);
    if (r != null) ranked.push([r, 0, i, result(p.name, p.lat, p.lon, p.kind, 'place')]);
  });
  const taken = new Set(PLACE_LIST.map((p) => p.name.toLowerCase()));
  ZONE_LIST.forEach((z, i) => {
    const r = matchRank(z.name, q);
    if (r != null && !taken.has(z.name.toLowerCase())) ranked.push([r, 1, i, result(z.name, z.lat, z.lon, 'area', 'zone')]);
  });
  ranked.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
  return ranked.slice(0, limit).map((t) => t[3]);
}

function osm(q, limit) {
  const ranked = [];
  OSM.forEach((p, i) => {
    const byName = matchRank(p.name, q);
    const r = byName ?? (p.label.toLowerCase().includes(q) ? 3 : null);
    if (r != null) ranked.push([r, i, result(p.name, p.lat, p.lon, p.kind, 'osm', p.label)]);
  });
  ranked.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
  return ranked.slice(0, limit).map((t) => t[2]);
}

/** The Search payload for a query (`online` false: OpenStreetMap is unreachable). */
export function searchPayload(query, limit = 8, { online = true } = {}) {
  const raw = String(query ?? '');
  const q = raw.toLowerCase().split(/\s+/).filter(Boolean).join(' ');
  const lim = Math.max(1, Math.min(Math.floor(Number(limit) || 8), 20));
  const near = local(q, q ? Math.min(lim, 5) : lim);
  const results = [...near];
  if (online && q.length >= MIN_QUERY) {
    for (const r of osm(q, lim)) {
      const n = r.name.toLowerCase();
      const dup = results.some((x) => x.name.toLowerCase() === n && haversineKm(x, r) < DUP_KM);
      const sameLocal = PLACE_LIST.some((p) => p.name.toLowerCase() === n);
      if (!dup && !sameLocal) results.push(r);
    }
  }
  // like the server: exact names first, then names that start with the query; inside the area,
  // then possible drop-offs, then places too far away; otherwise in the order found
  const rank = (r) => {
    const n = r.name.toLowerCase();
    return [n === q ? 0 : n.startsWith(q) ? 1 : 2, r.in_area ? 0 : r.can_dropoff ? 1 : 2];
  };
  const ranked = results.map((r, k) => [rank(r), k, r])
    .sort((a, b) => a[0][0] - b[0][0] || a[0][1] - b[0][1] || a[1] - b[1])
    .map((t) => t[2]);
  return { query: raw, city: MOCK_CITY_META.id, results: ranked.slice(0, lim + near.length), online };
}

/** Name a tapped point: a fake OSM feature or a city place close by, else "Near <zone>". */
export function reversePayload(lat, lon) {
  const at = { lat, lon };
  const feature = OSM.find((p) => haversineKm(p, at) < 0.2);
  if (feature) return result(feature.name, lat, lon, feature.kind, 'osm', feature.label);
  const place = PLACE_LIST.reduce((b, p) => (b == null || haversineKm(p, at) < haversineKm(b, at) ? p : b), null);
  if (place && haversineKm(place, at) < 0.3) return result(place.name, lat, lon, place.kind, 'place');
  const where = locate(lat, lon);
  const name = where.zone ?? nearestZone(lat, lon).name;
  return result(`Near ${name}`, lat, lon, 'area', 'zone');
}
