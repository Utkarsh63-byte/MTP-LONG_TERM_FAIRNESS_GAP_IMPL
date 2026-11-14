import { describe, expect, test, vi } from 'vitest';
import { createStore, initialState, reducer, MAX_EVENTS } from './store';

const session = { city: 'nyc', algorithm: 'ours', loading: false, t: 10 };
const ev = (n) => ({ kind: 'assigned', ride_id: n, driver_id: 1, decision_id: n, manual: false, t: n, clock: 'Fri 18:00', text: `e${n}` });
const tick = (over = {}) => ({
  type: 'tick', t: 100, clock: 'Fri 18:01', speed: 10, running: true, algorithm: 'ours',
  drivers: [[1, 40.7, -73.9, 1, 0, 0, 0]], rides: [], metrics: null, events: [], ...over,
});

describe('reducer', () => {
  test('starts empty', () => {
    expect(initialState.session).toBeNull();
    expect(initialState.tick).toBeNull();
    expect(initialState.events).toEqual([]);
    expect(initialState.connection).toBe('idle');
  });

  test('session message replaces the session', () => {
    const s = reducer(initialState, { type: 'session', session });
    expect(s.session).toEqual(session);
    const s2 = reducer(s, { type: 'session', session: { ...session, algorithm: 'kang' } });
    expect(s2.session.algorithm).toBe('kang');
  });

  test('tick keeps the last metrics when the new tick has none', () => {
    const m = { rate_ratio: 1.1, history: [] };
    let s = reducer(initialState, tick({ metrics: m }));
    expect(s.metrics).toEqual(m);
    expect(s.tick.drivers).toHaveLength(1);
    s = reducer(s, tick({ t: 101, metrics: null }));
    expect(s.metrics).toEqual(m);
    expect(s.tick.t).toBe(101);
    expect(s.tick.metrics).toBeUndefined();
    expect(s.tick.events).toBeUndefined();
  });

  test('tick updates the session clock fields', () => {
    let s = reducer(initialState, { type: 'session', session });
    s = reducer(s, tick({ t: 500, clock: 'Fri 18:08', speed: 30, running: false, algorithm: 'kang' }));
    expect(s.session.t).toBe(500);
    expect(s.session.clock).toBe('Fri 18:08');
    expect(s.session.speed).toBe(30);
    expect(s.session.running).toBe(false);
    expect(s.session.algorithm).toBe('ours'); // names come from session messages
  });

  test('events are kept newest first and capped', () => {
    let s = reducer(initialState, tick({ events: [ev(1), ev(2)] }));
    expect(s.events.map((e) => e.ride_id)).toEqual([2, 1]);
    s = reducer(s, tick({ events: [ev(3)] }));
    expect(s.events.map((e) => e.ride_id)).toEqual([3, 2, 1]);
    const many = Array.from({ length: MAX_EVENTS + 20 }, (_, i) => ev(i + 10));
    s = reducer(s, tick({ events: many }));
    expect(s.events).toHaveLength(MAX_EVENTS);
    expect(s.events[0].ride_id).toBe(MAX_EVENTS + 29);
  });

  test('ride and persona messages upsert by id', () => {
    let s = reducer(initialState, { type: 'ride', ride: { id: 5, status: 'searching' } });
    s = reducer(s, { type: 'ride', ride: { id: 5, status: 'arriving' } });
    s = reducer(s, { type: 'ride', ride: { id: 6, status: 'searching' } });
    expect(s.rides[5].status).toBe('arriving');
    expect(Object.keys(s.rides)).toHaveLength(2);
    s = reducer(s, { type: 'persona', driver: { id: 201, status: 'idle' } });
    s = reducer(s, { type: 'persona', driver: { id: 201, status: 'offered' } });
    expect(s.personas[201].status).toBe('offered');
  });

  test('story set and clear, connection status, unknown action', () => {
    let s = reducer(initialState, { type: 'story', story: { name: 'rush-hour' } });
    expect(s.story.name).toBe('rush-hour');
    s = reducer(s, { type: 'clearStory' });
    expect(s.story).toBeNull();
    s = reducer(s, { type: 'connection', status: 'open' });
    expect(s.connection).toBe('open');
    expect(reducer(s, { type: 'nope' })).toBe(s);
  });

  test('reset clears live data but keeps nothing stale', () => {
    let s = reducer(initialState, tick({ events: [ev(1)] }));
    s = reducer(s, { type: 'reset' });
    expect(s.tick).toBeNull();
    expect(s.events).toEqual([]);
  });
});

describe('store', () => {
  test('dispatch notifies subscribers and getState changes', () => {
    const store = createStore();
    const fn = vi.fn();
    const off = store.subscribe(fn);
    store.dispatch({ type: 'session', session });
    expect(fn).toHaveBeenCalledTimes(1);
    expect(store.getState().session.city).toBe('nyc');
    off();
    store.dispatch({ type: 'session', session });
    expect(fn).toHaveBeenCalledTimes(1);
  });
  test('a no-op action does not notify', () => {
    const store = createStore();
    const fn = vi.fn();
    store.subscribe(fn);
    store.dispatch({ type: 'nope' });
    expect(fn).not.toHaveBeenCalled();
  });
});
