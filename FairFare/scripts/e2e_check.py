"""End-to-end smoke test of the three-tab demo against a running FairFare server.

It does what a presenter does: opens Driver tabs for Ramesh, Suresh and Mohan,
books a ride from the Rider tab at the suggested pickup, accepts the offer on
whichever Driver tab receives it, and follows the ride until it is completed.

Run (server already running):
    ../.venv/bin/python ../scripts/e2e_check.py --port 8000          (from FairFare/backend)
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time

import httpx
import websockets


async def main(port: int, timeout_s: float) -> int:
    base = f"http://127.0.0.1:{port}"
    ws_url = f"ws://127.0.0.1:{port}/ws"
    async with httpx.AsyncClient(base_url=base, timeout=60) as http:
        for _ in range(120):
            s = (await http.get("/api/session")).json()
            if not s.get("loading"):
                break
            await asyncio.sleep(1)
        print(f"session: {s['city_name']} {s['clock']}, rule {s['algorithm_name']}, "
              f"spotlight {s['spotlight']}, running {s['running']}")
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
        pickup = s["suggested_pickup"]
        drop = next(p for p in geo["places"] if p["name"] != pickup["name"])
        q = (await http.post("/api/quote", json={"pickup": pickup, "dropoff": drop})).json()
        print(f"quote: {pickup['name']} -> {drop['name']}: {q['currency']}{q['fare']:.2f}, "
              f"{q['distance_km']:.1f} km, {q['duration_min']:.0f} min")
        ride = (await http.post("/api/rides", json={"pickup": pickup, "dropoff": drop,
                                                    "rider_name": "E2E"})).json()
        rid = ride["id"]
        print(f"ride #{rid} requested")

        t0 = time.monotonic()
        accepted = None
        statuses = [ride["status"]]

        async def watch_driver(sock, pid):
            nonlocal accepted
            async for raw in sock:
                msg = json.loads(raw)
                if msg.get("type") != "persona" or accepted is not None:
                    continue
                offer = msg["driver"].get("offer")
                if offer and offer["ride_id"] == rid:
                    accepted = msg["driver"]["name"]
                    print(f"offer reached {accepted}'s Driver tab after "
                          f"{time.monotonic() - t0:.1f} s: earn {offer['earn']:.2f}, "
                          f"pickup {offer['pickup_km']:.1f} km, expires in "
                          f"{offer['expires_in_s']:.0f} s")
                    await http.post(f"/api/offers/{offer['id']}/accept")
                    return

        async def watch_rider():
            async for raw in rider:
                msg = json.loads(raw)
                if msg.get("type") == "ride" and msg["ride"]["id"] == rid:
                    st = msg["ride"]["status"]
                    if st != statuses[-1]:
                        statuses.append(st)
                        print(f"  rider tab: {st}")
                    if st in ("completed", "cancelled", "expired"):
                        return msg["ride"]

        tasks = [asyncio.create_task(watch_driver(d, p)) for d, p in zip(drivers, s["persona_ids"])]
        try:
            final = await asyncio.wait_for(watch_rider(), timeout=timeout_s)
        except asyncio.TimeoutError:
            final = (await http.get(f"/api/rides/{rid}")).json()
            print(f"timed out; ride is {final['status']}")
        for t in tasks:
            t.cancel()
        dec = (await http.get(f"/api/decisions/{final['decision_id']}")).json() \
            if final.get("decision_id") is not None else None
        for sock in drivers + [rider]:
            await sock.close()

    ok = (final["status"] == "completed" and accepted is not None and dec is not None
          and dec["spotlight"] and dec["chosen_driver_id"] in s["persona_ids"])
    if dec:
        print(f"decision: {dec['explanation']}")
        cf = dec.get("counterfactual") or {}
        print(f"other rule ({cf.get('algorithm_name')}) would have chosen {cf.get('chosen_name')}")
    print("PASS" if ok else "FAIL", "- statuses:", " -> ".join(statuses))
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--timeout", type=float, default=240.0)
    a = ap.parse_args()
    sys.exit(asyncio.run(main(a.port, a.timeout)))
