import { describe, expect, test } from 'vitest';
import { ridesGoneElsewhere } from './elsewhere';

const ev = (kind, o = {}) => ({
  kind, ride_id: 1001, driver_id: 201, decision_id: 7, manual: true, t: 410430, clock: 'Fri 18:00', text: '', ...o,
});

describe('rider-tab rides that went to another driver', () => {
  const ME = 200;

  test('an assignment or an offer of a rider-tab ride to someone else', () => {
    const fresh = [ev('assigned'), ev('offer', { ride_id: 1002, driver_id: 202, decision_id: 8 })];
    expect(ridesGoneElsewhere(fresh, ME)).toEqual(fresh);
  });

  test('not when it comes here, not for other kinds, not without a driver', () => {
    expect(ridesGoneElsewhere([ev('offer', { driver_id: ME })], ME)).toEqual([]);
    for (const kind of ['requested', 'accepted', 'declined', 'picked_up', 'completed', 'expired', 'cancelled']) {
      expect(ridesGoneElsewhere([ev(kind)], ME)).toEqual([]);
    }
    expect(ridesGoneElsewhere([ev('assigned', { driver_id: null })], ME)).toEqual([]);
    expect(ridesGoneElsewhere([ev('assigned')], null)).toEqual([]);
  });

  test('a background ride is skipped', () => {
    expect(ridesGoneElsewhere([ev('assigned', { manual: false })], ME)).toEqual([]);
    // `manual` is also true when the driver has a Driver tab open: a ride whose
    // request was not manual is a background ride even then
    const known = [ev('offer'), ev('requested', { driver_id: null, manual: false })];
    expect(ridesGoneElsewhere([known[0]], ME, { known })).toEqual([]);
  });

  test('a ride known from the rider-tab ride messages counts', () => {
    const known = [ev('offer'), ev('requested', { driver_id: null, manual: false })];
    expect(ridesGoneElsewhere([known[0]], ME, { known, riderRides: new Set([1001]) })).toEqual([known[0]]);
  });
});
