// Car motion between ticks. Ticks arrive about 5 times a second; each car
// glides from where it is drawn now to its newest position over one measured
// tick interval, so motion is continuous (about one tick behind the server).

const SNAP_KM = 3; // jumps longer than this (shift start, reset) snap

export function lerpAngle(a, b, f) {
  const d = ((((b - a) % 360) + 540) % 360) - 180;
  return (a + d * f + 360) % 360;
}

function km(lat1, lon1, lat2, lon2) {
  const dy = (lat2 - lat1) * 110.57;
  const dx = (lon2 - lon1) * 111.32 * Math.cos(((lat1 + lat2) / 2) * (Math.PI / 180));
  return Math.hypot(dx, dy);
}

/**
 * rows: tick `drivers` entries `[id, lat, lon, status, bearing, group, persona]`.
 * push(rows, now) at every tick, sample(now) every animation frame.
 */
export function createMotion({ minMs = 60, maxMs = 1000, defaultMs = 200 } = {}) {
  const cars = new Map(); // id -> {from, to, t0, dur, ...fields}
  let lastPush = null;
  let interval = defaultMs;

  function position(c, now) {
    const f = c.dur > 0 ? Math.min(1, Math.max(0, (now - c.t0) / c.dur)) : 1;
    return {
      lat: c.from.lat + (c.to.lat - c.from.lat) * f,
      lon: c.from.lon + (c.to.lon - c.from.lon) * f,
      bearing: lerpAngle(c.from.bearing, c.to.bearing, f),
    };
  }

  function push(rows, now) {
    if (lastPush != null) {
      const dt = now - lastPush;
      if (dt > 0) interval = Math.min(maxMs, Math.max(minMs, interval * 0.6 + dt * 0.4));
    }
    lastPush = now;
    const seen = new Set();
    for (const r of rows || []) {
      const [id, lat, lon, status, bearing, group, persona] = r;
      seen.add(id);
      const to = { lat, lon, bearing: bearing ?? 0 };
      const c = cars.get(id);
      if (!c) {
        cars.set(id, { id, from: to, to, t0: now, dur: 0, status, group, persona });
        continue;
      }
      const cur = position(c, now);
      const jump = km(cur.lat, cur.lon, lat, lon) > SNAP_KM;
      c.from = jump ? to : cur;
      c.to = to;
      c.t0 = now;
      c.dur = jump ? 0 : interval;
      c.status = status;
      c.group = group;
      c.persona = persona;
    }
    for (const id of [...cars.keys()]) if (!seen.has(id)) cars.delete(id);
  }

  function shape(c, now) {
    const p = position(c, now);
    return { id: c.id, lat: p.lat, lon: p.lon, bearing: p.bearing, status: c.status, group: c.group, persona: c.persona };
  }

  function sample(now) {
    const out = [];
    for (const c of cars.values()) out.push(shape(c, now));
    return out;
  }

  function get(id, now) {
    const c = cars.get(id);
    return c ? shape(c, now) : null;
  }

  return { push, sample, get, size: () => cars.size, clear: () => cars.clear() };
}
