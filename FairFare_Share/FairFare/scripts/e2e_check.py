"""End-to-end smoke test of the three-tab demo against a running FairFare server.

It does what a presenter does: opens Driver tabs for Ramesh, Suresh and Mohan,
books rides from the Rider tab at the suggested pickup (next to the drivers open
in a Driver tab), accepts an offer on whichever Driver tab receives one, and
follows each ride until it is completed. Every ride competes with the whole
fleet, so a ride may go to another driver; the script checks that the offer
reaches a Driver tab exactly when the rule picks that driver.

Run (server already running):
    ../.venv/bin/python ../scripts/e2e_check.py --port 8000 --rides 3   (from FairFare/backend)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

import httpx
import websockets


async def one_ride(http, drivers, rider, s, pickup, drop, timeout_s: float) -> dict:
    """Book one ride and follow it; returns what happened."""
    ride = (await http.post("/api/rides", json={"pickup": pickup, "dropoff": drop,
                                                "rider_name": "E2E"})).json()
    rid = ride["id"]
    print(f"ride #{rid} requested at {pickup['name']} -> {drop['name']} "
          f"({ride['currency']}{ride['fare']:.2f})")
    t0 = time.monotonic()
    got = {"accepted": None}
    statuses = [ride["status"]]

    async def watch_driver(sock):
        async for raw in sock:
            msg = json.loads(raw)
            if msg.get("type") != "persona" or got["accepted"] is not None:
                continue
            offer = msg["driver"].get("offer")
            if offer and offer["ride_id"] == rid:
                got["accepted"] = msg["driver"]["id"]
                print(f"  offer reached {msg['driver']['name']}'s Driver tab after "
                      f"{time.monotonic() - t0:.1f} s: pay {offer['earn']:.2f}, pickup "
                      f"{offer['pickup_km']:.1f} km, expires in {offer['expires_in_s']:.0f} s")
                await http.post(f"/api/offers/{offer['id']}/accept")
                return

    async def watch_rider():
        async for raw in rider:
            msg = json.loads(raw)
            if msg.get("type") == "ride" and msg["ride"]["id"] == rid:
                st = msg["ride"]["status"]
                if st != statuses[-1]:
                    statuses.append(st)
                if st in ("completed", "cancelled", "expired"):
                    return msg["ride"]

    tasks = [asyncio.create_task(watch_driver(d)) for d in drivers]
    try:
        final = await asyncio.wait_for(watch_rider(), timeout=timeout_s)
    except asyncio.TimeoutError:
        final = (await http.get(f"/api/rides/{rid}")).json()
        print(f"  timed out; ride is {final['status']}")
    for t in tasks:
        t.cancel()
    dec = (await http.get(f"/api/decisions/{final['decision_id']}")).json() \
        if final.get("decision_id") is not None else None
    chosen = dec["chosen_driver_id"] if dec else None
    to_tab = chosen in s["persona_ids"]
    ok = (final["status"] == "completed" and dec is not None and dec["explanation"]
          and "spotlight" not in dec and (got["accepted"] == chosen if to_tab
                                          else got["accepted"] is None))
    print(f"  {' -> '.join(statuses)}; went to {dec['chosen_name'] if dec else '?'}"
          f"{' (a Driver tab)' if to_tab else ' (another driver)'}")
    if dec:
        print(f"  why: {dec['explanation']}")
        cf = dec.get("counterfactual") or {}
        print(f"  the other rule ({cf.get('algorithm_name')}) would have chosen "
              f"{cf.get('chosen_name')}")
    return {"ok": bool(ok), "to_tab": to_tab, "status": final["status"]}


async def main(port: int, timeout_s: float, rides: int) -> int:
    base = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws"
    async with httpx.AsyncClient(base_url=base, timeout=60) as http:
        for _ in range(120):
            s = (await http.get("/api/session")).json()
            if not s.get("loading"):
                break
            await asyncio.sleep(1)
        print(f"session: {s['city_name']} {s['clock']} (local time {s['local_start']}, "
              f"{s['timezone']}), data {s['sim_iso'][:10]}, rule {s['algorithm_name']}")
        assert not {"spotlight", "guarantee", "focus_ids"} & set(s), "old switches are back"
        await http.post("/api/session/control", json={"action": "speed", "value": 60})
        if not s["running"]:
            await http.post("/api/session/control", json={"action": "play"})

        drivers = [await websockets.connect(ws_url) for _ in s["persona_ids"]]
        for sock, pid in zip(drivers, s["persona_ids"]):
            await sock.send(json.dumps({"type": "hello", "role": "driver", "driver_id": pid}))
        rider = await websockets.connect(ws_url)
        await rider.send(json.dumps({"type": "hello", "role": "rider"}))
        await asyncio.sleep(1.0)                     # let the hellos land (manual drivers)

        geo = (await http.get(f"/api/city/{s['city']}/geo")).json()
        out = []
        for k in range(rides):
            s = (await http.get("/api/session")).json()
            pickup = s["suggested_pickup"]
            others = [p for p in geo["places"] if p["name"] != pickup["name"]]
            drop = others[(7 * k) % len(others)]
            out.append(await one_ride(http, drivers, rider, s, pickup, drop, timeout_s))
        for sock in drivers + [rider]:
            await sock.close()

    n_ok = sum(r["ok"] for r in out)
    n_tab = sum(r["to_tab"] for r in out)
    print(f"{'PASS' if n_ok == len(out) else 'FAIL'}: {n_ok}/{len(out)} rides completed "
          f"consistently; {n_tab} went to a driver open in a Driver tab")
    return 0 if n_ok == len(out) else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--timeout", type=float, default=240.0)
    ap.add_argument("--rides", type=int, default=1)
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.port, a.timeout, a.rides)))
