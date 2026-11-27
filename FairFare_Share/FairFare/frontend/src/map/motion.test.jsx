import { describe, expect, test } from 'vitest';
import { createMotion, lerpAngle } from './motion';

// tick driver rows: [id, lat, lon, status, bearing, group, persona]
const row = (id, lat, lon, bearing = 0, status = 1) => [id, lat, lon, status, bearing, 0, 0];

describe('lerpAngle', () => {
  test('takes the short way round', () => {
    expect(lerpAngle(350, 10, 0.5)).toBeCloseTo(0, 6);
    expect(lerpAngle(10, 350, 0.5)).toBeCloseTo(0, 6);
    expect(lerpAngle(0, 90, 0.5)).toBeCloseTo(45, 6);
    expect(lerpAngle(90, 270, 0)).toBeCloseTo(90, 6);
  });
});

describe('createMotion', () => {
  test('a new car appears where it is', () => {
    const m = createMotion();
    m.push([row(1, 12.9, 77.6)], 1000);
    const [c] = m.sample(1000);
    expect(c.id).toBe(1);
    expect(c.lat).toBeCloseTo(12.9, 9);
    expect(c.lon).toBeCloseTo(77.6, 9);
    expect(c.status).toBe(1);
  });

  test('glides between ticks over the measured interval', () => {
    const m = createMotion();
    m.push([row(1, 12.9, 77.6)], 1000);
    m.push([row(1, 12.91, 77.61, 40, 3)], 1200);
    const mid = m.sample(1300); // half of the 200 ms interval
    expect(mid[0].lat).toBeCloseTo(12.905, 6);
    expect(mid[0].lon).toBeCloseTo(77.605, 6);
    expect(mid[0].status).toBe(3);
    const end = m.sample(1400);
    expect(end[0].lat).toBeCloseTo(12.91, 9);
    const later = m.sample(5000); // never overshoots
    expect(later[0].lat).toBeCloseTo(12.91, 9);
  });

  test('a new tick mid-glide starts from where the car is drawn', () => {
    const m = createMotion();
    m.push([row(1, 0, 0)], 0);
    m.push([row(1, 0, 0.01)], 200);
    // at 300 the car is drawn at lon 0.005; a new tick then re-targets
    m.push([row(1, 0, 0.02)], 300);
    const s = m.sample(300);
    expect(s[0].lon).toBeCloseTo(0.005, 6);
  });

  test('cars missing from a tick are removed', () => {
    const m = createMotion();
    m.push([row(1, 0, 0), row(2, 0, 0)], 0);
    m.push([row(2, 0, 0)], 200);
    expect(m.sample(200).map((c) => c.id)).toEqual([2]);
  });

  test('big jumps snap instead of gliding across the city', () => {
    const m = createMotion();
    m.push([row(1, 12.9, 77.6)], 0);
    m.push([row(1, 13.0, 77.7)], 200); // more than 10 km away
    expect(m.sample(250)[0].lat).toBeCloseTo(13.0, 9);
  });

  test('keeps the extra fields of the row', () => {
    const m = createMotion();
    m.push([[7, 1, 2, 4, 90, 2, 1]], 0);
    const [c] = m.sample(0);
    expect(c).toMatchObject({ id: 7, status: 4, bearing: 90, group: 2, persona: 1 });
  });

  test('get returns one car', () => {
    const m = createMotion();
    m.push([row(3, 1, 2)], 0);
    expect(m.get(3, 0).lat).toBe(1);
    expect(m.get(99, 0)).toBeNull();
  });
});
