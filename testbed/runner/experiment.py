"""Runs the experiment matrix: scenario x feedback delay x policy x repeat.

Usage (inside the runner container, see README):
  python -m runner.experiment                                  # full default matrix
  python -m runner.experiment --scenarios burst --policies backoff,adaptive --delays 2000 --reps 1

Results:
  results/runs.csv                  one row per run (all metrics)
  results/timelines/<run>.csv       per-second view of one run
Already finished runs (same key in runs.csv) are skipped, so an interrupted
experiment can simply be started again.
"""
import argparse
import asyncio
import csv
import os
import time

import aiohttp

from runner.loadgen import run_load
from runner.scenarios import POLICIES, SCENARIOS, SERVICES

RESULTS = "results"

FIELDS = ["scenario", "policy", "feedback_delay_ms", "rep", "requests", "ok", "fail", "timeout",
          "success_rate", "goodput_rps", "overload_success_rate", "p50_ms", "p95_ms", "p99_ms",
          "recovery_s", "recovered", "amplification", "inventory_received",
          "orders_retries", "gateway_retries", "budget_denied", "cb_fast_fail"]


def percentile(sorted_vals, q):
    if not sorted_vals:
        return float("nan")
    i = min(len(sorted_vals) - 1, max(0, int(round(q / 100 * (len(sorted_vals) - 1)))))
    return sorted_vals[i]


def per_second(records, duration):
    rows = [{"second": s, "sent": 0, "ok": 0, "fail": 0, "timeout": 0} for s in range(duration)]
    for send_t, outcome, _ in records:
        s = min(int(send_t), duration - 1)
        rows[s]["sent"] += 1
        rows[s][outcome] += 1
    return rows


def recovery_time(rows, overload_end, duration, need=3, threshold=0.95):
    """Seconds after the bad period until success rate >= 95% for 3 seconds in a row."""
    good_streak = 0
    for r in rows[overload_end:]:
        rate = r["ok"] / r["sent"] if r["sent"] else 1.0
        good_streak = good_streak + 1 if rate >= threshold else 0
        if good_streak == need:
            return r["second"] - need + 1 - overload_end, True
    return duration - overload_end, False


async def post(session, url, payload=None):
    async with session.post(url, json=payload or {}) as resp:
        return await resp.json()


async def get_json(session, url):
    async with session.get(url, timeout=aiohttp.ClientTimeout(total=5)) as resp:
        return await resp.json()


async def wait_ready(session):
    for _ in range(120):
        try:
            for url in SERVICES.values():
                await get_json(session, url + "/stats")
            return
        except Exception:
            await asyncio.sleep(1)
    raise SystemExit("services are not reachable")


async def run_events(session, events):
    t0 = time.monotonic()
    for at, service, cfg in events:
        delay = t0 + at - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        await post(session, SERVICES[service] + "/admin/config", cfg)


async def sample_bottleneck(session, duration, out):
    """Every 0.5 s remember how many requests inventory has received so far."""
    t0 = time.monotonic()
    while time.monotonic() - t0 < duration + 2:
        try:
            st = await get_json(session, SERVICES["inventory"] + "/stats")
            out.append((time.monotonic() - t0, st["stats"]["received"]))
        except Exception:
            pass
        await asyncio.sleep(0.5)


async def run_one(session, scenario_name, policy, delay_ms, rep):
    sc = SCENARIOS[scenario_name]
    base = {"policy": policy, "feedback_delay_ms": delay_ms,
            "capacity_factor": 1.0, "error_rate": 0.0}
    for url in SERVICES.values():
        await post(session, url + "/admin/config", base)
    await asyncio.sleep(2.0)                       # let old work drain, signals refresh
    for url in SERVICES.values():
        await post(session, url + "/admin/reset")
    await asyncio.sleep(0.5)

    samples = []
    sampler = asyncio.create_task(sample_bottleneck(session, sc["duration"], samples))
    records, _ = await asyncio.gather(
        run_load(session, SERVICES["gateway"] + "/work", sc["phases"], seed=1000 + rep),
        run_events(session, sc["events"]),
    )
    await asyncio.sleep(1.0)
    sampler.cancel()
    stats = {name: await get_json(session, url + "/stats") for name, url in SERVICES.items()}
    for url in SERVICES.values():                  # restore healthy state
        await post(session, url + "/admin/config", base)

    duration = sc["duration"]
    o_start, o_end = sc["overload"]
    rows = per_second(records, duration)
    n = len(records)
    ok = sum(1 for r in records if r[1] == "ok")
    lat_ok = sorted(r[2] * 1000 for r in records if r[1] == "ok")
    in_overload = [r for r in records if o_start <= r[0] < o_end]
    rec_s, recovered = recovery_time(rows, o_end, duration)
    inv_received = stats["inventory"]["stats"]["received"]
    clients = {name: stats[name]["clients"] for name in ("gateway", "orders")}

    row = {
        "scenario": scenario_name, "policy": policy, "feedback_delay_ms": delay_ms, "rep": rep,
        "requests": n, "ok": ok,
        "fail": sum(1 for r in records if r[1] == "fail"),
        "timeout": sum(1 for r in records if r[1] == "timeout"),
        "success_rate": round(ok / n, 4) if n else 0,
        "goodput_rps": round(ok / duration, 2),
        "overload_success_rate": round(sum(1 for r in in_overload if r[1] == "ok") / len(in_overload), 4)
        if in_overload else 0,
        "p50_ms": round(percentile(lat_ok, 50), 1),
        "p95_ms": round(percentile(lat_ok, 95), 1),
        "p99_ms": round(percentile(lat_ok, 99), 1),
        "recovery_s": rec_s, "recovered": int(recovered),
        "amplification": round(inv_received / n, 3) if n else 0,
        "inventory_received": inv_received,
        "orders_retries": sum(c["retries"] for c in clients["orders"].values()),
        "gateway_retries": sum(c["retries"] for c in clients["gateway"].values()),
        "budget_denied": sum(c["budget_denied"] for cs in clients.values() for c in cs.values()),
        "cb_fast_fail": sum(c["cb_fast_fail"] for cs in clients.values() for c in cs.values()),
    }

    # per-second timeline, including how many requests hit the bottleneck each second
    inv_per_s = [0] * duration
    for (t_a, c_a), (t_b, c_b) in zip(samples, samples[1:]):
        s = int(t_b)
        if s < duration:
            inv_per_s[s] += c_b - c_a
    os.makedirs(os.path.join(RESULTS, "timelines"), exist_ok=True)
    name = f"{scenario_name}_{policy}_{delay_ms}_{rep}.csv"
    with open(os.path.join(RESULTS, "timelines", name), "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["second", "sent", "ok", "fail", "timeout", "inventory_received"])
        for r in rows:
            w.writerow([r["second"], r["sent"], r["ok"], r["fail"], r["timeout"], inv_per_s[r["second"]]])
    return row


def done_keys():
    if not os.path.exists(os.path.join(RESULTS, "runs.csv")):
        return set()
    with open(os.path.join(RESULTS, "runs.csv"), newline="") as f:
        return {(r["scenario"], r["policy"], int(r["feedback_delay_ms"]), int(r["rep"]))
                for r in csv.DictReader(f)}


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--scenarios", default="burst,degrade,transient")
    p.add_argument("--policies", default=",".join(POLICIES))
    p.add_argument("--delays", default="0,500,2000", help="feedback delays in ms")
    p.add_argument("--reps", type=int, default=2)
    p.add_argument("--out", default="results")
    args = p.parse_args()
    global RESULTS
    RESULTS = args.out

    os.makedirs(RESULTS, exist_ok=True)
    plan = [(s, pol, int(d), rep)
            for rep in range(args.reps)
            for s in args.scenarios.split(",")
            for d in args.delays.split(",")
            for pol in args.policies.split(",")]
    done = done_keys()
    todo = [k for k in plan if k not in done]
    print(f"{len(plan)} runs planned, {len(plan) - len(todo)} already done, {len(todo)} to run", flush=True)

    async with aiohttp.ClientSession(connector=aiohttp.TCPConnector(limit=0)) as session:
        await wait_ready(session)
        new_file = not os.path.exists(os.path.join(RESULTS, "runs.csv"))
        t_start = time.monotonic()
        for i, (s, pol, d, rep) in enumerate(todo, 1):
            row = await run_one(session, s, pol, d, rep)
            with open(os.path.join(RESULTS, "runs.csv"), "a", newline="") as f:
                w = csv.DictWriter(f, fieldnames=FIELDS)
                if new_file:
                    w.writeheader()
                    new_file = False
                w.writerow(row)
            elapsed = time.monotonic() - t_start
            eta = elapsed / i * (len(todo) - i)
            print(f"[{i}/{len(todo)}] {s:9} {pol:14} delay={d:5}ms rep={rep}  "
                  f"success={row['success_rate']:.3f} p99={row['p99_ms']}ms "
                  f"amp={row['amplification']} recovery={row['recovery_s']}s  "
                  f"(ETA {eta/60:.1f} min)", flush=True)


if __name__ == "__main__":
    asyncio.run(main())
