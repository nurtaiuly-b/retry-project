"""Open-loop load generator: users send requests to the gateway at a given rate.

Users do NOT retry: every user request is recorded once as ok / fail / timeout,
so the measured success rate is what a real user would see.
The arrival times come from a seeded random generator, so every policy is tested
with exactly the same workload.
"""
import asyncio
import random
import time

import aiohttp

USER_TIMEOUT_S = 2.0


def arrival_times(phases, seed):
    rng = random.Random(seed)
    times = []
    for start, end, rate in phases:
        t = start
        while True:
            t += rng.expovariate(rate)
            if t >= end:
                break
            times.append(t)
    return times


async def run_load(session, url, phases, seed):
    """Returns a list of (send_time_s, outcome, latency_s)."""
    records = []
    timeout = aiohttp.ClientTimeout(total=USER_TIMEOUT_S)

    async def one(send_t):
        start = time.monotonic()
        try:
            async with session.get(url, timeout=timeout) as resp:
                await resp.read()
                outcome = "ok" if resp.status == 200 else "fail"
        except asyncio.TimeoutError:
            outcome = "timeout"
        except aiohttp.ClientError:
            outcome = "fail"
        records.append((send_t, outcome, time.monotonic() - start))

    t0 = time.monotonic()
    tasks = []
    for send_t in arrival_times(phases, seed):
        delay = t0 + send_t - time.monotonic()
        if delay > 0:
            await asyncio.sleep(delay)
        tasks.append(asyncio.create_task(one(send_t)))
    await asyncio.gather(*tasks)
    return records
