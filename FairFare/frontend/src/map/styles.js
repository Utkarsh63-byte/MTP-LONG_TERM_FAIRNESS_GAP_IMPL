// Basemap styles (CONTRACTS 9, no key needed): OpenFreeMap first, CARTO as the
// second choice, then a plain fallback so the zones, cars and routes still draw
// when no style can load (offline). The OpenStreetMap / OpenFreeMap attribution
// comes with the tiles (TileJSON) and is shown by the map's attribution control.

export const STYLE_URLS = {
  light: 'https://tiles.openfreemap.org/styles/positron',
  dark: 'https://tiles.openfreemap.org/styles/dark',
};

export const BACKUP_STYLE_URLS = {
  light: 'https://basemaps.cartocdn.com/gl/voyager-gl-style/style.json',
  dark: 'https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json',
};

export const FALLBACK_BG = { light: '#EEEDE8', dark: '#0E1217' };

/** Style URLs to try for a theme, best first. */
export function styleCandidates(theme) {
  const t = theme === 'dark' ? 'dark' : 'light';
  return [STYLE_URLS[t], BACKUP_STYLE_URLS[t]];
}

export function fallbackStyle(theme) {
  return {
    version: 8,
    name: `fairfare-fallback-${theme}`,
    sources: {},
    layers: [{ id: 'background', type: 'background', paint: { 'background-color': FALLBACK_BG[theme] ?? FALLBACK_BG.light } }],
  };
}

const cache = new Map();

/** Forget cached styles (tests). */
export function resetStyleCache() {
  cache.clear();
}

function getJson(doFetch, url) {
  return Promise.resolve()
    .then(() => doFetch(url))
    .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))));
}

/** The first of `promises` to resolve with a style, or null when none does. */
function firstStyle(promises) {
  if (!promises.length) return Promise.resolve(null);
  return new Promise((resolve) => {
    let pending = promises.length;
    for (const p of promises) {
      p.then(
        (style) => { if (style) resolve(style); else if (--pending === 0) resolve(null); },
        () => { if (--pending === 0) resolve(null); },
      );
    }
  });
}

/**
 * The style JSON for a theme: {style, fallback, late, url}. Each candidate gets
 * `timeoutMs` to answer; a failure or a timeout moves on to the next one. When
 * none answers in time the plain fallback is used at once, and `late` (a
 * promise) still resolves with a real style that arrives afterwards, so the
 * map can switch to it.
 */
export function loadStyle(theme, { timeoutMs = 5000, fetchImpl } = {}) {
  if (cache.has(theme)) return cache.get(theme);
  const doFetch = fetchImpl || globalThis.fetch;
  const urls = styleCandidates(theme);
  const p = (async () => {
    const slow = [];
    const why = [];
    if (doFetch) {
      for (const url of urls) {
        const real = getJson(doFetch, url);
        let timer;
        const outcome = await Promise.race([
          real.then((style) => ({ style }), (e) => ({ error: e?.message || 'network error' })),
          new Promise((res) => { timer = setTimeout(() => res({ timeout: true }), timeoutMs); }),
        ]);
        clearTimeout(timer);
        if (outcome.style) return { style: outcome.style, fallback: false, late: null, url };
        if (outcome.timeout) {
          slow.push(real.catch(() => null));
          why.push(`${url}: no answer in ${timeoutMs / 1000} s`);
        } else {
          why.push(`${url}: ${outcome.error}`);
        }
      }
    } else {
      why.push('no fetch');
    }
    console.warn(`FairFare: the ${theme} basemap did not load (${why.join('; ')}); drawing the city on a plain background.`);
    return { style: fallbackStyle(theme), fallback: true, late: slow.length ? firstStyle(slow) : null, url: null };
  })();
  cache.set(theme, p);
  p.then((r) => { if (r.fallback) cache.delete(theme); });
  return p;
}
