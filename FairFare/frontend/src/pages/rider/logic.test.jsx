import { describe, expect, test } from 'vitest';
import {
  SPOTLIGHT_WINDOW_S, defaultPickup, demoDriversLine, demoDriversNearby, joinNames, mapTapField, offeringLine,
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
      .toBe(`Demo drivers nearby: Ramesh${nb}0.8${nb}km · Suresh${nb}1.4${nb}km · Mohan${nb}2.1${nb}km`);
    expect(demoDriversLine([])).toBe('The demo drivers are offline');
    expect(demoDriversLine(null)).toBeNull();
  });
});

describe('the searching line', () => {
  test('names joined the way people say them', () => {
    expect(joinNames(['Ramesh', 'Suresh', 'Mohan'])).toBe('Ramesh, Suresh and Mohan');
    expect(joinNames(['Ramesh', 'Suresh'])).toBe('Ramesh and Suresh');
    expect(joinNames(['Mohan'])).toBe('Mohan');
    expect(joinNames([])).toBe('');
  });

  test('the demo drivers first, then everyone once the spotlight window has passed', () => {
    expect(SPOTLIGHT_WINDOW_S).toBe(60);
    expect(offeringLine(['Ramesh', 'Suresh', 'Mohan'], 10)).toBe('Offering your ride to Ramesh, Suresh and Mohan');
    expect(offeringLine(['Ramesh', 'Suresh', 'Mohan'], 61)).toBe('Offering your ride to every driver nearby');
    expect(offeringLine([], 10)).toBeNull();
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
