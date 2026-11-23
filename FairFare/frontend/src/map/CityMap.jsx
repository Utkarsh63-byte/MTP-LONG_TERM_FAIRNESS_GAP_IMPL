import { useEffect, useRef, useState } from 'react';
import { Map as MlMap, Marker, LngLatBounds, setWorkerUrl } from 'maplibre-gl';
import 'maplibre-gl/dist/maplibre-gl.css';
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';
import { useStoreApi } from '../api/backend';
import { createMotion } from './motion';
import { CAR_ICONS, addCarImages } from './carIcon';
import { loadStyle } from './styles';
import { ACCENT, groupColor } from '../lib/format';

let workerReady = false;
function ensureWorker() {
  if (workerReady) return;
  workerReady = true;
  try { setWorkerUrl(workerUrl); } catch { /* the bundled default is used */ }
}

const EMPTY = { type: 'FeatureCollection', features: [] };
export const REPO_COLOR = '#22D3EE';
const REPOSITIONING = 5;

/**
 * Map features for cars repositioning: their path (tick `repositions` rows
 * [driver, zone, [[lon, lat], ...], arrive_t]) and each destination zone's outline.
 */
export function repositionFeatures(rows, zoneById) {
  const paths = [];
  const zones = [];
  const seen = new Set();
  for (const r of rows || []) {
    const [id, zone, path] = r;
    if (Array.isArray(path) && path.length >= 2) {
      paths.push({ type: 'Feature', properties: { id }, geometry: { type: 'LineString', coordinates: path } });
    }
    const g = zoneById?.get(zone);
    if (g && !seen.has(zone)) {
      seen.add(zone);
      zones.push({ type: 'Feature', properties: { zone }, geometry: g });
    }
  }
  return { paths, zones };
}
const LINE_MS = 5500;
/** Pixel offset that centres a target in the area left uncovered by `pad`. */
const offsetFor = (pad) => (pad
  ? [((pad.left ?? 0) - (pad.right ?? 0)) / 2, ((pad.top ?? 0) - (pad.bottom ?? 0)) / 2]
  : [0, 0]);
const fc = (features) => ({ type: 'FeatureCollection', features });
const pt = (lon, lat, properties) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, lat] }, properties });

function arc(from, to, n = 40) {
  // a gentle curve between two points, for the trip preview
  const mx = (from.lon + to.lon) / 2;
  const my = (from.lat + to.lat) / 2;
  const dx = to.lon - from.lon;
  const dy = to.lat - from.lat;
  const cx = mx - dy * 0.22;
  const cy = my + dx * 0.22;
  const out = [];
  for (let i = 0; i <= n; i += 1) {
    const t = i / n;
    const a = (1 - t) * (1 - t);
    const b = 2 * (1 - t) * t;
    const c = t * t;
    out.push([a * from.lon + b * cx + c * to.lon, a * from.lat + b * cy + c * to.lat]);
  }
  return out;
}

function setupLayers(map, theme) {
  const dark = theme === 'dark';
  addCarImages(map);
  for (const id of ['zones', 'repo-zones', 'preview', 'route', 'lines', 'repo-paths', 'requests', 'halos', 'cars']) {
    if (!map.getSource(id)) map.addSource(id, { type: 'geojson', data: EMPTY });
  }
  const add = (layer) => { if (!map.getLayer(layer.id)) map.addLayer(layer); };
  add({ id: 'zones-fill', type: 'fill', source: 'zones', paint: { 'fill-color': dark ? '#ffffff' : '#0a0a0a', 'fill-opacity': dark ? 0.014 : 0.022 } });
  add({ id: 'zones-line', type: 'line', source: 'zones', paint: { 'line-color': dark ? '#9fb3c8' : '#0a0a0a', 'line-opacity': dark ? 0.12 : 0.11, 'line-width': 0.8 } });
  add({ id: 'repo-zones-fill', type: 'fill', source: 'repo-zones', paint: { 'fill-color': REPO_COLOR, 'fill-opacity': 0.07 } });
  add({ id: 'repo-zones-line', type: 'line', source: 'repo-zones', paint: { 'line-color': REPO_COLOR, 'line-opacity': 0.65, 'line-width': 1.4 } });
  add({ id: 'preview', type: 'line', source: 'preview', layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': dark ? '#E5E7EB' : '#0A0A0A', 'line-width': 3.2, 'line-dasharray': [0.2, 1.8] } });
  add({ id: 'route-casing', type: 'line', source: 'route', layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': dark ? '#0B0F14' : '#ffffff', 'line-width': 10, 'line-opacity': 0.95 } });
  add({ id: 'route', type: 'line', source: 'route', layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': ['coalesce', ['get', 'c'], '#0A0A0A'], 'line-width': 5 } });
  add({ id: 'lines', type: 'line', source: 'lines', layout: { 'line-cap': 'round' },
    paint: { 'line-color': ['get', 'c'], 'line-width': 2.4, 'line-opacity': ['get', 'a'] } });
  add({ id: 'repo-paths', type: 'line', source: 'repo-paths', layout: { 'line-cap': 'round', 'line-join': 'round' },
    paint: { 'line-color': REPO_COLOR, 'line-width': 2.2, 'line-opacity': 0.85, 'line-dasharray': [1.2, 1.4] } });
  add({ id: 'req-halo', type: 'circle', source: 'requests',
    paint: { 'circle-radius': ['get', 'r'], 'circle-color': ['get', 'c'], 'circle-opacity': ['get', 'o'], 'circle-blur': 0.15 } });
  add({ id: 'req-core', type: 'circle', source: 'requests',
    paint: { 'circle-radius': 3.6, 'circle-color': ['get', 'c'], 'circle-stroke-width': 1.6, 'circle-stroke-color': dark ? '#0B0F14' : '#ffffff' } });
  add({ id: 'halos', type: 'circle', source: 'halos',
    paint: { 'circle-radius': ['get', 'r'], 'circle-color': ['get', 'c'], 'circle-opacity': ['get', 'o'],
      'circle-stroke-width': 1.5, 'circle-stroke-color': ['get', 'c'], 'circle-stroke-opacity': 0.75 } });
  add({ id: 'cars', type: 'symbol', source: 'cars',
    layout: { 'icon-image': ['get', 'icon'], 'icon-size': ['get', 's'], 'icon-rotate': ['get', 'b'],
      'icon-rotation-alignment': 'map', 'icon-allow-overlap': true, 'icon-ignore-placement': true, 'symbol-sort-key': ['get', 'k'] },
    paint: { 'icon-opacity': ['get', 'o'] } });
}

function makeLabel(text, theme, group) {
  const el = document.createElement('div');
  el.className = `ff-carlabel ${theme === 'dark' ? 'ff-carlabel-dark' : ''}`;
  if (group != null) el.style.setProperty('--dot', groupColor(group));
  el.textContent = text;
  return el;
}

function makePin(pin) {
  const el = document.createElement('div');
  el.className = `ff-pin ff-pin-${pin.kind}`;
  const dot = document.createElement('div');
  dot.className = 'ff-pin-dot';
  el.appendChild(dot);
  if (pin.label) {
    const lab = document.createElement('div');
    lab.className = 'ff-pin-label';
    lab.textContent = pin.label;
    el.appendChild(lab);
  }
  return el;
}

/**
 * The shared city map. Live cars come from the store (ticks at ~5 Hz) and
 * glide between ticks; everything else comes from props.
 *
 * cars: 'all' | 'none' | [ids]   carStyle: 'neutral' | 'group'
 * selfId: the driver app's own car   highlight + labels: personas
 * requests: pulsing waiting requests   assignLines: short-lived lines on new assignments
 * route: [[lon, lat]]   preview: {from, to}   pins: [{id, kind, lat, lon, label}]
 * focus: {center: [lat, lon], zoom, key}   fit: {points: [[lon, lat]], key}   follow: driver id
 * onMapClick({lat, lon}): a tap on the map (also turns on a pointer cursor)
 * padding: the part of the map covered by sheets; bottom controls sit above it
 */
export function CityMap(props) {
  const { theme = 'light', geo, padding, className = '' } = props;
  const containerRef = useRef(null);
  const mapRef = useRef(null);
  const motionRef = useRef(null);
  if (!motionRef.current) motionRef.current = createMotion();
  const propsRef = useRef(props);
  propsRef.current = props;
  const ridesRef = useRef([]);
  const repoRef = useRef([]);
  const zoneByIdRef = useRef(new Map());
  const linesRef = useRef([]);
  const labelsRef = useRef(new Map());
  const pinsRef = useRef([]);
  const interactRef = useRef(0);
  const store = useStoreApi();
  const [ready, setReady] = useState(false);
  const [styleGen, setStyleGen] = useState(0); // bumps when a style (re)loads: static layers are re-applied

  // create the map once per theme
  useEffect(() => {
    let cancelled = false;
    let map = null;
    ensureWorker();
    const p = propsRef.current;
    const center = p.center ?? p.geo?.center ?? [0, 0];
    loadStyle(theme).then(({ style, late }) => {
      if (cancelled || !containerRef.current) return;
      map = new MlMap({
        container: containerRef.current,
        style,
        center: [center[1], center[0]],
        zoom: p.zoom ?? p.geo?.zoom ?? 11,
        attributionControl: { compact: true },
        dragRotate: false,
        pitchWithRotate: false,
        touchPitch: false,
        fadeDuration: 120,
        interactive: p.interactive !== false,
      });
      map.touchZoomRotate?.disableRotation?.();
      mapRef.current = map;
      containerRef.current.__ffMap = map; // handy for debugging and screenshots
      let styleSeen = 0;
      const setup = () => {
        if (cancelled) return;
        styleSeen += 1;
        try { setupLayers(map, theme); } catch (e) { console.error(e); }
        setStyleGen((g) => g + 1);
        setReady(true);
      };
      map.on('style.load', setup); // the first style, and again after setStyle
      map.once('load', () => { if (!styleSeen) setup(); });
      map.on('error', () => {});
      // a basemap style that names a sprite image it does not ship (OpenFreeMap dark:
      // "wood-pattern") gets a blank one instead of a console warning; maplibre asks this
      // resolver before it warns. Our car icons are drawn by addCarImages, never stubbed.
      map.setMissingStyleImageResolver?.((id) => {
        if (!id || id in CAR_ICONS || map.hasImage(id)) return;
        try { map.addImage(id, { width: 1, height: 1, data: new Uint8Array(4) }); } catch { /* added meanwhile */ }
      });
      // a tap (click without a drag) on the map: pick a place
      map.on('click', (e) => {
        const ll = e?.lngLat;
        if (ll && propsRef.current.onMapClick) propsRef.current.onMapClick({ lat: ll.lat, lon: ll.lng });
      });
      // the real basemap arrived after the fallback was shown: switch to it
      late?.then((real) => {
        if (real && !cancelled && mapRef.current === map) map.setStyle(real, { diff: false });
      });
      for (const ev of ['dragstart', 'zoomstart', 'wheel', 'touchstart']) {
        map.on(ev, (e) => { if (e?.originalEvent) interactRef.current = performance.now(); });
      }
    });
    return () => {
      cancelled = true;
      setReady(false);
      for (const m of labelsRef.current.values()) m.remove();
      labelsRef.current.clear();
      for (const m of pinsRef.current) m.remove();
      pinsRef.current = [];
      map?.remove();
      mapRef.current = null;
    };
  }, [theme]);

  // live data: ticks into the motion model, new assignments into lines
  useEffect(() => {
    let lastTick = null;
    let lastEvent = null;
    const onChange = () => {
      const s = store.getState();
      const now = performance.now();
      if (s.tick && s.tick !== lastTick) {
        lastTick = s.tick;
        motionRef.current.push(s.tick.drivers, now);
        ridesRef.current = s.tick.rides || [];
        repoRef.current = s.tick.repositions || [];
      }
      const head = s.events[0] ?? null;
      if (head !== lastEvent) {
        const fresh = [];
        for (const e of s.events) { if (e === lastEvent) break; fresh.push(e); }
        lastEvent = head;
        if (propsRef.current.assignLines) {
          for (const e of fresh) {
            if ((e.kind !== 'assigned' && e.kind !== 'offer') || e.driver_id == null) continue;
            const car = motionRef.current.get(e.driver_id, now);
            const ride = ridesRef.current.find((r) => r[0] === e.ride_id);
            if (!car || !ride) continue;
            linesRef.current.push({ from: [car.lon, car.lat], to: [ride[3], ride[2]], born: now, c: groupColor(car.group) });
          }
          if (linesRef.current.length > 60) linesRef.current.splice(0, linesRef.current.length - 60);
        }
      }
    };
    onChange();
    return store.subscribe(onChange);
  }, [store]);

  // static layers (re-applied when the style reloads)
  useEffect(() => {
    if (!ready) return;
    mapRef.current?.getSource('zones')?.setData(geo?.zones ?? EMPTY);
  }, [ready, geo, styleGen]);
  useEffect(() => {
    const m = new Map();
    for (const f of geo?.zones?.features ?? []) m.set(f.properties?.node_id, f.geometry);
    zoneByIdRef.current = m;
  }, [geo]);

  const routeKey = JSON.stringify(props.route ?? null);
  useEffect(() => {
    if (!ready) return;
    const r = propsRef.current.route;
    const c = propsRef.current.routeColor ?? (theme === 'dark' ? ACCENT : '#0A0A0A');
    const data = r && r.length >= 2 ? fc([{ type: 'Feature', properties: { c }, geometry: { type: 'LineString', coordinates: r } }]) : EMPTY;
    mapRef.current?.getSource('route')?.setData(data);
  }, [ready, routeKey, props.routeColor, theme, styleGen]);

  const previewKey = JSON.stringify(props.preview ?? null);
  useEffect(() => {
    if (!ready) return;
    const pv = propsRef.current.preview;
    const data = pv?.from && pv?.to ? fc([{ type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: arc(pv.from, pv.to) } }]) : EMPTY;
    mapRef.current?.getSource('preview')?.setData(data);
  }, [ready, previewKey, styleGen]);

  const pinsKey = JSON.stringify(props.pins ?? []);
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return undefined;
    const made = (propsRef.current.pins ?? []).map((pin) => new Marker({ element: makePin(pin), anchor: 'center' })
      .setLngLat([pin.lon, pin.lat]).addTo(map));
    pinsRef.current = made;
    return () => { made.forEach((m) => m.remove()); };
  }, [ready, pinsKey]);

  // Camera. The map's own padding stays zero: maplibre adds it to every
  // fitBounds padding, so the sheet is handled per call (fit padding, or an
  // offset that puts the target in the middle of the uncovered area).
  const focusKey = props.focus?.key;
  useEffect(() => {
    const f = propsRef.current.focus;
    if (!ready || !f?.center) return;
    mapRef.current?.flyTo({ center: [f.center[1], f.center[0]], zoom: f.zoom ?? 13.5, duration: 1800, essential: true, offset: offsetFor(propsRef.current.padding) });
  }, [ready, focusKey]);

  const fitKey = props.fit?.key;
  const padBucket = padding ? ['top', 'bottom', 'left', 'right'].map((k) => Math.round((padding[k] ?? 0) / 24)).join(',') : '';
  useEffect(() => {
    const f = propsRef.current.fit;
    const map = mapRef.current;
    if (!ready || !map || !f?.points?.length) return;
    const pts = f.points.filter((q) => q && Number.isFinite(q[0]) && Number.isFinite(q[1]));
    if (!pts.length) return;
    const pad = propsRef.current.padding;
    if (pts.length === 1) {
      map.easeTo({ center: pts[0], zoom: f.zoom ?? 14, duration: 900, offset: offsetFor(pad) });
      return;
    }
    const b = new LngLatBounds(pts[0], pts[0]);
    for (const q of pts) b.extend(q);
    const fitPad = f.padding ?? (pad ? { top: (pad.top ?? 0) + 20, bottom: (pad.bottom ?? 0) + 20, left: (pad.left ?? 0) + 10, right: (pad.right ?? 0) + 10 } : 60);
    map.fitBounds(b, { padding: fitPad, maxZoom: f.maxZoom ?? 15, duration: 900 });
  }, [ready, fitKey, padBucket]);

  // animation loop: about 30 updates a second is smooth for 5 Hz ticks and
  // keeps the GeoJSON work in maplibre's worker small
  useEffect(() => {
    if (!ready) return undefined;
    let raf = 0;
    let last = 0;
    const hadData = { halos: true, lines: true, requests: true, 'repo-paths': true, 'repo-zones': true };
    const setIf = (map, id, features) => {
      if (!features.length && !hadData[id]) return;
      hadData[id] = features.length > 0;
      map.getSource(id)?.setData(fc(features));
    };
    const draw = () => {
      raf = requestAnimationFrame(draw);
      const map = mapRef.current;
      if (!map) return;
      const now = performance.now();
      if (now - last < 32) return;
      last = now;
      const p = propsRef.current;
      const all = motionRef.current.sample(now);
      const only = Array.isArray(p.cars) ? new Set(p.cars) : null;
      const hl = new Set(p.highlight || []);
      const cars = [];
      const halos = [];
      const labelled = new Map();
      if (p.cars !== 'none') {
        for (const c of all) {
          if (only && !only.has(c.id)) continue;
          const self = p.selfId != null && c.id === p.selfId;
          const isHl = hl.has(c.id);
          let icon = 'car-neutral';
          if (self) icon = 'car-self';
          else if (p.carStyle === 'group') icon = `car-${c.group ?? 0}`;
          const idle = c.status === 1;
          const moving = c.status === REPOSITIONING;
          cars.push(pt(c.lon, c.lat, {
            icon,
            s: self ? 1.3 : isHl ? 1.35 : p.carStyle === 'group' ? 0.9 : 1,
            b: c.bearing,
            o: !self && !isHl && idle ? (p.carStyle === 'group' ? 0.62 : 0.92) : 1,
            k: self || isHl ? 3 : idle ? 1 : 2,
          }));
          if (moving && p.repositions && !self && !isHl) halos.push(pt(c.lon, c.lat, { r: 10, c: REPO_COLOR, o: 0.1 }));
          if (self) halos.push(pt(c.lon, c.lat, { r: 17 + 3 * Math.sin(now / 420), c: ACCENT, o: 0.18 }));
          else if (isHl) {
            const hc = p.highlightColor ?? (p.carStyle === 'group' ? groupColor(c.group) : '#0A0A0A');
            halos.push(pt(c.lon, c.lat, { r: 15, c: hc, o: p.carStyle === 'group' ? 0.2 : 0.12 }));
          }
          if (isHl && p.labels?.[c.id]) labelled.set(c.id, c);
        }
      }
      map.getSource('cars')?.setData(fc(cars));
      setIf(map, 'halos', halos);
      if (p.repositions) {
        const rows = only ? repoRef.current.filter((r) => only.has(r[0])) : repoRef.current;
        const { paths, zones } = repositionFeatures(rows, zoneByIdRef.current);
        setIf(map, 'repo-paths', paths);
        setIf(map, 'repo-zones', zones);
      }

      if (p.requests) {
        const reqs = [];
        for (const r of ridesRef.current) {
          if (r[1] !== 0 && r[1] !== 1) continue;
          const ph = ((now / 1700) + (r[0] % 7) / 7) % 1;
          const c = r[1] === 1 ? '#F59E0B' : (theme === 'dark' ? ACCENT : '#0A0A0A');
          reqs.push(pt(r[3], r[2], { r: 4 + 16 * ph, o: 0.5 * (1 - ph), c }));
        }
        setIf(map, 'requests', reqs);
      }

      if (p.assignLines) {
        const keep = [];
        const feats = [];
        for (const l of linesRef.current) {
          const age = now - l.born;
          if (age > LINE_MS) continue;
          keep.push(l);
          feats.push({ type: 'Feature', properties: { c: l.c, a: 0.9 * (1 - age / LINE_MS) }, geometry: { type: 'LineString', coordinates: [l.from, l.to] } });
        }
        linesRef.current = keep;
        setIf(map, 'lines', feats);
      }

      // name labels that follow the highlighted cars
      const labels = labelsRef.current;
      for (const [id, m] of labels) {
        if (!labelled.has(id)) { m.remove(); labels.delete(id); }
      }
      for (const [id, c] of labelled) {
        let m = labels.get(id);
        if (!m) {
          m = new Marker({ element: makeLabel(p.labels[id], theme, c.group), anchor: 'bottom', offset: [0, -17] }).setLngLat([c.lon, c.lat]).addTo(map);
          labels.set(id, m);
        } else {
          m.setLngLat([c.lon, c.lat]);
        }
      }

      if (p.follow != null && now - interactRef.current > 6000 && !map.isMoving()) {
        const c = motionRef.current.get(p.follow, now);
        if (c) map.easeTo({ center: [c.lon, c.lat], offset: offsetFor(p.padding), duration: 0 });
      }
    };
    raf = requestAnimationFrame(draw);
    return () => cancelAnimationFrame(raf);
  }, [ready, theme]);

  const bg = theme === 'dark' ? 'bg-[#0E1217]' : 'bg-[#EEEDE8]';
  // The bottom map controls (the OpenStreetMap attribution) sit above a bottom
  // sheet: `padding.bottom` is the part of the map the sheet covers.
  const ctrlBottom = `${Math.max(0, Math.round(padding?.bottom ?? 0))}px`;
  // maplibre's stylesheet sets `position: relative` on its container (unlayered CSS
  // beats Tailwind utilities), so the map gets its own element inside the sized box.
  return (
    <div data-testid="city-map" style={{ '--ff-ctrl-bottom': ctrlBottom }}
      className={`ff-map absolute inset-0 overflow-hidden ${bg} ${theme === 'dark' ? 'ff-dark' : ''} ${props.onMapClick ? 'ff-map-pick' : ''} ${className}`}>
      <div ref={containerRef} className="h-full w-full" />
    </div>
  );
}

export default CityMap;
