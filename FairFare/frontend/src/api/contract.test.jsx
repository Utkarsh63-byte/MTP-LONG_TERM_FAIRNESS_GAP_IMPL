import { describe, expect, test } from 'vitest';
import * as contract from './contract';
import server from '../test/fixtures/server_keys.json';

const { CONTROL_ACTIONS, SHAPES, STORIES } = contract;
const sorted = (a) => [...a].sort();

// The keys docs/CONTRACTS.md section 7 holds for place search, pay vs value, the
// nine rules and (user test 3) the local-time start without demo switches.
describe('contract key lists', () => {
  test('Session: the suggested pickup, the pay share and the local time the session started at', () => {
    expect(SHAPES.Session).toEqual(expect.arrayContaining(['suggested_pickup', 'driver_share',
      'timezone', 'local_start', 'data_window']));
    for (const gone of ['spotlight', 'guarantee', 'focus_ids']) expect(SHAPES.Session).not.toContain(gone);
    expect(SHAPES.Session).toContain('reposition');
    expect(SHAPES.Session).toHaveLength(24);
  });

  test('Ride says how far outside the area it ends, and no longer who it waits for', () => {
    expect(SHAPES.Ride).toContain('dropoff_outside_km');
    expect(SHAPES.Ride).not.toContain('searching_among');
    expect(SHAPES.Ride).toHaveLength(19);
  });

  test('Decision has no demo-focus flag', () => {
    expect(SHAPES.Decision).not.toContain('spotlight');
    expect(SHAPES.Decision).toHaveLength(11);
  });

  test('Algorithm says what the rule calls fair and how it matches', () => {
    expect(SHAPES.Algorithm).toEqual(['id', 'name', 'family', 'short', 'gaps', 'model', 'trained', 'available',
      'fair_means', 'matching']);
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

  test('control actions have no demo switches, and the stories', () => {
    expect(CONTROL_ACTIONS).toEqual(['play', 'pause', 'speed', 'algorithm', 'traffic', 'surge', 'reposition']);
    expect(contract.SPOTLIGHT_FALLBACK_S).toBeUndefined();
    expect(STORIES).toEqual(['ramesh-or-suresh', 'rush-hour', 'mohan-waiting']);
  });
});

// src/test/fixtures/server_keys.json holds the key sets the backend itself tests
// (written by scripts/server_keys.py from backend/tests/test_live.py, test_api.py,
// fairfare/geocode.py, fairfare/api/app.py and a live /api/suggestions answer), so
// the lists here cannot drift from the server.
describe('contract key lists match the server', () => {
  for (const [name, keys] of Object.entries(server.shapes)) {
    test(name, () => {
      expect(SHAPES[name], `${name} is missing from SHAPES`).toBeTruthy();
      expect(sorted(SHAPES[name])).toEqual(sorted(keys));
    });
  }
});
