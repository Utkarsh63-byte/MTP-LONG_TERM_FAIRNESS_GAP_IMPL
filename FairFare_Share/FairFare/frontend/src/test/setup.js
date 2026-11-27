import '@testing-library/jest-dom/vitest';
import { afterEach } from 'vitest';
import { cleanup } from '@testing-library/react';

afterEach(() => {
  cleanup();
});

// jsdom gaps used by the app ------------------------------------------------
if (!globalThis.ResizeObserver) {
  globalThis.ResizeObserver = class {
    constructor(cb) { this.cb = cb; }
    observe(el) { this.cb([{ target: el, contentRect: { width: 360, height: 220 } }]); }
    unobserve() {}
    disconnect() {}
  };
}

if (!window.matchMedia) {
  window.matchMedia = (query) => ({
    matches: false, media: query, onchange: null,
    addListener() {}, removeListener() {},
    addEventListener() {}, removeEventListener() {}, dispatchEvent() { return false; },
  });
}

if (!window.requestAnimationFrame) {
  window.requestAnimationFrame = (cb) => setTimeout(() => cb(performance.now()), 16);
  window.cancelAnimationFrame = (id) => clearTimeout(id);
}

// No basemap downloads in tests: the style URLs answer at once with an empty style.
const realFetch = globalThis.fetch;
globalThis.fetch = (url, init) => {
  const u = String(url?.url ?? url);
  if (/tiles\.openfreemap\.org|basemaps\.cartocdn\.com/.test(u)) {
    const style = { version: 8, name: 'test-basemap', sources: {}, layers: [] };
    return Promise.resolve({ ok: true, status: 200, json: async () => style });
  }
  return realFetch ? realFetch(url, init) : Promise.reject(new TypeError('fetch is not available'));
};

// jsdom has no canvas; drawing helpers check for a null context.
HTMLCanvasElement.prototype.getContext = function getContext() { return null; };

if (!Element.prototype.scrollIntoView) Element.prototype.scrollIntoView = function scrollIntoView() {};
if (!window.scrollTo) window.scrollTo = () => {};
