// Plane geometry on a small city: a local km projection, convex clipping
// (for Voronoi zones), point in polygon, L-shaped street paths and positions
// along them. Points are {lat, lon}; GeoJSON coordinates are [lon, lat].

const RAD = Math.PI / 180;
export const KM_PER_DEG_LAT = 110.574;
export const kmPerDegLon = (lat) => 111.32 * Math.cos(lat * RAD);

export function haversineKm(a, b) {
  const dLat = (b.lat - a.lat) * RAD;
  const dLon = (b.lon - a.lon) * RAD;
  const s = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * RAD) * Math.cos(b.lat * RAD) * Math.sin(dLon / 2) ** 2;
  return 2 * 6371.0088 * Math.asin(Math.min(1, Math.sqrt(s)));
}

export function makeProjection(lat0, lon0) {
  const kx = kmPerDegLon(lat0);
  const ky = KM_PER_DEG_LAT;
  return {
    toXY: (lat, lon) => [(lon - lon0) * kx, (lat - lat0) * ky],
    toLatLon: (x, y) => ({ lat: lat0 + y / ky, lon: lon0 + x / kx }),
  };
}

/** Keep the part of a convex polygon (list of [x, y]) where nx*x + ny*y <= c. */
export function clipHalfPlane(poly, nx, ny, c) {
  const out = [];
  const n = poly.length;
  for (let i = 0; i < n; i += 1) {
    const p = poly[i];
    const q = poly[(i + 1) % n];
    const dp = nx * p[0] + ny * p[1] - c;
    const dq = nx * q[0] + ny * q[1] - c;
    if (dp <= 0) out.push(p);
    if ((dp < 0 && dq > 0) || (dp > 0 && dq < 0)) {
      const f = dp / (dp - dq);
      out.push([p[0] + f * (q[0] - p[0]), p[1] + f * (q[1] - p[1])]);
    }
  }
  return out;
}

/** Voronoi cells of `points` ([x, y]) inside a convex `boundary` polygon. */
export function voronoiCells(points, boundary) {
  return points.map((p, i) => {
    let cell = boundary.map((b) => [...b]);
    for (let j = 0; j < points.length && cell.length; j += 1) {
      if (j === i) continue;
      const q = points[j];
      const nx = q[0] - p[0];
      const ny = q[1] - p[1];
      const c = (q[0] * q[0] + q[1] * q[1] - p[0] * p[0] - p[1] * p[1]) / 2;
      cell = clipHalfPlane(cell, nx, ny, c);
    }
    return cell;
  });
}

export function pointInRing(x, y, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if ((yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

export function ringCentroid(ring) {
  let a = 0;
  let cx = 0;
  let cy = 0;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const f = ring[j][0] * ring[i][1] - ring[i][0] * ring[j][1];
    a += f;
    cx += (ring[j][0] + ring[i][0]) * f;
    cy += (ring[j][1] + ring[i][1]) * f;
  }
  if (Math.abs(a) < 1e-12) return ring[0];
  return [cx / (3 * a), cy / (3 * a)];
}

/** Compass bearing from a to b in degrees (0 = north, clockwise). */
export function bearingDeg(a, b) {
  const dx = (b.lon - a.lon) * kmPerDegLon((a.lat + b.lat) / 2);
  const dy = (b.lat - a.lat) * KM_PER_DEG_LAT;
  if (Math.abs(dx) < 1e-9 && Math.abs(dy) < 1e-9) return 0;
  return (Math.atan2(dx, dy) / RAD + 360) % 360;
}

/**
 * Two-leg street path from a to b on a grid rotated by `rotationDeg`.
 * `verticalFirst` picks which leg comes first. Very close points get a line.
 */
export function lPath(a, b, rotationDeg = 0, verticalFirst = false) {
  if (haversineKm(a, b) < 0.15) return [a, b];
  const lat0 = (a.lat + b.lat) / 2;
  const kx = kmPerDegLon(lat0);
  const dx = (b.lon - a.lon) * kx;
  const dy = (b.lat - a.lat) * KM_PER_DEG_LAT;
  const th = rotationDeg * RAD;
  // grid axes: u = (cos, sin), v = (-sin, cos)
  const u = dx * Math.cos(th) + dy * Math.sin(th);
  const v = -dx * Math.sin(th) + dy * Math.cos(th);
  const leg = verticalFirst ? [-v * Math.sin(th), v * Math.cos(th)] : [u * Math.cos(th), u * Math.sin(th)];
  const corner = { lat: a.lat + leg[1] / KM_PER_DEG_LAT, lon: a.lon + leg[0] / kx };
  return [a, corner, b];
}

export function pathLengthKm(pts) {
  let s = 0;
  for (let i = 1; i < pts.length; i += 1) s += haversineKm(pts[i - 1], pts[i]);
  return s;
}

/** Position and bearing at fraction f (0..1) of the path length. */
export function pointAlong(pts, f) {
  if (!pts || !pts.length) return null;
  if (pts.length === 1) return { lat: pts[0].lat, lon: pts[0].lon, bearing: 0 };
  const total = pathLengthKm(pts);
  let target = Math.min(1, Math.max(0, f)) * total;
  for (let i = 1; i < pts.length; i += 1) {
    const seg = haversineKm(pts[i - 1], pts[i]);
    if (target <= seg || i === pts.length - 1) {
      const g = seg > 0 ? Math.min(1, target / seg) : 1;
      const a = pts[i - 1];
      const b = pts[i];
      return { lat: a.lat + (b.lat - a.lat) * g, lon: a.lon + (b.lon - a.lon) * g, bearing: bearingDeg(a, b) };
    }
    target -= seg;
  }
  const last = pts[pts.length - 1];
  return { lat: last.lat, lon: last.lon, bearing: 0 };
}

export const round5 = (x) => Math.round(x * 1e5) / 1e5;
export const toLonLat = (p) => [round5(p.lon), round5(p.lat)];
