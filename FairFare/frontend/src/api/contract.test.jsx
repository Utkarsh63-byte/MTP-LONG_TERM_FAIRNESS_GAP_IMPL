import { describe, expect, test } from 'vitest';
import { CONTROL_ACTIONS, SHAPES, SPOTLIGHT_FALLBACK_S } from './contract';
import server from '../test/fixtures/server_keys.json';

const sorted = (a) => [...a].sort();

// The keys docs/CONTRACTS.md section 7 added for demo focus, place search and pay vs value.
describe('contract key lists', () => {
  test('Session carries demo focus, the suggested pickup, the service guarantee and the pay share', () => {
    expect(SHAPES.Session).toEqual(expect.arrayContaining(['spotlight', 'suggested_pickup', 'guarantee', 'focus_ids', 'driver_share']));
    expect(SHAPES.Session).toHaveLength(23);
  });

  test('Ride says who a searching ride waits for and how far outside the area it ends', () => {
    expect(SHAPES.Ride).toEqual(expect.arrayContaining(['searching_among', 'dropoff_outside_km']));
    expect(SHAPES.Ride).toHaveLength(20);
  });

  test('Decision says when only the demo-focus drivers competed', () => {
    expect(SHAPES.Decision).toContain('spotlight');
    expect(SHAPES.Decision).toHaveLength(12);
  });

  test('Search and SearchResult (where a result can be a pickup or a drop-off)', () => {
    expect(SHAPES.Search).toEqual(['query', 'city', 'results', 'online']);
    expect(SHAPES.SearchResult).toEqual(['name', 'label', 'lat', 'lon', 'kind', 'source', 'node_id', 'zone', 'in_area',
      'outside_km', 'can_pickup', 'can_dropoff']);
  });

  test('pay next to value: Offer, Quote, Candidate, Metrics, results and compare frames', () => {
    expect(SHAPES.Offer).toEqual(expect.arrayContaining(['earn', 'fare', 'driver_share', 'dispatch_value', 'trip_value', 'deadhead_cost']));
    expect(SHAPES.Quote).toEqual(expect.arrayContaining(['dropoff_outside_km', 'driver_pay', 'driver_share']));
    expect(SHAPES.Candidate).toEqual(expect.arrayContaining(['rate', 'pay_rate']));
    expect(SHAPES.Metrics).toEqual(expect.arrayContaining(['rate_ratio', 'pay_ratio', 'pay_ft', 'pay_pt']));
    expect(SHAPES.ResultRow).toEqual(expect.arrayContaining(['pay_ratio', 'pay_ft', 'pay_pt', 'pay_total']));
    expect(SHAPES.CompareFramePart).toContain('pay_ratio');
  });

  test('every driver and the popular destinations', () => {
    expect(SHAPES.DriverSummary).toEqual(['id', 'name', 'group', 'group_name', 'status', 'online', 'manual', 'persona',
      'zone', 'hours_week', 'pay_week', 'pay_rate', 'trips', 'car', 'rating']);
    expect(SHAPES.Suggestion).toEqual(['name', 'lat', 'lon', 'kind', 'zone', 'rides_per_hour']);
  });

  test('control actions and the demo-focus window', () => {
    expect(CONTROL_ACTIONS).toEqual(['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'spotlight', 'guarantee']);
    expect(SPOTLIGHT_FALLBACK_S).toBe(60);
  });
});

// src/test/fixtures/server_keys.json holds the key sets the backend itself tests
// (backend/tests/test_live.py, fairfare/geocode.py, fairfare/api/app.py) and one live
// /api/suggestions answer, so the lists here cannot drift from the server.
describe('contract key lists match the server', () => {
  for (const [name, keys] of Object.entries(server.shapes)) {
    test(name, () => {
      expect(SHAPES[name], `${name} is missing from SHAPES`).toBeTruthy();
      expect(sorted(SHAPES[name])).toEqual(sorted(keys));
    });
  }
});
