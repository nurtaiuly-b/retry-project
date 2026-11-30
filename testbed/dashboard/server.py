"""Web page for the testbed: two identical shops side by side.

    open http://localhost:8080

Shop A = gateway,   orders,   inventory,   payment
Shop B = b-gateway, b-orders, b-inventory, b-payment   (an identical copy)

One click = one 30-second run of a scenario from runner/scenarios.py:
  * the SAME users (same seeded arrival times) are sent to BOTH shops at the same moment;
  * shop A uses one retry policy, shop B another one;
  * the failure (slow / broken inventory) hits both shops at the same moment.
Every 0.5 s the live numbers are read from /stats of all 8 services.
At the end the run is summarised with the same metrics as the experiments.
"""
import asyncio
import os
import time
from collections import defaultdict, deque

import aiohttp
from aiohttp import web

from runner.loadgen import arrival_times
from runner.scenarios import POLICIES, SCENARIOS

LANES = {
    "A": {"gateway": "http://gateway:8000", "orders": "http://orders:8000",
          "inventory": "http://inventory:8000", "payment": "http://payment:8000"},
    "B": {"gateway": "http://b-gateway:8000", "orders": "http://b-orders:8000",
          "inventory": "http://b-inventory:8000", "payment": "http://b-payment:8000"},
}
USER_TIMEOUT_S = 2.0       # a user waits 2 s, then gives up (same as the experiments)
SAMPLE_S = 0.5             # live numbers are refreshed twice a second
SEED = 1000                # same workload as repetition 0 of the experiments
NORMAL_CAPACITY = 100.0    # inventory: 4 workers / 40 ms = 100 requests per second
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")


class Lab:
    def __init__(self):
        self.run_id = 0
        self.status = "idle"          # idle | preparing | running | finishing | done
        self.message = "Click one of the stories"
        self.params = {}
        self.t0 = 0.0
        self.duration = 30
        self.overload = (0, 0)
        self.sent = []                # send times of users (same for both shops)
        self.outcomes = {"A": [], "B": []}    # (send time, ok, completion time), seconds from start
        self.samples = []             # one per 0.5 s while a run is going: for the charts
        self.live = {"A": None, "B": None}
        self.summary = None
        self.snaps = {"A": deque(maxlen=6), "B": deque(maxlen=6)}
        self.cfg = {"A": {}, "B": {}}

    def elapsed(self):
        if self.status in ("running", "finishing"):
            return min(self.duration, time.time() - self.t0)
        return self.duration if self.status == "done" else 0.0


# ------------------------------------------------------------------ talking to the services
async def get_stats(session, url):
    try:
        async with session.get(url + "/stats", timeout=aiohttp.ClientTimeout(total=0.5)) as r:
            return await r.json()
    except Exception:
        return None


async def lane_stats(app, lane):
    names = list(LANES[lane])
    res = await asyncio.gather(*(get_stats(app["session"], LANES[lane][n]) for n in names))
    return dict(zip(names, res))


async def configure(app, lane, changes, only=None):
    lab, session = app["lab"], app["session"]

    async def one(name, url):
        body = changes if (only is None or name in only) else {}
        try:
            async with session.post(url + "/admin/config", json=body,
                                    timeout=aiohttp.ClientTimeout(total=2)) as r:
                lab.cfg[lane][name] = await r.json()
        except Exception:
            pass

    await asyncio.gather(*(one(n, u) for n, u in LANES[lane].items()))


async def reset_all(app):
    async def one(url):
        try:
            async with app["session"].post(url + "/admin/reset", timeout=aiohttp.ClientTimeout(total=2)):
                pass
        except Exception:
            pass

    await asyncio.gather(*(one(u) for lane in LANES.values() for u in lane.values()))


async def wait_until_quiet(app, limit_s=25):
    """Old requests (and their retries) may still be running: wait until every queue is empty."""
    quiet = 0
    end = time.time() + limit_s
    while time.time() < end:
        busy = False
        for lane in LANES:
            for s in (await lane_stats(app, lane)).values():
                if s and (s["queued"] or s["in_flight"]):
                    busy = True
        quiet = 0 if busy else quiet + 1
        if quiet >= 2:
            return
        await asyncio.sleep(0.3)


# ------------------------------------------------------------------ one run
async def user_request(app, lane, send_t, rid):
    lab = app["lab"]
    try:
        async with app["session"].get(LANES[lane]["gateway"] + "/work",
                                      timeout=aiohttp.ClientTimeout(total=USER_TIMEOUT_S)) as r:
            await r.read()
            ok = r.status == 200
    except (asyncio.TimeoutError, aiohttp.ClientError):
        ok = False
    if lab.run_id == rid:
        lab.outcomes[lane].append((send_t, ok, time.time() - lab.t0))


async def apply_event(app, rid, at, service, changes):
    lab = app["lab"]
    await asyncio.sleep(max(0.0, lab.t0 + at - time.time()))
    if lab.run_id != rid:
        return
    await asyncio.gather(*(configure(app, lane, changes, only={service}) for lane in LANES))


async def run_scenario(app, rid, scenario, pol_a, pol_b, delay_ms):
    lab = app["lab"]
    sc = SCENARIOS[scenario]
    lab.status = "preparing"
    lab.message = "Preparing the shops: waiting for old requests to finish..."
    await wait_until_quiet(app)
    for lane, pol in (("A", pol_a), ("B", pol_b)):
        await configure(app, lane, {"policy": pol, "feedback_delay_ms": float(delay_ms),
                                    "capacity_factor": 1.0, "error_rate": 0.0})
    await asyncio.sleep(1.0)
    await reset_all(app)
    if lab.run_id != rid:
        return
    for lane in LANES:
        lab.snaps[lane].clear()
    lab.t0 = time.time()
    lab.status = "running"
    lab.message = ""
    events = [asyncio.create_task(apply_event(app, rid, at, svc, ch)) for at, svc, ch in sc["events"]]
    users = []
    for send_t in arrival_times(sc["phases"], SEED):
        wait = lab.t0 + send_t - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        if lab.run_id != rid:
            return
        lab.sent.append(send_t)
        for lane in LANES:
            users.append(asyncio.create_task(user_request(app, lane, send_t, rid)))
    await asyncio.sleep(max(0.0, lab.t0 + lab.duration - time.time()))
    lab.status = "finishing"
    lab.message = "Waiting for the last customers..."
    await asyncio.gather(*users, *events, return_exceptions=True)
    if lab.run_id != rid:
        return
    lab.summary = await summarize(app)
    lab.status = "done"
    lab.message = ""


async def summarize(app):
    lab = app["lab"]
    a0, a1 = lab.overload
    out = {}
    for lane in LANES:
        outs = lab.outcomes[lane]
        n = len(outs)
        ok = sum(1 for o in outs if o[1])
        bad = [o for o in outs if a0 <= o[0] < a1]
        per_sec = defaultdict(lambda: [0, 0])
        for send_t, good, _ in outs:
            per_sec[int(send_t)][0] += good
            per_sec[int(send_t)][1] += 1

        def sec_rate(s):
            done, total = per_sec[s]
            return done / total if total else 1.0

        recovery = None    # seconds after the problem until success >= 95 % for 3 s in a row
        for s in range(int(a1), lab.duration - 2):
            if all(sec_rate(s + i) >= 0.95 for i in range(3)):
                recovery = s - int(a1)
                break
        stats = await lane_stats(app, lane)
        inv = (stats.get("inventory") or {}).get("stats", {}).get("received", 0)
        retries = sum(c["retries"] for s in stats.values() if s for c in s.get("clients", {}).values())
        peak = max((smp[lane]["inv_received"] for smp in lab.samples if smp.get(lane)), default=0)
        out[lane] = {
            "users": n, "served": ok,
            "success": ok / n if n else 0.0,
            "bad_success": sum(1 for o in bad if o[1]) / len(bad) if bad else 0.0,
            "recovery_s": recovery,
            "amplification": inv / n if n else 0.0,
            "retries": retries,
            "peak_load": peak / NORMAL_CAPACITY,
        }
    return out


# ------------------------------------------------------------------ live numbers
def _counters(stats):
    c = {}
    for name, s in stats.items():
        if not s:
            continue
        c[f"{name}.received"] = s["stats"]["received"]
        c[f"{name}.rejected"] = s["stats"]["rejected_queue_full"] + s["stats"]["rejected_queue_timeout"]
        c[f"{name}.errors"] = s["stats"]["injected_errors"] + s["stats"]["downstream_failures"]
        c[f"{name}.retries"] = sum(cl["retries"] for cl in s.get("clients", {}).values())
    return c


def _status(live, lab):
    if live["sent_rate"] < 0.5 and lab.status not in ("running", "finishing"):
        return "idle"
    inv = live["services"]["inventory"]
    if not inv:
        return "down"
    if live["amplification"] >= 2.0 and live["inv_received"] > 1.3 * live["inv_capacity"]:
        return "storm"
    if inv["load"] >= 0.5 or inv["rejected"] > 1:
        return "overload"
    if live["success_now"] is not None and live["success_now"] < 0.95:
        return "errors"
    return "normal"


async def sampler(app):
    lab = app["lab"]
    while True:
        t = time.time()
        rel = t - lab.t0
        results = await asyncio.gather(*(lane_stats(app, lane) for lane in LANES))
        sample = {"t": round(rel, 2)}
        sent_rate = sum(1 for s in lab.sent if rel - 1.0 < s <= rel) if lab.status == "running" else 0.0
        for lane, stats in zip(LANES, results):
            now_c = _counters(stats)
            lab.snaps[lane].append((t, now_c))
            base_t, base_c = lab.snaps[lane][0]
            for st, sc in lab.snaps[lane]:
                if t - st >= 0.95:
                    base_t, base_c = st, sc
            dt = t - base_t

            def rate(key):
                if dt <= 0 or key not in now_c:
                    return 0.0
                return max(0.0, now_c[key] - base_c.get(key, 0)) / dt

            services = {}
            for name, s in stats.items():
                cfg = lab.cfg[lane].get(name, {})
                services[name] = None if not s else {
                    "load": s["load"], "queued": s["queued"], "in_flight": s["in_flight"],
                    "queue_limit": cfg.get("queue_limit", 0), "workers": cfg.get("workers", 0),
                    "received": rate(f"{name}.received"),
                    "rejected": rate(f"{name}.rejected") + rate(f"{name}.errors"),
                }
            inv_cfg = lab.cfg[lane].get("inventory", {})
            inv_cap = (inv_cfg.get("workers", 4) / inv_cfg.get("service_time_ms", 40) * 1000
                       * inv_cfg.get("capacity_factor", 1.0))
            recent = [o for o in lab.outcomes[lane] if rel - 1.0 < o[2] <= rel]
            all_done = lab.outcomes[lane]
            served = sum(1 for o in all_done if o[1])
            live = {
                "sent_rate": sent_rate,
                "success_now": (sum(1 for o in recent if o[1]) / len(recent)) if recent else None,
                "served": served, "completed": len(all_done),
                "success_total": served / len(all_done) if all_done else None,
                "inv_received": rate("inventory.received"),
                "inv_capacity": inv_cap,
                "retries": sum(rate(f"{n}.retries") for n in stats),
                "services": services,
            }
            live["amplification"] = live["inv_received"] / sent_rate if sent_rate >= 1 else 0.0
            live["status"] = _status(live, lab)
            lab.live[lane] = live
            sample[lane] = {"success": live["success_now"], "inv_received": live["inv_received"],
                            "capacity": inv_cap, "retries": live["retries"]}
        if lab.status in ("running", "finishing") and 0 <= rel <= lab.duration + 3:
            lab.samples.append(sample)
        await asyncio.sleep(max(0.05, SAMPLE_S - (time.time() - t)))


# ------------------------------------------------------------------ HTTP API for the page
async def api_state(request):
    lab = request.app["lab"]
    return web.json_response({
        "status": lab.status, "message": lab.message, "params": lab.params,
        "elapsed": lab.elapsed(), "duration": lab.duration, "overload": lab.overload,
        "live": lab.live, "samples": lab.samples, "summary": lab.summary,
    })


async def api_run(request):
    app = request.app
    lab = app["lab"]
    if lab.status in ("preparing", "running", "finishing"):
        return web.json_response({"error": "A run is already in progress"}, status=409)
    data = await request.json()
    scenario, pol_a, pol_b = data.get("scenario"), data.get("A"), data.get("B")
    if scenario not in SCENARIOS or pol_a not in POLICIES or pol_b not in POLICIES:
        return web.json_response({"error": "bad parameters"}, status=400)
    try:
        delay = max(0, min(5000, int(data.get("delay", 0))))
    except (TypeError, ValueError):
        delay = 0
    lab.run_id += 1
    lab.params = {"scenario": scenario, "A": pol_a, "B": pol_b, "delay": delay}
    lab.duration = SCENARIOS[scenario]["duration"]
    lab.overload = SCENARIOS[scenario]["overload"]
    lab.sent, lab.outcomes, lab.samples, lab.summary = [], {"A": [], "B": []}, [], None
    lab.status = "preparing"
    app["run_task"] = asyncio.create_task(run_scenario(app, lab.run_id, scenario, pol_a, pol_b, delay))
    return web.json_response({"ok": True})


async def api_stop(request):
    app = request.app
    lab = app["lab"]
    lab.run_id += 1
    task = app.get("run_task")
    if task and not task.done():
        task.cancel()
    for lane in LANES:
        await configure(app, lane, {"capacity_factor": 1.0, "error_rate": 0.0}, only={"inventory"})
    lab.status = "idle"
    lab.message = "Stopped. Click one of the stories"
    return web.json_response({"ok": True})


async def index(request):
    return web.FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-store"})


async def on_startup(app):
    app["lab"] = Lab()
    app["session"] = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0))
    for _ in range(30):            # wait until all 8 services answer
        for lane in LANES:
            await configure(app, lane, {"capacity_factor": 1.0, "error_rate": 0.0})
        if all(len(app["lab"].cfg[lane]) == 4 for lane in LANES):
            break
        await asyncio.sleep(1)
    app["sampler"] = asyncio.create_task(sampler(app))


async def on_cleanup(app):
    app["sampler"].cancel()
    await app["session"].close()


def main():
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/api/state", api_state)
    app.router.add_post("/api/run", api_run)
    app.router.add_post("/api/stop", api_stop)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    print("[dashboard] open http://localhost:8080", flush=True)
    web.run_app(app, host="0.0.0.0", port=8080, access_log=None, print=None)


if __name__ == "__main__":
    main()
