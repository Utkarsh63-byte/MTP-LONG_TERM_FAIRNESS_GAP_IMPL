import { describe, expect, test } from 'vitest';
import {
  defaultPickup, demoDriversLine, demoDriversNearby, joinNames, mapTapField, ridesPerHourText, ruleName,
  searchingLine, tapVerdict,
} from './logic';
import { haversineKm } from '../../api/geo';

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

describe('demo drivers nearby', () => {
  const pickup = { lat: 12.9716, lon: 77.596, name: 'UB City' };
  // tick rows: [id, lat, lon, status, bearing, group, persona]
  const tick = [
    [7, 12.97, 77.6, 1, 0, 0, 0],
    [201, 12.9716, 77.6098, 1, 90, 1, 1],
    [200, 12.9716, 77.6034, 3, 90, 0, 1],
  ];
  const names = [[200, 'Ramesh'], [201, 'Suresh'], [202, 'Mohan']];

  test('straight-line distance from the pickup, in persona order, offline ones skipped', () => {
    const list = demoDriversNearby(tick, names, pickup);
    expect(list.map((d) => d.name)).toEqual(['Ramesh', 'Suresh']);
    expect(list[0].km).toBeCloseTo(haversineKm(pickup, { lat: 12.9716, lon: 77.6034 }), 9);
    expect(list[1].km).toBeCloseTo(haversineKm(pickup, { lat: 12.9716, lon: 77.6098 }), 9);
    expect(demoDriversNearby(null, names, pickup)).toBeNull();
    expect(demoDriversNearby(tick, names, null)).toBeNull();
  });

  test('the home sheet line (a name and its distance never wrap apart)', () => {
    const nb = '\u00a0';
    expect(demoDriversLine([{ name: 'Ramesh', km: 0.81 }, { name: 'Suresh', km: 1.44 }, { name: 'Mohan', km: 2.06 }]))
      .toBe(`Demo drivers from your pickup (straight line): Ramesh${nb}0.8${nb}km · Suresh${nb}1.4${nb}km · Mohan${nb}2.1${nb}km`);
    expect(demoDriversLine([])).toBe('The demo drivers are offline');
    expect(demoDriversLine(null)).toBeNull();
  });
});

describe('the searching line', () => {
  const ours = { algorithm: 'ours', algorithm_name: 'FairFare (hours-aware fairness)' };
  const kang = { algorithm: 'kang', algorithm_name: 'Old rule: Kang et al. 2024 (equal weekly totals)' };
  const among = ['Ramesh Kumar', 'Suresh Patel', 'Mohan Singh'];

  test('names joined the way people say them', () => {
    expect(joinNames(['Ramesh', 'Suresh', 'Mohan'])).toBe('Ramesh, Suresh and Mohan');
    expect(joinNames(['Ramesh', 'Suresh'])).toBe('Ramesh and Suresh');
    expect(joinNames(['Mohan'])).toBe('Mohan');
    expect(joinNames([])).toBe('');
  });

  test('demo focus: the drivers the server names (Ride.searching_among)', () => {
    expect(searchingLine({ searching_among: among }, ours))
      .toBe('FairFare is choosing between Ramesh K., Suresh P. and Mohan S. (demo focus: the drivers you can watch)');
    expect(searchingLine({ searching_among: ['Maria C.'] }, ours))
      .toBe('FairFare is offering your ride to Maria C. first (demo focus: the drivers you can watch)');
  });

  test('everyone competes: what the rule is doing', () => {
    expect(searchingLine({ searching_among: null }, ours)).toBe('FairFare is choosing the driver nearby who keeps pay per hour fair');
    expect(searchingLine({ searching_among: [] }, ours)).toBe('FairFare is choosing the driver nearby who keeps pay per hour fair');
    expect(searchingLine({ searching_among: null }, { algorithm: 'ours_hungarian', algorithm_name: 'FairFare + optimal matching' }))
      .toBe('FairFare + optimal matching is choosing the driver nearby who keeps pay per hour fair');
  });

  test('another rule is named, and only FairFare claims to keep pay per hour fair', () => {
    expect(searchingLine({ searching_among: among }, kang))
      .toBe('Old rule: Kang et al. 2024 (equal weekly totals) is choosing between Ramesh K., Suresh P. and Mohan S. (demo focus: the drivers you can watch)');
    expect(searchingLine({ searching_among: null }, kang)).toBe('Old rule: Kang et al. 2024 (equal weekly totals) is choosing a driver nearby');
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
