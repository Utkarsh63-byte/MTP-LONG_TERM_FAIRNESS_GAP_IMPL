// A tiny stand-in for maplibre-gl in jsdom (no WebGL). It records what the app
// adds so tests can look at sources and layers. Created maps are kept in
// `globalThis.__maps`.

class Evented {
  constructor() { this._handlers = {}; }
  on(type, a, b) {
    const fn = typeof a === 'function' ? a : b;
    (this._handlers[type] ||= []).push(fn);
    return this;
  }
  once(type, a, b) {
    const fn = typeof a === 'function' ? a : b;
    const wrap = (...args) => { this.off(type, wrap); fn(...args); };
    return this.on(type, wrap);
  }
  off(type, a, b) {
    const fn = typeof a === 'function' ? a : b;
    this._handlers[type] = (this._handlers[type] || []).filter((h) => h !== fn);
    return this;
  }
  fire(type, ev = {}) {
    for (const h of [...(this._handlers[type] || [])]) h({ type, target: this, ...ev });
  }
}

class GeoJSONSource {
  constructor(spec) { this.spec = spec; this.data = spec.data; }
  setData(data) { this.data = data; return this; }
}

export class Map extends Evented {
  constructor(options = {}) {
    super();
    this.options = options;
    this.sources = {};
    this.layers = [];
    this.images = {};
    this.paint = {};
    this._center = options.center || [0, 0];
    this._zoom = options.zoom ?? 10;
    this._container = typeof options.container === 'string'
      ? document.getElementById(options.container) : options.container;
    this._canvas = document.createElement('canvas');
    (globalThis.__maps ||= []).push(this);
    setTimeout(() => { this.fire('style.load'); this.fire('load'); }, 0);
  }
  addSource(id, spec) { this.sources[id] = new GeoJSONSource(spec); return this; }
  getSource(id) { return this.sources[id]; }
  removeSource(id) { delete this.sources[id]; return this; }
  addLayer(layer) { this.layers.push(layer); return this; }
  getLayer(id) { return this.layers.find((l) => l.id === id); }
  removeLayer(id) { this.layers = this.layers.filter((l) => l.id !== id); return this; }
  moveLayer() { return this; }
  setPaintProperty(id, k, v) { (this.paint[id] ||= {})[k] = v; return this; }
  setLayoutProperty() { return this; }
  setFilter() { return this; }
  addImage(id, img) { this.images[id] = img; return this; }
  updateImage(id, img) { this.images[id] = img; return this; }
  hasImage(id) { return id in this.images; }
  removeImage(id) { delete this.images[id]; return this; }
  setStyle(style) { this.style = style; setTimeout(() => this.fire('style.load'), 0); return this; }
  setMissingStyleImageResolver(resolver) { this.missingImageResolver = resolver; return this; }
  isStyleLoaded() { return true; }
  isMoving() { return false; }
  loaded() { return true; }
  flyTo(o) { this.lastCamera = o; if (o.center) this._center = o.center; if (o.zoom != null) this._zoom = o.zoom; return this; }
  easeTo(o) { return this.flyTo(o); }
  jumpTo(o) { return this.flyTo(o); }
  fitBounds(b, o) { this.lastBounds = { b, o }; return this; }
  setPadding(p) { this.padding = p; return this; }
  getCenter() { const [lng, lat] = this._center; return { lng, lat }; }
  getZoom() { return this._zoom; }
  getBearing() { return 0; }
  project([lng, lat]) { return { x: lng, y: lat }; }
  resize() { return this; }
  triggerRepaint() {}
  getCanvas() { return this._canvas; }
  getContainer() { return this._container; }
  addControl() { return this; }
  removeControl() { return this; }
  remove() { this.removed = true; }
}

export class Marker {
  constructor(opts = {}) { this.opts = opts; this._el = opts.element || document.createElement('div'); }
  setLngLat(ll) { this.lngLat = ll; return this; }
  getLngLat() { return this.lngLat; }
  addTo(map) { this.map = map; map?._container?.appendChild?.(this._el); return this; }
  remove() { this._el.remove(); return this; }
  getElement() { return this._el; }
  setRotation() { return this; }
  setOffset() { return this; }
}

export class Popup extends Evented {
  setLngLat() { return this; }
  setHTML() { return this; }
  setDOMContent() { return this; }
  addTo() { return this; }
  remove() { return this; }
}

export class LngLatBounds {
  constructor(sw, ne) { this.sw = sw; this.ne = ne; }
  extend() { return this; }
}

export class NavigationControl {}
export class AttributionControl {}
export function setWorkerUrl() {}
export function getVersion() { return 'mock'; }
export default { Map, Marker, Popup, LngLatBounds, NavigationControl, AttributionControl, setWorkerUrl, getVersion };
