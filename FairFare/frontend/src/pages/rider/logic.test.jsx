import { describe, expect, test } from 'vitest';
import {
  defaultPickup, freeDriversNear, joinNames, mapTapField, nearbyLine, ridesPerHourText, ruleName,
  searchingLine, tapVerdict,
} from './logic';

const places = [
  { name: 'UB City', lat: 12.9716, lon: 77.596, node_id: 0, kind: 'shopping' },
  { name: 'Cubbon Park', lat: 12.9763, lon: 77.5929, node_id: 0, kind: 'park' },
];

describe('the default pickup', () => {
  test('is the suggested pickup when the session has one', () => {
    expect(defaultPickup({ lat: 12.9788, lon: 77.5996, name: 'M. Chinnaswamy Stadium' }, places))
      .toEqual({ lat: 12.9788, lon: 77.5996, name: 'M. Chinnaswamy Stadium' });
  });
  test('falls back to the first place, else nothing', () => {
    expect(defaultPickup(null, places)).toEqual({ lat: 12.9716, lon: 77.596, name: 'UB City' });
    expect(defaultPickup(undefined, [])).toBeNull();
    expect(defaultPickup(null, undefined)).toBeNull();
  });
});

describe('free drivers near the pickup (any driver, like a ride app)', () => {
  const pickup = { lat: 12.9716, lon: 77.596, name: 'UB City' };
  // tick rows: [id, lat, lon, status, bearing, group, persona]; status 1 = free
  const tick = [
    [7, 12.97, 77.6, 1, 0, 0, 0], //          about 0.5 km, free
    [201, 12.9716, 77.6098, 1, 90, 1, 1], //  about 1.5 km, free
    [200, 12.9716, 77.6034, 3, 90, 0, 1], //  on a trip
    [9, 13.05, 77.6, 1, 0, 0, 0], //          about 8.7 km, free but far
  ];

  test('counts the free drivers within 2 km (straight line), whoever they are', () => {
    expect(freeDriversNear(tick, pickup)).toBe(2);
    expect(freeDriversNear(tick, pickup, 1)).toBe(1);
    expect(freeDriversNear([], pickup)).toBe(0);
    expect(freeDriversNear(null, pickup)).toBeNull();
    expect(freeDriversNear(tick, null)).toBeNull();
  });

  test('the home sheet line', () => {
    expect(nearbyLine(2)).toBe('2 free drivers within 2 km');
    expect(nearbyLine(1)).toBe('1 free driver within 2 km');
    expect(nearbyLine(0)).toBe('No free driver within 2 km right now');
    expect(nearbyLine(null)).toBeNull();
  });
});

describe('the searching line', () => {
  const ours = { algorithm: 'ours', algorithm_name: 'FairFare (hours-aware fairness)' };
  const kang = { algorithm: 'kang', algorithm_name: 'Old rule: Kang et al. 2024 (equal weekly totals)' };

  test('names joined the way people say them', () => {
    expect(joinNames(['Ramesh', 'Suresh', 'Mohan'])).toBe('Ramesh, Suresh and Mohan');
    expect(joinNames(['Ramesh', 'Suresh'])).toBe('Ramesh and Suresh');
    expect(joinNames(['Mohan'])).toBe('Mohan');
    expect(joinNames([])).toBe('');
  });

  test('every driver nearby competes: the line says what the rule is doing', () => {
    expect(searchingLine({ status: 'searching' }, ours)).toBe('FairFare is choosing the driver nearby who keeps pay per hour fair');
    expect(searchingLine(null, ours)).toBe('FairFare is choosing the driver nearby who keeps pay per hour fair');
    expect(searchingLine({}, { algorithm: 'ours_hungarian', algorithm_name: 'FairFare + optimal matching' }))
      .toBe('FairFare + optimal matching is choosing the driver nearby who keeps pay per hour fair');
    // an older server's list of demo drivers is ignored: nobody gets a ride first
    expect(searchingLine({ searching_among: ['Ramesh Kumar'] }, ours)).toBe('FairFare is choosing the driver nearby who keeps pay per hour fair');
  });

  test('another rule is named, and only FairFare claims to keep pay per hour fair', () => {
    expect(searchingLine({}, kang)).toBe('Old rule: Kang et al. 2024 (equal weekly totals) is choosing a driver nearby');
    expect(ruleName(ours)).toBe('FairFare');
    expect(ruleName(kang)).toBe('Old rule: Kang et al. 2024 (equal weekly totals)');
    expect(ruleName(null)).toBe('FairFare');
  });
});

describe('what a tapped spot can be (the same rules as search)', () => {
  const spot = (o) => ({ name: 'Somewhere', in_area: false, outside_km: 6.24, can_pickup: false, can_dropoff: true, ...o });
  test('pickups only inside the area', () => {
    expect(tapVerdict(spot({ in_area: true, outside_km: 0, can_pickup: true }), 'pickup', 'Bengaluru')).toEqual({ ok: true });
    expect(tapVerdict(spot(), 'pickup', 'Bengaluru'))
      .toEqual({ ok: false, text: "Pickups only inside FairFare's Bengaluru area: that spot is 6.2 km outside it" });
  });
  test('drop-offs outside the area up to the limit', () => {
    expect(tapVerdict(spot(), 'dropoff', 'Bengaluru')).toEqual({ ok: true });
    expect(tapVerdict(spot({ outside_km: 312.4, can_dropoff: false }), 'dropoff', 'Bengaluru'))
      .toEqual({ ok: false, text: "Too far: that spot is 312 km outside FairFare's Bengaluru area" });
  });
  test('an older server without the new fields: inside the area only', () => {
    expect(tapVerdict({ name: 'X', in_area: true }, 'dropoff', 'Bengaluru')).toEqual({ ok: true });
    expect(tapVerdict({ name: 'X', in_area: false }, 'dropoff', 'Bengaluru'))
      .toEqual({ ok: false, text: "That spot is outside FairFare's Bengaluru area" });
    expect(tapVerdict(null, 'pickup', 'Bengaluru')).toEqual({ ok: true });
  });
});

describe('popular destinations', () => {
  test('rides an hour, rounded the way people say it', () => {
    expect(ridesPerHourText(23.4)).toBe('about 23 rides an hour');
    expect(ridesPerHourText(1.2)).toBe('about 1 ride an hour');
    expect(ridesPerHourText(0.4)).toBe('less than 1 ride an hour');
    expect(ridesPerHourText(null)).toBeNull();
  });
});

describe('which field a map tap sets', () => {
  test('the drop-off by default, the pickup only while editing it', () => {
    expect(mapTapField('home', 'dropoff')).toBe('dropoff');
    expect(mapTapField('home', 'pickup')).toBe('dropoff');
    expect(mapTapField('quote', 'pickup')).toBe('dropoff');
    expect(mapTapField('search', 'pickup')).toBe('pickup');
    expect(mapTapField('search', 'dropoff')).toBe('dropoff');
  });

  test('no tap during a ride', () => {
    expect(mapTapField('ride', 'dropoff')).toBeNull();
  });
});
