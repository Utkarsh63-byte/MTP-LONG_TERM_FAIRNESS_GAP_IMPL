// React glue: the backend (live server or mock), the live store and hooks.

import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
import { createStore } from './store';

const Ctx = createContext(null);

export function BackendProvider({ backend, mode, reason = null, children }) {
  const store = useMemo(() => createStore(), [backend]);
  const value = useMemo(
    () => ({ backend, store, mode: mode ?? (backend?.kind === 'mock' ? 'mock' : 'live'), reason }),
    [backend, store, mode, reason],
  );
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

function useCtx() {
  const c = useContext(Ctx);
  if (!c) throw new Error('BackendProvider is missing');
  return c;
}

export const useBackend = () => useCtx().backend;
export const useStoreApi = () => useCtx().store;
export function useMode() {
  const { mode, reason } = useCtx();
  return { mode, reason, isMock: mode === 'mock' };
}

/** Read a slice of the live store; re-renders only when the slice changes. */
export function useLiveState(selector) {
  const store = useStoreApi();
  const get = useCallback(() => selector(store.getState()), [store, selector]);
  return useSyncExternalStore(store.subscribe, get, get);
}

const selSession = (s) => s.session;
const selConnection = (s) => s.connection;
export const useLiveSession = () => useLiveState(selSession);
export const useConnection = () => useLiveState(selConnection);

/** Open the live connection for this tab and feed the store. */
export function useLive(role, driverId = null, enabled = true) {
  const backend = useBackend();
  const store = useStoreApi();
  useEffect(() => {
    if (!enabled || (role === 'driver' && driverId == null)) return undefined;
    const conn = backend.connect(role, driverId);
    const d = store.dispatch;
    const offs = [
      conn.on('status', (m) => d({ type: 'connection', status: m.status })),
      conn.on('session', (m) => d({ type: 'session', session: m.session })),
      conn.on('tick', (m) => d({ ...m, type: 'tick', at: performance.now() })),
      conn.on('ride', (m) => d({ type: 'ride', ride: m.ride })),
      conn.on('persona', (m) => d({ type: 'persona', driver: m.driver })),
      conn.on('story', (m) => d({ type: 'story', story: m.story })),
    ];
    return () => {
      offs.forEach((off) => off());
      conn.close();
    };
  }, [backend, store, role, driverId, enabled]);
}

/** Generic loader: {data, error, loading, reload}. */
export function useAsync(fn, deps) {
  const [state, setState] = useState({ data: undefined, error: null, loading: true });
  const [nonce, setNonce] = useState(0);
  const fnRef = useRef(fn);
  fnRef.current = fn;
  useEffect(() => {
    let alive = true;
    setState((s) => ({ data: s.data, error: null, loading: true }));
    Promise.resolve()
      .then(() => fnRef.current())
      .then(
        (data) => { if (alive) setState({ data, error: null, loading: false }); },
        (error) => { if (alive) setState({ data: undefined, error, loading: false }); },
      );
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, nonce]);
  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

/** The live session: from the store (WebSocket) or loaded once over REST. */
export function useSession() {
  const backend = useBackend();
  const store = useStoreApi();
  const session = useLiveSession();
  const [error, setError] = useState(null);
  const [nonce, setNonce] = useState(0);
  useEffect(() => {
    let alive = true;
    backend.session().then(
      (s) => { if (alive) { setError(null); if (!store.getState().session || s.loading !== store.getState().session.loading) store.dispatch({ type: 'session', session: s }); } },
      (e) => { if (alive && !store.getState().session) setError(e); },
    );
    return () => { alive = false; };
  }, [backend, store, nonce]);
  // while a session is being built, poll until it is ready (the socket also says so)
  useEffect(() => {
    if (!session?.loading) return undefined;
    const id = setInterval(() => {
      backend.session().then((s) => store.dispatch({ type: 'session', session: s }), () => {});
    }, 800);
    return () => clearInterval(id);
  }, [backend, store, session?.loading]);
  const retry = useCallback(() => setNonce((n) => n + 1), []);
  return { session, error: session ? null : error, retry };
}

const geoCache = new WeakMap();
/** City geometry (zones, nodes, places), cached per backend and city. */
export function useCityGeo(cityId) {
  const backend = useBackend();
  return useAsync(() => {
    if (!cityId) return Promise.resolve(null);
    let m = geoCache.get(backend);
    if (!m) { m = new Map(); geoCache.set(backend, m); }
    if (!m.has(cityId)) {
      const p = backend.cityGeo(cityId);
      m.set(cityId, p);
      p.catch(() => m.delete(cityId));
    }
    return m.get(cityId);
  }, [backend, cityId]);
}

/** Re-render every `ms` milliseconds (countdowns, clocks). */
export function useNow(ms = 250, enabled = true) {
  const [now, setNow] = useState(() => performance.now());
  useEffect(() => {
    if (!enabled) return undefined;
    const id = setInterval(() => setNow(performance.now()), ms);
    return () => clearInterval(id);
  }, [ms, enabled]);
  return now;
}

/** Keep `?mock=1` on links when demo mode was asked for in the URL. */
export function useHref() {
  const { mode, reason } = useMode();
  return useCallback((path) => {
    if (mode !== 'mock' || reason !== 'requested') return path;
    return path.includes('?') ? `${path}&mock=1` : `${path}?mock=1`;
  }, [mode, reason]);
}
