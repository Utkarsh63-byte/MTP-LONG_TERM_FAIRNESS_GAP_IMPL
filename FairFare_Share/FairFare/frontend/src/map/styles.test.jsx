import { afterEach, beforeEach, describe, expect, test, vi } from 'vitest';
import { BACKUP_STYLE_URLS, STYLE_URLS, loadStyle, resetStyleCache, styleCandidates } from './styles';

const OFM_LIGHT = 'https://tiles.openfreemap.org/styles/positron';
const OFM_DARK = 'https://tiles.openfreemap.org/styles/dark';
const CARTO_LIGHT = 'https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json';
const CARTO_DARK = 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json';

const styleJson = (name) => ({ version: 8, name, sources: {}, layers: [] });
const ok = (name) => Promise.resolve({ ok: true, status: 200, json: async () => styleJson(name) });
const httpError = (status) => Promise.resolve({ ok: false, status, json: async () => ({}) });
const never = () => new Promise(() => {});

/** fetch stand-in: answers per URL from `plan` (url -> () => Promise), records calls. */
function fakeFetch(plan) {
  const calls = [];
  const fn = vi.fn((url) => {
    calls.push(url);
    const answer = plan[url];
    return answer ? answer() : Promise.reject(new TypeError('Failed to fetch'));
  });
  return { fn, calls };
}

beforeEach(() => {
  resetStyleCache();
  vi.spyOn(console, 'warn').mockImplementation(() => {});
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe('basemap styles', () => {
  test('OpenFreeMap first, CARTO second, for both themes', () => {
    expect(STYLE_URLS).toEqual({ light: OFM_LIGHT, dark: OFM_DARK });
    expect(BACKUP_STYLE_URLS).toEqual({ light: CARTO_LIGHT, dark: CARTO_DARK });
    expect(styleCandidates('light')).toEqual([OFM_LIGHT, CARTO_LIGHT]);
    expect(styleCandidates('dark')).toEqual([OFM_DARK, CARTO_DARK]);
  });

  test('uses OpenFreeMap when it answers', async () => {
    const f = fakeFetch({ [OFM_LIGHT]: () => ok('positron') });
    const r = await loadStyle('light', { fetchImpl: f.fn });
    expect(r.fallback).toBe(false);
    expect(r.style.name).toBe('positron');
    expect(r.url).toBe(OFM_LIGHT);
    expect(f.calls).toEqual([OFM_LIGHT]);
  });

  test('the dark theme asks for the OpenFreeMap dark style', async () => {
    const f = fakeFetch({ [OFM_DARK]: () => ok('dark') });
    const r = await loadStyle('dark', { fetchImpl: f.fn });
    expect(r.style.name).toBe('dark');
    expect(f.calls).toEqual([OFM_DARK]);
  });

  test('a network error or an HTTP error moves on to CARTO', async () => {
    const f1 = fakeFetch({ [CARTO_LIGHT]: () => ok('voyager') });
    const r1 = await loadStyle('light', { fetchImpl: f1.fn });
    expect(r1.fallback).toBe(false);
    expect(r1.style.name).toBe('voyager');
    expect(r1.url).toBe(CARTO_LIGHT);
    expect(f1.calls).toEqual([OFM_LIGHT, CARTO_LIGHT]);

    resetStyleCache();
    const f2 = fakeFetch({ [OFM_DARK]: () => httpError(503), [CARTO_DARK]: () => ok('dark-matter') });
    const r2 = await loadStyle('dark', { fetchImpl: f2.fn });
    expect(r2.style.name).toBe('dark-matter');
    expect(f2.calls).toEqual([OFM_DARK, CARTO_DARK]);
  });

  test('a timeout moves on to CARTO', async () => {
    vi.useFakeTimers();
    const f = fakeFetch({ [OFM_LIGHT]: never, [CARTO_LIGHT]: () => ok('voyager') });
    const p = loadStyle('light', { fetchImpl: f.fn, timeoutMs: 3000 });
    await vi.advanceTimersByTimeAsync(2999);
    expect(f.calls).toEqual([OFM_LIGHT]);
    await vi.advanceTimersByTimeAsync(1);
    const r = await p;
    expect(f.calls).toEqual([OFM_LIGHT, CARTO_LIGHT]);
    expect(r.style.name).toBe('voyager');
    expect(r.fallback).toBe(false);
  });

  test('when both fail the city is drawn on a plain background', async () => {
    const f = fakeFetch({});
    const r = await loadStyle('light', { fetchImpl: f.fn });
    expect(r.fallback).toBe(true);
    expect(r.style.layers).toEqual([expect.objectContaining({ id: 'background', type: 'background' })]);
    expect(f.calls).toEqual([OFM_LIGHT, CARTO_LIGHT]);
    // a fallback is not cached: the next map tries the real styles again
    const f2 = fakeFetch({ [OFM_LIGHT]: () => ok('positron') });
    expect((await loadStyle('light', { fetchImpl: f2.fn })).style.name).toBe('positron');
  });

  test('a style that arrives after both timeouts is still offered as `late`', async () => {
    vi.useFakeTimers();
    let answer;
    const f = fakeFetch({ [OFM_LIGHT]: () => new Promise((res) => { answer = res; }), [CARTO_LIGHT]: never });
    const p = loadStyle('light', { fetchImpl: f.fn, timeoutMs: 1000 });
    await vi.advanceTimersByTimeAsync(2000);
    const r = await p;
    expect(r.fallback).toBe(true);
    expect(r.late).toBeTruthy();
    answer({ ok: true, status: 200, json: async () => styleJson('positron') });
    expect((await r.late).name).toBe('positron');
  });

  test('a good style is cached per theme', async () => {
    const f = fakeFetch({ [OFM_LIGHT]: () => ok('positron') });
    await loadStyle('light', { fetchImpl: f.fn });
    await loadStyle('light', { fetchImpl: f.fn });
    expect(f.calls).toEqual([OFM_LIGHT]);
  });
});
