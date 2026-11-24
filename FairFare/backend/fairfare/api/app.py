"""FairFare HTTP API and WebSocket (CONTRACTS 7), plus the built frontend.

One live session at a time (one city, one ``LiveEngine``), shared by every
browser tab. Building a session (the warm start) runs in a worker thread with
``Session.loading = true``; the previous engine keeps serving meanwhile. A
background task advances the engine about ``tick_hz`` times a second and
broadcasts over ``/ws``.

Run:  cd FairFare/backend && ../.venv/bin/uvicorn fairfare.api.app:app --port 8000
"""
from __future__ import annotations

import asyncio
import csv
import importlib
import json
import logging
import math
import os
import re
import time
from collections import Counter
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from starlette.websockets import WebSocketDisconnect

from .. import APP_NAME, TAGLINE, paths, quiet_research_logs
from ..algorithms import registry
from ..engine.live import WEEKDAYS, EngineError, LiveEngine

LOG = logging.getLogger("fairfare.api")
# Default live city (override with FAIRFARE_CITY). New York first: it is the thesis
# scenario itself, the demo drivers behave as in the thesis story (Ramesh about
# $8.9/h against a full-time mean of $7.4/h under FairFare at the demo start), and the
# offline week at that hour shows PT/FT 0.94 (FairFare) against 1.36 (old rule).
# In Chicago the learned value table keeps Ramesh idle in his very valuable home zone
# (1 trip in 54 h), and in synthetic Bengaluru evening jams keep part-timers behind
# until late in the week (0.71 at the demo hour), so both are better second acts.
DEFAULT_PREFERENCE = ("nyc", "chicago", "bengaluru")
# the rule a new session runs: the first whose files the city has (research lab: FairFare +
# riders serves the most riders, earns more and never refuses one; docs/RESEARCH_LAB.md)
DEFAULT_RULES = ("ours_riders", "ours")
CONTROL_ACTIONS = ("play", "pause", "speed", "algorithm", "traffic", "surge", "reposition")
# the files a learned repositioning mode needs in data/models/<city>/
REPOSITION_FILES = {"rl": ("reposition.npz",),
                    "dqn": ("reposition_dqn.pt", "reposition_dqn.json")}
DEV_ORIGINS = ["http://localhost:5173", "http://127.0.0.1:5173"]
NO_CITY = ("No city bundle is built yet; build one with "
           "`python -m fairfare.cities build nyc` and restart the server.")
SAFE_ID = re.compile(r"[A-Za-z0-9_\-]+")
ROW_KEYS = ["algorithm", "name", "family", "total_value", "rate_ratio", "rate_between",
            "rate_var", "gini_rate", "util_var", "util_adj_var", "idle", "service_rate",
            "served", "rate_ft", "rate_pt", "pay_ratio", "pay_ft", "pay_pt", "pay_total"]
_STR_KEYS = {"algorithm", "name", "family"}
_INT_KEYS = {"served", "idle"}
FRAME_KEYS = ("rate_ratio", "rate_between", "value", "served", "pay_ratio")

NOT_BUILT_PAGE = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{APP_NAME}</title>
<style>body{{font-family:system-ui,sans-serif;max-width:40rem;margin:4rem auto;
padding:0 1rem;color:#111}}code{{background:#f3f4f6;padding:.15rem .35rem;
border-radius:.25rem}}</style></head>
<body><h1>{APP_NAME}</h1><p>{TAGLINE}.</p>
<p>The API is running, but the web app has not been built yet. Build it with</p>
<p><code>cd FairFare/frontend &amp;&amp; npm install &amp;&amp; npm run build</code></p>
<p>and reload this page, or run the dev server with <code>npm run dev</code> and open
<a href="http://localhost:5173">http://localhost:5173</a>.</p>
<p>API health: <a href="/api/health">/api/health</a></p></body></html>
"""


# --------------------------------------------------------------------------
# helpers
# --------------------------------------------------------------------------
def _learn_module():
    """The Learn content builder, imported lazily (another agent writes it)."""
    return importlib.import_module("fairfare.algorithms.learn")


def _clean(obj):
    """JSON-safe copy: NaN / inf become null, numpy scalars become Python."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, bool) or obj is None or isinstance(obj, str):
        return obj
    if isinstance(obj, int):
        return int(obj)
    if hasattr(obj, "item") and not isinstance(obj, (list, dict)):
        try:
            obj = obj.item()
        except (TypeError, ValueError):
            return str(obj)
        return _clean(obj)
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    return obj


def _dumps(msg) -> str:
    try:
        return json.dumps(msg, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError):
        return json.dumps(_clean(msg), separators=(",", ":"), ensure_ascii=False)


def _round_coords(c):
    if isinstance(c, (list, tuple)):
        if c and isinstance(c[0], (int, float)) and not isinstance(c[0], bool):
            return [round(float(x), 5) for x in c]
        return [_round_coords(x) for x in c]
    return c


def _cell(key: str, raw):
    if key in _STR_KEYS:
        return raw
    if raw is None:
        return None
    s = str(raw).strip()
    if s == "" or s.lower() in ("nan", "none", "null", "inf", "-inf"):
        return None
    try:
        x = float(s)
    except ValueError:
        return s
    if not math.isfinite(x):
        return None
    if key in _INT_KEYS and x.is_integer():
        return int(x)
    return x


async def _body(request: Request) -> dict:
    raw = await request.body()
    if not raw.strip():
        return {}
    try:
        data = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "The request body must be JSON.") from None
    if not isinstance(data, dict):
        raise HTTPException(400, "The request body must be a JSON object.")
    return data


def _plain_validation(exc: RequestValidationError) -> str:
    errs = exc.errors()
    if not errs:
        return "The request is not valid."
    e = errs[0]
    where = ".".join(str(x) for x in e.get("loc", ()) if x not in ("body", "path", "query"))
    msg = str(e.get("msg", "is not valid")).rstrip(".")
    return f"The value of {where or 'the request'} is not valid: {msg}."


def discover_cities() -> dict:
    """Every known city whose bundle has been built."""
    out = {}
    for cid in paths.CITY_IDS:
        b = paths.bundle_dir(cid)
        if (b / "meta.json").exists():
            out[cid] = {"bundle_path": b, "models_dir": paths.models_dir(cid)}
    return out


class Client:
    """One WebSocket connection."""

    def __init__(self, ws: WebSocket, role: str, driver_id: int | None):
        self.ws = ws
        self.role = role
        self.driver_id = driver_id
        self.lock = asyncio.Lock()
        self.alive = True

    async def send_text(self, text: str) -> None:
        if not self.alive:
            return
        try:
            async with self.lock:
                await asyncio.wait_for(self.ws.send_text(text), timeout=5.0)
        except Exception:                       # a closed or stuck tab
            self.alive = False


# --------------------------------------------------------------------------
# application state
# --------------------------------------------------------------------------
def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


class AppState:
    def __init__(self, cities, results_dir, start_engine, default_city, tick_hz,
                 frontend_dist, geocoder=None, now=None):
        from ..geocode import Geocoder

        self.now = now if now is not None else _utc_now   # the real clock (tests pin it)
        self.geocoder = geocoder if geocoder is not None else Geocoder()
        self._search: dict = {}
        cities = discover_cities() if cities is None else cities
        self.cities = {str(k): {"bundle_path": Path(v["bundle_path"]),
                                "models_dir": Path(v.get("models_dir")
                                                   or paths.models_dir(str(k)))}
                       for k, v in cities.items()}
        self.results_dir = Path(results_dir) if results_dir is not None else paths.RESULTS
        self.frontend_dist = (Path(frontend_dist) if frontend_dist is not None
                              else paths.FRONTEND_DIST)
        self.start_engine = bool(start_engine)
        self.tick_hz = float(tick_hz)
        self._meta: dict = {}
        self._geo: dict = {}
        self.runtimes: dict = {}
        self.default_city = self._pick_default(default_city)
        self.engine: LiveEngine | None = None
        self.city: str | None = None
        self.loading = False
        self.target: dict | None = None
        self.last_error: str | None = None
        self._lock = asyncio.Lock()
        self._build_task: asyncio.Task | None = None
        self._ticker: asyncio.Task | None = None
        self.clients: dict[int, Client] = {}
        self.manual_refs: Counter = Counter()
        self.learn_cache = None
        self._last_persona = 0.0
        self.reposition = "off"          # kept across restarts (where the city allows it)

    # -- cities ---------------------------------------------------------
    def meta(self, cid: str) -> dict:
        if cid not in self._meta:
            self._meta[cid] = json.loads(
                (self.cities[cid]["bundle_path"] / "meta.json").read_text())
        return self._meta[cid]

    def trained(self, cid: str) -> bool:
        mdir = self.cities[cid]["models_dir"]
        return all((mdir / f"{m}.npz").exists() for m in registry.MODEL_ALGOS)

    def default_algorithm(self, cid: str) -> str:
        """FairFare + riders where the city has its rider term, else FairFare, else
        the paper's greedy rule (needs nothing trained)."""
        mdir = self.cities[cid]["models_dir"]
        for algo in DEFAULT_RULES:
            if all((mdir / f).exists() for f in registry.get_spec(algo).required_files()):
                return algo
        return "greedy"

    def _pick_default(self, explicit) -> str | None:
        if explicit is not None and str(explicit) in self.cities:
            return str(explicit)
        if explicit is not None:
            LOG.warning("default city %r has no bundle; picking another", explicit)
        env = os.environ.get("FAIRFARE_CITY")
        if env and env in self.cities:
            return env
        for cid in DEFAULT_PREFERENCE:
            if cid in self.cities and self.trained(cid):
                return cid
        return next(iter(self.cities), None)

    def require_city(self, cid) -> str:
        if not isinstance(cid, str) or cid not in self.cities:
            known = ", ".join(self.cities) or "none"
            raise HTTPException(404, f"There is no city '{cid}'; available: {known}.")
        return cid

    def city_info(self, cid: str) -> dict:
        m = self.meta(cid)
        return {"id": cid, "name": m.get("name", cid), "country": m.get("country", ""),
                "kind": m.get("kind", "real"), "description": m.get("description", ""),
                "currency": m.get("currency", "$"), "center": list(m.get("center") or []),
                "zoom": m.get("zoom"), "n_nodes": int(m.get("n_nodes") or 0),
                "n_drivers": int((m.get("fleet") or {}).get("n_drivers") or 0),
                "limitations": list(m.get("limitations") or []),
                "source": m.get("source", ""), "source_url": m.get("source_url", ""),
                "trained": self.trained(cid)}

    def geo(self, cid: str) -> dict:
        if cid not in self._geo:
            from ..bundle import load_bundle_from_path
            b = load_bundle_from_path(self.cities[cid]["bundle_path"])
            feats = [{"type": "Feature", "properties": dict(f.get("properties") or {}),
                      "geometry": {"type": f["geometry"]["type"],
                                   "coordinates": _round_coords(f["geometry"]["coordinates"])}}
                     for f in b.zones.get("features", [])]
            nodes = [{"node_id": int(r["node_id"]), "name": str(r["name"]),
                      "lat": round(float(r["lat"]), 5), "lon": round(float(r["lon"]), 5)}
                     for r in b.nodes.to_dict("records")]
            places = [{"name": str(p["name"]), "lat": round(float(p["lat"]), 5),
                       "lon": round(float(p["lon"]), 5), "node_id": int(p["node_id"]),
                       "kind": str(p["kind"])} for p in b.places]
            m = b.meta
            self._geo[cid] = {"city": cid,
                              "zones": {"type": "FeatureCollection", "features": feats},
                              "nodes": nodes, "places": places, "center": m.get("center"),
                              "zoom": m.get("zoom"), "bbox": m.get("bbox")}
        return self._geo[cid]

    def search_city(self, cid: str):
        """The place-search view of a city (zones, places, box), cached."""
        if cid not in self._search:
            from ..bundle import load_bundle_from_path
            from ..geocode import CitySearch
            self._search[cid] = CitySearch.from_bundle(
                load_bundle_from_path(self.cities[cid]["bundle_path"]))
        return self._search[cid]

    def city_or_session(self, cid) -> str:
        if cid in (None, ""):
            cid = self.city or self.default_city
        return self.require_city(cid)

    def currency(self, cid: str) -> str:
        if cid in self.cities:
            return self.meta(cid).get("currency", "$")
        f = paths.bundle_dir(cid) / "meta.json"
        if SAFE_ID.fullmatch(cid) and f.exists():
            return json.loads(f.read_text()).get("currency", "$")
        return "$"

    # -- sessions -------------------------------------------------------
    def runtime(self, cid: str):
        """A fresh live runtime: the city's data mapped to its local time right now.

        Every session start (and restart) maps the current time again; the latest
        runtime per city is kept (``self.runtimes``).
        """
        from ..sim.adapter import load_live_runtime
        c = self.cities[cid]
        rt = load_live_runtime(cid, now=self.now(), bundle_path=c["bundle_path"],
                               models_dir=c["models_dir"])
        self.runtimes[cid] = rt
        return rt

    def has_reposition_model(self, cid: str, mode: str) -> bool:
        """The files of a learned repositioning mode exist ("off" needs none)."""
        files = REPOSITION_FILES.get(mode, ())
        return all((self.cities[cid]["models_dir"] / f).exists() for f in files)

    def _make_engine(self, cid: str, algorithm: str, speed: float,
                     reposition: str = "off") -> LiveEngine:
        if not self.has_reposition_model(cid, reposition):
            reposition = "off"
        eng = LiveEngine(self.runtime(cid), algorithm, speed=speed, reposition="off")
        if reposition != "off":
            try:
                eng.set_reposition(reposition)
            except EngineError:
                pass
        return eng

    async def _build(self, cid: str, algorithm: str | None = None,
                     speed: float | None = None) -> LiveEngine:
        async with self._lock:
            prev = self.engine
            if algorithm is None:
                algorithm = (prev.algo_id if prev is not None and self.city == cid
                             else self.default_algorithm(cid))
            if speed is None:
                speed = prev.speed if prev is not None else 10.0
            self.loading = True
            self.target = {"city": cid, "algorithm": algorithm, "speed": float(speed)}
            await self.broadcast_session()
            try:
                eng = await asyncio.to_thread(self._make_engine, cid, algorithm, float(speed),
                                              self.reposition)
            finally:
                self.loading = False
                self.target = None
            self.engine, self.city, self.last_error = eng, cid, None
            for v in list(self.manual_refs):
                if 0 <= v < eng.n:
                    eng.set_manual(v, True)
            if self.start_engine:
                eng.play()
            await self.broadcast_session()
            return eng

    async def build(self, cid: str, algorithm: str | None = None,
                    speed: float | None = None) -> LiveEngine:
        task = asyncio.create_task(self._build(cid, algorithm, speed))
        self._build_task = task
        try:
            return await asyncio.shield(task)
        except BaseException:
            await self.broadcast_session()
            raise

    async def _build_quietly(self, cid: str) -> None:
        try:
            await self._build(cid)
        except Exception as e:                  # logged; endpoints report it
            self.last_error = f"The live session for {cid} could not start: {e}"
            LOG.exception("building the %s session failed", cid)

    def begin_default_build(self) -> None:
        if self.default_city is not None:
            self._build_task = asyncio.create_task(self._build_quietly(self.default_city))

    async def ensure_engine(self) -> LiveEngine:
        if self.engine is not None:
            return self.engine
        if self.default_city is None:
            raise HTTPException(503, NO_CITY)
        task = self._build_task
        if task is None or task.done():
            task = asyncio.create_task(self._build_quietly(self.default_city))
            self._build_task = task
        await asyncio.shield(task)
        if self.engine is None:
            raise HTTPException(503, self.last_error or "The live session could not start.")
        return self.engine

    def placeholder_session(self) -> dict | None:
        """Session while the engine is still warming up: already the local time."""
        from ..sim.adapter import live_window

        tgt = self.target or {}
        cid = tgt.get("city") or self.default_city
        if cid is None:
            return None
        m = self.meta(cid)
        algo = tgt.get("algorithm") or self.default_algorithm(cid)
        base = int((m.get("fleet") or {}).get("n_drivers") or 0)
        win = live_window(m, self.now())
        t = round(win.start_t, 1)
        when = datetime.fromisoformat(win.start) + timedelta(seconds=win.start_t)
        return {"city": cid, "city_name": m.get("name", cid), "algorithm": algo,
                "algorithm_name": registry.algorithm_name(algo),
                "speed": float(tgt.get("speed") or 10.0), "running": False,
                "loading": bool(self.loading), "t": t,
                "clock": f"{WEEKDAYS[when.weekday()]} {when.hour:02d}:{when.minute:02d}",
                "sim_iso": when.isoformat(timespec="seconds"),
                "currency": m.get("currency", "$"), "traffic": 1.0, "surge": 1.0,
                "persona_ids": [base, base + 1, base + 2], "demo_start_t": t,
                "n_drivers": base + 3, "dispatch_interval_s": LiveEngine.dispatch_interval_s,
                "offer_timeout_s": LiveEngine.offer_timeout_s, "suggested_pickup": None,
                "driver_share": float((m.get("tariff") or {}).get(
                    "driver_share", LiveEngine.default_driver_share)),
                "timezone": win.timezone, "local_start": win.local,
                "data_window": [win.start, win.end],
                "reposition": self.placeholder_reposition(cid)}

    def placeholder_reposition(self, cid: str) -> dict:
        from ..reposition import core as RC
        have = {m: self.has_reposition_model(cid, m) for m in RC.LIVE_MODES}
        mode = self.reposition if have.get(self.reposition) else "off"
        return {"mode": mode, "trained": any(have[m] for m in RC.LEARNED_MODES),
                "model": None,
                "modes": [{"id": m, "name": RC.MODE_NAMES[m], "available": have[m]}
                          for m in RC.LIVE_MODES]}

    def session_payload(self) -> dict | None:
        if self.engine is None:
            return self.placeholder_session()
        s = self.engine.session()
        s["city"] = self.city
        s["loading"] = bool(self.loading)
        return s

    # -- manual drivers -------------------------------------------------
    def add_manual(self, v: int) -> None:
        self.manual_refs[v] += 1
        if self.engine is not None and 0 <= v < self.engine.n:
            self.engine.set_manual(v, True)

    def remove_manual(self, v: int) -> None:
        self.manual_refs[v] -= 1
        if self.manual_refs[v] > 0:
            return
        del self.manual_refs[v]
        if self.engine is not None and 0 <= v < self.engine.n:
            self.engine.set_manual(v, False)

    # -- broadcasting ---------------------------------------------------
    async def broadcast(self, msg, role: str | None = None) -> None:
        if not self.clients:
            return
        text = _dumps(msg)
        targets = [c for c in self.clients.values() if role is None or c.role == role]
        await asyncio.gather(*(c.send_text(text) for c in targets))
        for key, c in list(self.clients.items()):
            if not c.alive:
                self.clients.pop(key, None)

    async def broadcast_session(self) -> None:
        if not self.clients:
            return
        s = self.session_payload()
        if s is not None:
            await self.broadcast({"type": "session", "session": s})

    async def flush_rides(self) -> None:
        if self.engine is None:
            return
        for ride in self.engine.drain_ride_updates():
            await self.broadcast({"type": "ride", "ride": ride})

    async def pump(self, real_dt: float = 0.0, personas: bool | None = None,
                   metrics: bool | None = None) -> None:
        """Advance the engine and broadcast one frame (the ticker calls this)."""
        eng = self.engine
        if eng is None:
            return
        was_running = eng.running
        eng.advance(real_dt)
        await self.broadcast(eng.tick(include_metrics=metrics))
        await self.flush_rides()
        now = time.monotonic()
        if personas or (personas is None and now - self._last_persona >= 0.5):
            self._last_persona = now
            for c in list(self.clients.values()):
                if c.role == "driver" and c.driver_id is not None and c.driver_id < eng.n:
                    await c.send_text(_dumps({"type": "persona",
                                              "driver": eng.persona(c.driver_id)}))
        if eng.running != was_running:
            await self.broadcast_session()

    async def ticker(self) -> None:
        period = 1.0 / max(self.tick_hz, 0.1)
        last = time.monotonic()
        while True:
            await asyncio.sleep(period)
            now = time.monotonic()
            dt = min(max(now - last, 0.0), 1.0)
            last = now
            try:
                await self.pump(dt)
            except Exception:
                LOG.exception("live tick failed")

    # -- offline results ------------------------------------------------
    def _results_path(self, cid: str, name: str) -> Path:
        if not SAFE_ID.fullmatch(cid or ""):
            raise HTTPException(404, f"There are no results for city '{cid}'.")
        return self.results_dir / cid / name

    def frames(self, cid: str, algo: str) -> dict:
        if not SAFE_ID.fullmatch(algo or ""):
            raise HTTPException(400, f"'{algo}' is not an algorithm id.")
        f = self._results_path(cid, f"frames_{algo}.json")
        if not f.exists():
            raise HTTPException(404, f"No offline results for '{algo}' in {cid} yet; run "
                                     f"`python -m fairfare.experiments {cid}` first.")
        return json.loads(f.read_text())

    def compare(self, cid: str, a: str, b: str) -> dict:
        fa, fb = self.frames(cid, a), self.frames(cid, b)
        by_h = {int(fr["h"]): fr for fr in fb.get("frames", [])}
        frames = []
        for fr in fa.get("frames", []):
            other = by_h.get(int(fr["h"]))
            if other is None:
                continue
            frames.append({"h": int(fr["h"]), "a": {k: fr.get(k) for k in FRAME_KEYS},
                           "b": {k: other.get(k) for k in FRAME_KEYS}})
        name = lambda f, x: f.get("name") or registry.algorithm_name(x)  # noqa: E731
        return _clean({"city": cid, "currency": self.currency(cid), "a": a, "b": b,
                       "a_name": name(fa, a), "b_name": name(fb, b),
                       "hours": int(fa.get("hours", 168)), "frames": frames,
                       "scatter": {"a": fa.get("scatter", []), "b": fb.get("scatter", [])},
                       "summary": {"a": fa.get("row"), "b": fb.get("row")}})

    def results(self, cid: str) -> dict:
        f = self._results_path(cid, "methods.csv")
        if not f.exists():
            raise HTTPException(404, f"No offline results for {cid} yet; run "
                                     f"`python -m fairfare.experiments {cid}` first.")
        with open(f, newline="") as fh:
            rows = [{k: _cell(k, row.get(k)) for k in ROW_KEYS} for row in csv.DictReader(fh)]
        sf = self._results_path(cid, "summary.json")
        summary = json.loads(sf.read_text()) if sf.exists() else {}
        return _clean({"city": cid, "currency": self.currency(cid),
                       "created": summary.get("created"), "rows": rows,
                       "notes": list(summary.get("notes") or []),
                       "research_reference": summary.get("research_reference")})


# --------------------------------------------------------------------------
# the app
# --------------------------------------------------------------------------
def create_app(cities=None, results_dir=None, start_engine: bool = True,
               default_city: str | None = None, tick_hz: float = 5.0,
               frontend_dist=None, geocoder=None, now=None) -> FastAPI:
    """The FairFare server. `cities` maps id -> {"bundle_path", "models_dir"};
    by default every built bundle in ``data/bundles`` is served. `geocoder`
    (a ``fairfare.geocode.Geocoder``) answers place search; tests pass a fake.
    `now()` is the wall clock live sessions start from (an aware datetime; the
    real clock by default): each session starts at its city's local time."""
    quiet_research_logs()
    state = AppState(cities, results_dir, start_engine, default_city, tick_hz, frontend_dist,
                     geocoder=geocoder, now=now)

    @asynccontextmanager
    async def lifespan(_app):
        if state.start_engine:
            state.begin_default_build()
            state._ticker = asyncio.create_task(state.ticker())
        try:
            yield
        finally:
            for task in (state._ticker, state._build_task):
                if task is not None and not task.done():
                    task.cancel()

    app = FastAPI(title=APP_NAME, description=TAGLINE, lifespan=lifespan)
    app.state.fairfare = state
    app.add_middleware(CORSMiddleware, allow_origins=DEV_ORIGINS, allow_credentials=False,
                       allow_methods=["*"], allow_headers=["*"])

    @app.exception_handler(EngineError)
    async def _engine_error(_request, exc: EngineError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request, exc: RequestValidationError):
        return JSONResponse({"detail": _plain_validation(exc)}, status_code=400)

    def _model_missing(e: FileNotFoundError, algo: str, cid: str | None) -> HTTPException:
        where = f" for {cid}" if cid else ""
        city = cid or "<city>"
        if "rider term" in str(e):
            return HTTPException(409, f"The '{algo}' rule needs its rider term{where}; "
                                      f"compute it with `python -m fairfare.training {city} "
                                      f"--rider-term` (after training the city).")
        return HTTPException(409, f"The '{algo}' rule needs a trained model{where}; train "
                                  f"it with `python -m fairfare.training {city}`.")

    # -- basics ---------------------------------------------------------
    @app.get("/api/health")
    async def health():
        return {"ok": True, "app": APP_NAME}

    @app.get("/api/cities")
    async def list_cities():
        return [state.city_info(c) for c in state.cities]

    @app.get("/api/city/{city_id}/geo")
    async def city_geo(city_id: str):
        return state.geo(state.require_city(city_id))

    # -- place search (city places + OpenStreetMap via Photon) ----------
    @app.get("/api/search")
    async def search(q: str = "", city: str | None = None, limit: int = 8):
        cid = state.city_or_session(city)
        return await asyncio.to_thread(state.geocoder.search, state.search_city(cid), q,
                                       max(1, min(int(limit), 20)))

    @app.get("/api/reverse")
    async def reverse(lat: str, lon: str, city: str | None = None):
        cid = state.city_or_session(city)
        try:
            la, lo = float(lat), float(lon)
        except ValueError:
            raise HTTPException(400, "lat and lon must be numbers.") from None
        if not (math.isfinite(la) and math.isfinite(lo) and -90 <= la <= 90
                and -180 <= lo <= 180):
            raise HTTPException(400, "That is not a valid position.")
        return await asyncio.to_thread(state.geocoder.reverse, state.search_city(cid), la, lo)

    @app.get("/api/algorithms")
    async def algorithms(city: str | None = None):
        cid = state.require_city(city) if city is not None else (state.city
                                                                 or state.default_city)
        mdir = state.cities[cid]["models_dir"] if cid in state.cities else None
        return registry.list_algorithms(mdir)

    # -- session --------------------------------------------------------
    @app.get("/api/session")
    async def get_session():
        if state.engine is None:
            if state.default_city is None:
                raise HTTPException(503, NO_CITY)
            if state.loading:
                return state.placeholder_session()
            await state.ensure_engine()
        return state.session_payload()

    @app.post("/api/session")
    async def post_session(request: Request):
        if not state.cities:
            raise HTTPException(503, NO_CITY)
        body = await _body(request)
        cid = state.require_city(body.get("city") or state.city or state.default_city)
        algo = body.get("algorithm")
        if algo is not None:
            if not isinstance(algo, str):
                raise HTTPException(400, "The algorithm must be an id such as 'ours'.")
            try:
                spec = registry.get_spec(algo)
            except KeyError:
                raise HTTPException(400, f"Unknown algorithm '{algo}'.") from None
            if spec.factory is None:
                raise HTTPException(400, f"Algorithm '{algo}' is declared but not built yet.")
        speed = body.get("speed")
        if speed is not None:
            if isinstance(speed, bool) or not isinstance(speed, (int, float)) \
                    or not 0 < float(speed) <= 3600:
                raise HTTPException(400, "Speed must be a number between 0 and 3600.")
        repo = body.get("reposition")
        if repo is not None:
            from ..reposition.core import LIVE_MODES as REPO_MODES
            if repo not in REPO_MODES:
                raise HTTPException(400, f"Repositioning must be one of "
                                         f"{', '.join(REPO_MODES)}.")
            state.reposition = repo
        try:
            await state.build(cid, algo, None if speed is None else float(speed))
        except FileNotFoundError as e:
            raise _model_missing(e, algo or state.default_algorithm(cid), cid) from None
        except EngineError as e:
            raise HTTPException(e.status, str(e)) from None
        return state.session_payload()

    @app.post("/api/session/control")
    async def control(request: Request):
        eng = await state.ensure_engine()
        body = await _body(request)
        action, value = body.get("action"), body.get("value")
        if action == "play":
            eng.play()
        elif action == "pause":
            eng.pause()
        elif action == "speed":
            eng.set_speed(value)
        elif action == "algorithm":
            if not isinstance(value, str):
                raise HTTPException(400, "The algorithm must be an id such as 'ours'.")
            try:
                eng.set_algorithm(value)
            except FileNotFoundError as e:
                raise _model_missing(e, value, state.city) from None
        elif action == "traffic":
            eng.set_traffic(value)
        elif action == "surge":
            eng.set_surge(value)
        elif action == "reposition":
            eng.set_reposition(value)
            state.reposition = eng.repo_mode
        else:
            raise HTTPException(400, f"Unknown action '{action}'; use one of "
                                     f"{', '.join(CONTROL_ACTIONS)}.")
        await state.broadcast_session()
        return state.session_payload()

    # -- riders ---------------------------------------------------------
    @app.post("/api/quote")
    async def quote(request: Request):
        eng = await state.ensure_engine()
        body = await _body(request)
        return eng.quote(body.get("pickup"), body.get("dropoff"))

    @app.post("/api/rides")
    async def create_ride(request: Request):
        eng = await state.ensure_engine()
        body = await _body(request)
        name = body.get("rider_name")
        if name is not None and not isinstance(name, str):
            raise HTTPException(400, "The rider name must be text.")
        ride = eng.request_ride(body.get("pickup"), body.get("dropoff"), name)
        await state.flush_rides()
        return ride

    @app.get("/api/rides/{ride_id}")
    async def get_ride(ride_id: str):
        return (await state.ensure_engine()).ride(ride_id)

    @app.post("/api/rides/{ride_id}/cancel")
    async def cancel_ride(ride_id: str):
        ride = (await state.ensure_engine()).cancel_ride(ride_id)
        await state.flush_rides()
        return ride

    # -- drivers --------------------------------------------------------
    @app.get("/api/drivers")
    async def all_drivers():
        return (await state.ensure_engine()).drivers()

    @app.get("/api/suggestions")
    async def suggestions(lat: str, lon: str, limit: int = 4):
        try:
            la, lo = float(lat), float(lon)
        except ValueError:
            raise HTTPException(400, "lat and lon must be numbers.") from None
        if not (math.isfinite(la) and math.isfinite(lo)):
            raise HTTPException(400, "That is not a valid position.")
        return (await state.ensure_engine()).suggestions(la, lo, max(1, min(int(limit), 8)))

    @app.get("/api/drivers/personas")
    async def personas():
        return (await state.ensure_engine()).personas()

    @app.get("/api/drivers/{driver_id}")
    async def driver(driver_id: str):
        return (await state.ensure_engine()).persona(driver_id)

    @app.post("/api/drivers/{driver_id}/online")
    async def driver_online(driver_id: str, request: Request):
        eng = await state.ensure_engine()
        body = await _body(request)
        online = body.get("online")
        if not isinstance(online, bool):
            raise HTTPException(400, "Send {\"online\": true} or {\"online\": false}.")
        p = eng.set_online(driver_id, online)
        await state.flush_rides()
        return p

    @app.post("/api/offers/{offer_id}/accept")
    async def accept_offer(offer_id: str):
        p = (await state.ensure_engine()).accept_offer(offer_id)
        await state.flush_rides()
        return p

    @app.post("/api/offers/{offer_id}/decline")
    async def decline_offer(offer_id: str):
        p = (await state.ensure_engine()).decline_offer(offer_id)
        await state.flush_rides()
        return p

    @app.get("/api/decisions/{decision_id}")
    async def decision(decision_id: str):
        return (await state.ensure_engine()).decision(decision_id)

    # -- repositioning --------------------------------------------------
    @app.get("/api/repositioning")
    async def repositioning(limit: int = 40):
        return _clean((await state.ensure_engine()).reposition_view(max(1, min(limit, 200))))

    @app.get("/api/repositioning/decisions/{decision_id}")
    async def reposition_decision(decision_id: str):
        return _clean((await state.ensure_engine()).reposition_decision(decision_id))

    @app.get("/api/repositioning/results/{city_id}")
    async def reposition_results(city_id: str):
        f = state._results_path(city_id, "repositioning.json")
        if not f.exists():
            raise HTTPException(404, f"No repositioning results for {city_id} yet; run "
                                     f"`python -m fairfare.reposition.experiments {city_id}`.")
        return _clean(json.loads(f.read_text()))

    # -- offline results, learn, stories --------------------------------
    @app.get("/api/compare/{city_id}")
    async def compare(city_id: str, a: str = "kang", b: str = "ours"):
        return state.compare(city_id, a, b)

    @app.get("/api/results/{city_id}")
    async def results(city_id: str):
        return state.results(city_id)

    @app.get("/api/learn")
    async def learn():
        if state.learn_cache is not None:
            return state.learn_cache
        try:
            mod = _learn_module()
        except ModuleNotFoundError as e:
            if (e.name or "").startswith("fairfare.algorithms"):
                raise HTTPException(503, "The Learn content is not built yet "
                                         "(fairfare.algorithms.learn is missing).") from None
            raise
        build = getattr(mod, "build_learn", None)
        if build is None:
            raise HTTPException(503, "The Learn content is not built yet "
                                     "(build_learn() is missing).")
        state.learn_cache = _clean(await asyncio.to_thread(build))
        return state.learn_cache

    @app.post("/api/scenario/{name}")
    async def scenario(name: str):
        eng = await state.ensure_engine()
        story = eng.story(name)
        await state.broadcast({"type": "story", "story": story})
        await state.broadcast_session()
        await state.flush_rides()
        return story

    # -- websocket ------------------------------------------------------
    @app.websocket("/ws")
    async def ws_endpoint(ws: WebSocket):
        await ws.accept()
        try:
            hello = await asyncio.wait_for(ws.receive_json(), timeout=60.0)
        except Exception:
            try:
                await ws.close(code=1008)
            except Exception:
                pass
            return
        hello = hello if isinstance(hello, dict) else {}
        role = hello.get("role") if hello.get("role") in ("rider", "driver", "control") \
            else "control"
        driver_id = None
        if role == "driver":
            try:
                driver_id = int(hello.get("driver_id"))
            except (TypeError, ValueError):
                driver_id = None
            if driver_id is not None and driver_id < 0:
                driver_id = None
        client = Client(ws, role, driver_id)
        key = id(client)
        state.clients[key] = client
        if driver_id is not None:
            state.add_manual(driver_id)
        try:
            s = state.session_payload()
            if s is not None:
                await client.send_text(_dumps({"type": "session", "session": s}))
            eng = state.engine
            if driver_id is not None and eng is not None and driver_id < eng.n:
                await client.send_text(_dumps({"type": "persona",
                                               "driver": eng.persona(driver_id)}))
            while True:
                msg = await ws.receive()
                if msg.get("type") == "websocket.disconnect":
                    break
        except WebSocketDisconnect:
            pass
        except Exception:
            LOG.debug("websocket closed", exc_info=True)
        finally:
            client.alive = False
            state.clients.pop(key, None)
            if driver_id is not None:
                state.remove_manual(driver_id)

    # -- frontend (registered last: it catches every other GET) ---------
    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        head = full_path.split("/", 1)[0]
        if head in ("api", "ws"):
            raise HTTPException(404, f"There is no endpoint /{full_path}.")
        dist = state.frontend_dist
        index = dist / "index.html"
        if not index.is_file():
            return HTMLResponse(NOT_BUILT_PAGE)
        if full_path:
            try:
                root = dist.resolve()
                f = (dist / full_path).resolve()
                if f.is_file() and root in f.parents:
                    return FileResponse(f)
            except (OSError, ValueError):
                pass
            if head == "assets":
                raise HTTPException(404, f"There is no file /{full_path}.")
        return FileResponse(index)

    return app


app = create_app()
