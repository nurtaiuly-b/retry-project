"""One generic HTTP microservice.

The same code runs as gateway, orders, inventory and payment; the role comes from
environment variables in docker-compose.yml.

What a service does with a request on GET /work:
  1. If its bounded queue is full -> reply 503 at once (overloaded).
  2. Wait in the queue for a free worker. Waited too long -> 503.
  3. "Process" the request for SERVICE_TIME_MS (slower when capacity_factor < 1).
  4. With probability error_rate -> reply 500 (injected temporary failure).
  5. Call its downstream services (with the configured retry policy).
     If any of them finally fails -> reply 502.
  6. Reply 200.

Overload feedback: GET /load returns this service's overload level (0..1) and the
time it was measured. The value returned is the one measured feedback_delay_ms ago,
so the signal reaches callers late by exactly that amount, independently of the
normal request network delay.
"""
import asyncio
import os
import random
import time
from collections import deque

import aiohttp
from aiohttp import web

from service.client import Downstream

NAME = os.environ.get("SERVICE_NAME", "svc")

CFG = {
    # server side
    "workers": int(os.environ.get("WORKERS", "4")),
    "service_time_ms": float(os.environ.get("SERVICE_TIME_MS", "20")),
    "queue_limit": int(os.environ.get("QUEUE_LIMIT", "40")),
    "queue_timeout_ms": 1000.0,
    "capacity_factor": 1.0,      # < 1.0 means a degraded, slower node
    "error_rate": 0.0,           # share of requests that fail with 500
    "feedback_delay_ms": 0.0,    # how late the overload signal is delivered
    # client side (used when this service calls its downstreams)
    "policy": "none",
    "network_delay_ms": 5.0,
    "network_jitter_ms": 2.0,
    "attempt_timeout_ms": 1000.0,
}

STATS = {}


def reset_stats():
    STATS.clear()
    STATS.update(received=0, ok=0, rejected_queue_full=0, rejected_queue_timeout=0,
                 injected_errors=0, downstream_failures=0)


class State:
    queued = 0
    in_flight = 0


STATE = State()
RECV_TIMES = deque()           # time of each received request (last 1 s)
REJECT_TIMES = deque()         # time of each 503 rejection (last 1 s)
HISTORY = deque(maxlen=3000)   # (measured_at, load), one sample every 20 ms
SEM = None
DOWNSTREAMS = {}


def _prune(dq, now, window=1.0):
    while dq and dq[0] < now - window:
        dq.popleft()


def current_load():
    """Overload level 0..1: how full the queue is, or how many requests were rejected."""
    now = time.time()
    _prune(RECV_TIMES, now)
    _prune(REJECT_TIMES, now)
    queue_fill = STATE.queued / max(CFG["queue_limit"], 1)
    reject_rate = len(REJECT_TIMES) / len(RECV_TIMES) if RECV_TIMES else 0.0
    return min(1.0, max(queue_fill, reject_rate))


async def sampler():
    while True:
        HISTORY.append((time.time(), current_load()))
        await asyncio.sleep(0.02)


def _reject(kind):
    STATS[kind] += 1
    REJECT_TIMES.append(time.time())
    return web.Response(status=503, text=kind)


async def handle_work(request):
    STATS["received"] += 1
    RECV_TIMES.append(time.time())

    if STATE.queued >= CFG["queue_limit"]:
        return _reject("rejected_queue_full")

    STATE.queued += 1
    enqueued = time.monotonic()
    try:
        await SEM.acquire()
    finally:
        STATE.queued -= 1

    try:
        if (time.monotonic() - enqueued) * 1000 > CFG["queue_timeout_ms"]:
            return _reject("rejected_queue_timeout")

        STATE.in_flight += 1
        try:
            service_time = CFG["service_time_ms"] / max(CFG["capacity_factor"], 0.05)
            await asyncio.sleep(service_time * random.uniform(0.8, 1.2) / 1000)

            if random.random() < CFG["error_rate"]:
                STATS["injected_errors"] += 1
                return web.Response(status=500, text="injected error")

            if DOWNSTREAMS:
                results = await asyncio.gather(*(d.call() for d in DOWNSTREAMS.values()))
                if not all(ok for ok, _ in results):
                    STATS["downstream_failures"] += 1
                    return web.Response(status=502, text="downstream failed")

            STATS["ok"] += 1
            return web.Response(text="ok")
        finally:
            STATE.in_flight -= 1
    finally:
        SEM.release()


async def handle_load(request):
    target = time.time() - CFG["feedback_delay_ms"] / 1000
    for measured_at, load in reversed(HISTORY):
        if measured_at <= target:
            return web.json_response({"load": load, "measured_at": measured_at})
    measured_at = HISTORY[0][0] if HISTORY else time.time()
    return web.json_response({"load": 0.0, "measured_at": measured_at})


async def handle_config(request):
    CFG.update(await request.json())
    return web.json_response(CFG)


async def handle_reset(request):
    reset_stats()
    for d in DOWNSTREAMS.values():
        d.reset()
    return web.json_response({"reset": True})


async def handle_stats(request):
    return web.json_response({
        "service": NAME,
        "stats": STATS,
        "queued": STATE.queued,
        "in_flight": STATE.in_flight,
        "load": current_load(),
        "clients": {name: d.stats for name, d in DOWNSTREAMS.items()},
    })


async def handle_health(request):
    return web.Response(text="ok")


async def on_startup(app):
    global SEM
    SEM = asyncio.Semaphore(CFG["workers"])
    session = aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0))
    app["session"] = session
    for item in os.environ.get("DOWNSTREAMS", "").split(","):
        if item:
            name, url = item.split("=", 1)
            DOWNSTREAMS[name] = Downstream(name, url, CFG, session)
    app["tasks"] = [asyncio.create_task(sampler())]
    app["tasks"] += [asyncio.create_task(d.poll_load()) for d in DOWNSTREAMS.values()]


async def on_cleanup(app):
    for task in app["tasks"]:
        task.cancel()
    await app["session"].close()


def main():
    reset_stats()
    app = web.Application()
    app.router.add_get("/work", handle_work)
    app.router.add_get("/load", handle_load)
    app.router.add_get("/stats", handle_stats)
    app.router.add_get("/health", handle_health)
    app.router.add_post("/admin/config", handle_config)
    app.router.add_post("/admin/reset", handle_reset)
    app.on_startup.append(on_startup)
    app.on_cleanup.append(on_cleanup)
    print(f"[{NAME}] starting, workers={CFG['workers']} service_time={CFG['service_time_ms']} ms "
          f"queue={CFG['queue_limit']}", flush=True)
    web.run_app(app, host="0.0.0.0", port=8000, access_log=None, print=None)


if __name__ == "__main__":
    main()
