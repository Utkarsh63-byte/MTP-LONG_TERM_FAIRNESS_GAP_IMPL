// The fixed demo city used in mock mode: a Bengaluru-like layout with 30
// neighbourhood zones (Voronoi cells around real neighbourhood centres) and
// 15 well-known places. Everything else in mock mode is generated from it.

import { haversineKm, makeProjection, voronoiCells, ringCentroid, pointInRing, round5 } from './geo';

// Service area, as the server's geometry.ZoneIndex.locate (CONTRACTS 6.2 rule 14)
export const SNAP_KM = 1.5; // this close to a zone centre counts as inside the area
export const MAX_DROPOFF_OUT_KM = 30; // drop-offs may lie up to this far beyond the area

// name, lat, lon, demand weight (busier = higher), kind
const ZONES = [
  ['MG Road', 12.9756, 77.6067, 1.0, 'cbd'],
  ['Ulsoor', 12.981, 77.625, 0.86, 'mixed'],
  ['Koramangala', 12.9352, 77.6245, 0.84, 'nightlife'],
  ['Indiranagar', 12.9719, 77.6412, 0.8, 'nightlife'],
  ['Majestic', 12.9767, 77.5713, 0.78, 'transit'],
  ['Shivajinagar', 12.9857, 77.6057, 0.66, 'cbd'],
  ['Domlur', 12.961, 77.6387, 0.6, 'tech'],
  ['HSR Layout', 12.9116, 77.6474, 0.55, 'residential'],
  ['Bellandur', 12.926, 77.6762, 0.58, 'tech'],
  ['Marathahalli', 12.9569, 77.7011, 0.56, 'tech'],
  ['Jayanagar', 12.925, 77.5938, 0.5, 'residential'],
  ['BTM Layout', 12.9166, 77.6101, 0.48, 'residential'],
  ['Malleshwaram', 13.0031, 77.5643, 0.46, 'residential'],
  ['Hebbal', 13.0358, 77.597, 0.42, 'mixed'],
  ['Frazer Town', 12.997, 77.614, 0.4, 'residential'],
  ['Basavanagudi', 12.9406, 77.5738, 0.38, 'residential'],
  ['Silk Board', 12.9177, 77.6233, 0.4, 'mixed'],
  ['KR Puram', 13.0075, 77.6959, 0.36, 'transit'],
  ['Mahadevapura', 12.9886, 77.6953, 0.4, 'tech'],
  ['Kalyan Nagar', 13.0221, 77.6403, 0.34, 'nightlife'],
  ['Banaswadi', 13.0104, 77.6482, 0.3, 'residential'],
  ['JP Nagar', 12.9063, 77.5857, 0.32, 'residential'],
  ['Rajajinagar', 12.9915, 77.552, 0.3, 'residential'],
  ['Sadashivanagar', 13.0068, 77.5813, 0.26, 'residential'],
  ['RT Nagar', 13.0213, 77.5946, 0.26, 'residential'],
  ['Yeshwanthpur', 13.0285, 77.54, 0.28, 'transit'],
  ['Banashankari', 12.9255, 77.5468, 0.24, 'residential'],
  ['Bommanahalli', 12.9081, 77.6235, 0.26, 'residential'],
  ['Hennur', 13.035, 77.64, 0.2, 'residential'],
  ['Vijayanagar', 12.97, 77.535, 0.16, 'residential'],
];

// name, lat, lon, kind (the first is the busiest, used as the default pickup)
const PLACES = [
  ['UB City', 12.9716, 77.596, 'shopping'],
  ['Cubbon Park', 12.9763, 77.5929, 'park'],
  ['Vidhana Soudha', 12.9794, 77.5907, 'landmark'],
  ['M. Chinnaswamy Stadium', 12.9788, 77.5996, 'stadium'],
  ['Forum Mall', 12.9346, 77.6113, 'shopping'],
  ['Christ University', 12.9343, 77.606, 'university'],
  ['Embassy GolfLinks', 12.955, 77.641, 'business'],
  ['Manipal Hospital', 12.9583, 77.6487, 'hospital'],
  ['Phoenix Marketcity', 12.9975, 77.6965, 'shopping'],
  ['KSR Bengaluru City Station', 12.9784, 77.5694, 'station'],
  ['Lalbagh', 12.9507, 77.5848, 'park'],
  ['NIMHANS', 12.943, 77.596, 'hospital'],
  ['Bangalore Palace', 12.9988, 77.5921, 'landmark'],
  ['IISc', 13.0219, 77.5671, 'university'],
  ['Orion Mall', 13.011, 77.555, 'shopping'],
];

export const MOCK_CITY_META = {
  id: 'bengaluru',
  name: 'Bengaluru',
  country: 'India',
  kind: 'synthetic',
  description:
    'A small Bengaluru-like demo city simulated in your browser, so every screen works without the FairFare server.',
  currency: '₹',
  currency_code: 'INR',
  source: 'FairFare demo mode (simulated in the browser)',
  source_url: '',
  zoom: 11.9,
  grid_rotation_deg: 0,
  fare_per_km: 20,
  // drivers keep 80% of the fare, as in the server's Bengaluru tariff (CONTRACTS 6.2 rule 11)
  tariff: { base: 50, per_km: 15, per_min: 1, min_fare: 100, driver_share: 0.8 },
  limitations: [
    'Demo mode: the FairFare server is not running, so this city, its drivers and every number are simulated in your browser.',
    'Zones are Voronoi cells around 30 neighbourhood centres, not ward boundaries.',
    'Demand, traffic and fares follow simple models; dispatch scores imitate the real rules but are not the trained policies.',
  ],
};

function buildZones() {
  const lat0 = ZONES.reduce((s, z) => s + z[1], 0) / ZONES.length;
  const lon0 = ZONES.reduce((s, z) => s + z[2], 0) / ZONES.length;
  const proj = makeProjection(lat0, lon0);
  const pts = ZONES.map((z) => proj.toXY(z[1], z[2]));
  // convex boundary: an ellipse around the centres, about 2.5 km outside them
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
  const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
  const rx = (Math.max(...xs) - Math.min(...xs)) / 2 + 2.6;
  const ry = (Math.max(...ys) - Math.min(...ys)) / 2 + 2.6;
  const boundary = Array.from({ length: 40 }, (_, k) => {
    const a = (k / 40) * 2 * Math.PI;
    return [cx + rx * Math.cos(a), cy + ry * Math.sin(a)];
  });
  const cells = voronoiCells(pts, boundary);
  const zones = ZONES.map(([name, lat, lon, weight, kind], i) => {
    const ring = cells[i].map(([x, y]) => proj.toLatLon(x, y));
    const [ccx, ccy] = ringCentroid(cells[i]);
    return { node_id: i, name, lat, lon, weight, kind, ringXY: cells[i], ring, centroid: proj.toLatLon(ccx, ccy) };
  });
  return { zones, proj };
}

const built = buildZones();
export const ZONE_LIST = built.zones;
export const PROJ = built.proj;

/** The zone containing a point, or the nearest centre if it is outside every zone. */
export function zoneOf(lat, lon) {
  const [x, y] = PROJ.toXY(lat, lon);
  for (const z of ZONE_LIST) if (pointInRing(x, y, z.ringXY)) return z.node_id;
  let best = 0;
  let bd = Infinity;
  for (const z of ZONE_LIST) {
    const [zx, zy] = PROJ.toXY(z.lat, z.lon);
    const d = (zx - x) ** 2 + (zy - y) ** 2;
    if (d < bd) { bd = d; best = z.node_id; }
  }
  return best;
}

/**
 * {zone, outside_km} for a point: 0 km inside a zone polygon or within SNAP_KM of
 * a zone centre, else the straight line to the nearest zone centre (as the server).
 */
export function serviceArea(lat, lon) {
  const [x, y] = PROJ.toXY(lat, lon);
  const inside = ZONE_LIST.find((z) => pointInRing(x, y, z.ringXY));
  if (inside) return { zone: inside.node_id, outside_km: 0 };
  let best = ZONE_LIST[0];
  let bd = Infinity;
  for (const z of ZONE_LIST) {
    const d = haversineKm({ lat, lon }, z.centroid);
    if (d < bd) { bd = d; best = z; }
  }
  return { zone: best.node_id, outside_km: bd <= SNAP_KM ? 0 : bd };
}

/** A deterministic random point inside zone `i` (rejection sampling near its centre). */
export function randomPointInZone(i, rng, radiusKm = 0.9) {
  const z = ZONE_LIST[i];
  const [x0, y0] = PROJ.toXY(z.lat, z.lon);
  for (let k = 0; k < 20; k += 1) {
    const a = rng.uniform(0, 2 * Math.PI);
    const r = radiusKm * Math.sqrt(rng.next());
    const x = x0 + r * Math.cos(a);
    const y = y0 + r * Math.sin(a);
    if (pointInRing(x, y, z.ringXY)) return PROJ.toLatLon(x, y);
  }
  return { lat: z.lat, lon: z.lon };
}

export const PLACE_LIST = PLACES.map(([name, lat, lon, kind]) => ({
  name, lat, lon, node_id: zoneOf(lat, lon), kind,
}));

export function geoPayload() {
  const features = ZONE_LIST.map((z) => ({
    type: 'Feature',
    properties: { node_id: z.node_id, name: z.name },
    geometry: {
      type: 'Polygon',
      coordinates: [[...z.ring, z.ring[0]].map((p) => [round5(p.lon), round5(p.lat)])],
    },
  }));
  const all = ZONE_LIST.flatMap((z) => z.ring);
  const bbox = [
    round5(Math.min(...all.map((p) => p.lon))), round5(Math.min(...all.map((p) => p.lat))),
    round5(Math.max(...all.map((p) => p.lon))), round5(Math.max(...all.map((p) => p.lat))),
  ];
  return {
    city: MOCK_CITY_META.id,
    zones: { type: 'FeatureCollection', features },
    nodes: ZONE_LIST.map((z) => ({ node_id: z.node_id, name: z.name, lat: round5(z.lat), lon: round5(z.lon) })),
    places: PLACE_LIST.map((p) => ({ ...p })),
    center: cityCenter(),
    zoom: MOCK_CITY_META.zoom,
    bbox,
  };
}

export function cityCenter() {
  // demand-weighted centre of the zones
  let w = 0;
  let lat = 0;
  let lon = 0;
  for (const z of ZONE_LIST) { w += z.weight; lat += z.weight * z.lat; lon += z.weight * z.lon; }
  return [round5(lat / w), round5(lon / w)];
}

export const ZONE_BY_NAME = Object.fromEntries(ZONE_LIST.map((z) => [z.name, z.node_id]));
