"""Simulation engine: Service A (caller) -> Service B (slow-to-scale callee).

Model (simple on purpose, easy to explain to a teacher):

* Time moves in small steps (dt = 0.1 s).
* Each step, Poisson(lambda(t) * dt) NEW requests arrive at Service A.
* Service B is a token bucket: it gains mu * dt tokens per step (mu = capacity in
  req/s) and can store at most `bucket_s` seconds of capacity. Every attempt that
  reaches B needs one token; attempts without a token are REJECTED.
* A rejected request may be retried (the policy decides if and when), at most
  `max_retries` times. After that it FAILS.
* B has a slow autoscaler (like the paper's DynamoDB / Reviews service). Every
  `eval_every_s` it looks at the attempts offered to it in the last `window_s`
  (INCLUDING retries) and asks for capacity = offered / target_util. New capacity
  arrives only after `provision_delay_s`. Scale-down is slow (`scale_down_after_s`).
  Because retries inflate "offered", retry storms cause OVER-SCALING (= wasted money).

We track counts per attempt number instead of single requests, so a run takes ~1 s.
Latency of a request = (time it finishes) - (time it arrived), so back-off waits count.

Extensions (they change nothing unless a scenario or a policy asks for them, so the
baseline results stay bit-for-bit identical):

* TRANSIENT ERRORS: a scenario may give `error_rate(t)`. An attempt that B accepted
  then fails with that probability (think: one bad replica, a deploy in progress).
  Such an attempt used B's capacity, it is NOT an overload rejection, and a retry
  usually succeeds. This is the case where retries are useful.
* PARTIAL FAILURE OF B: a scenario may give `capacity_factor(t)` (0..1): the share of
  B's capacity that is alive (0.5 = half of the replicas crashed).
* LATENCY TAILS: p50 / p95 / p99 of successful requests, from a histogram.
* RECOVERY: `time_to_healthy_s` = seconds from the start of the event until fewer
  than 5 % of the finishing requests fail (what the user sees, fail-fast included)
  for 5 seconds in a row.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np


@dataclass
class SimConfig:
    dt: float = 0.1               # step length (s)
    duration: float = 500.0       # simulated time (s)
    mu0: float = 100.0            # starting capacity of B (req/s)
    bucket_s: float = 0.5         # burst tolerance of B, in seconds of capacity
    max_retries: int = 5          # retries per request (Istio allows up to 5)
    # autoscaler of Service B
    eval_every_s: float = 10.0
    window_s: float = 30.0
    target_util: float = 0.9
    provision_delay_s: float = 60.0
    scale_down_after_s: float = 120.0
    # window used for the 'during overload' latency metric (requests that FINISH inside it)
    event_start_s: float = 30.0
    event_len_s: float = 120.0
    # extensions
    latency_hist_s: float = 60.0  # latencies above this fall into the last histogram bin
    healthy_below: float = 0.05   # "healthy" second = fewer than 5 % of finishing requests fail
    healthy_for_s: int = 5        # ... for this many seconds in a row


def _clean(x: float) -> float:
    """Remove float rounding noise (e.g. -1e-18) from sums of latencies."""
    return 0.0 if abs(x) < 1e-9 else float(x)


def _percentile(hist: np.ndarray, q: float, dt: float) -> float:
    """q-th percentile (0..1) of a latency histogram whose bins are `dt` seconds wide."""
    total = hist.sum()
    if total <= 0:
        return 0.0
    idx = int(np.searchsorted(np.cumsum(hist), q * total, side="left"))
    return float(min(idx, len(hist) - 1) * dt)


def run(scenario, policy, seed: int = 0, cfg: SimConfig | None = None):
    """Run one simulation. Returns (metrics: dict, timeseries: dict of 1-second arrays)."""
    cfg = cfg or SimConfig()
    rng = np.random.default_rng(seed)
    policy.reset(cfg)

    K = cfg.max_retries
    steps = int(round(cfg.duration / cfg.dt))
    spb = int(round(1.0 / cfg.dt))                      # steps per second
    win_steps = int(round(cfg.window_s / cfg.dt))
    eval_steps = int(round(cfg.eval_every_s / cfg.dt))
    delay_steps = int(round(cfg.provision_delay_s / cfg.dt))
    err_fn = getattr(scenario, "error_rate", None)       # extension: transient errors
    cap_fn = getattr(scenario, "capacity_factor", None)  # extension: partial failure of B

    mu = cfg.mu0
    latest_target = cfg.mu0
    pending_scale: list[tuple[int, float]] = []
    low_since = None
    tokens = mu * cfg.bucket_s
    pending: dict[int, list] = {}   # step -> [counts per attempt, sum of origin times per attempt]

    ts_off = np.zeros(steps)
    ts_retry = np.zeros(steps)
    ts_rej = np.zeros(steps)
    ts_mu = np.zeros(steps)
    ts_on = np.zeros(steps)
    ts_new = np.zeros(steps)
    ts_ok = np.zeros(steps)
    ts_fail = np.zeros(steps)
    ts_err = np.zeros(steps)
    ts_alive = np.zeros(steps)

    nbins = int(round(cfg.latency_hist_s / cfg.dt)) + 1
    hist = np.zeros(nbins)          # latency of successful requests, whole run
    hist_ev = np.zeros(nbins)       # ... of those finishing inside the event window

    total_new = 0
    succeeded = 0
    failed = 0
    lat_steps = 0.0
    ev_lo = int(round(cfg.event_start_s / cfg.dt))
    ev_hi = ev_lo + int(round(cfg.event_len_s / cfg.dt))
    ev_cnt = 0
    ev_lat = 0.0
    attempts = 0
    retry_attempts = 0
    transient_errors = 0
    cap_seconds = 0.0

    for s in range(steps):
        t = s * cfg.dt

        # 1) capacity that finished provisioning
        while pending_scale and pending_scale[0][0] <= s:
            cap = pending_scale.pop(0)[1]
            if cap > mu:
                mu = cap
        mu_eff = mu * cap_fn(t) if cap_fn is not None else mu   # replicas that are alive

        # 2) arrivals: new requests + retries that are due now
        new = int(rng.poisson(scenario.rate(t) * cfg.dt))
        total_new += new
        policy.on_new(new, cfg.dt)
        n = np.zeros(K + 1, dtype=np.int64)
        so = np.zeros(K + 1)          # sum of the original arrival STEP numbers of the requests in n
        n[0] = new
        so[0] = new * s
        due = pending.pop(s, None)
        if due is not None:
            n += due[0]
            so += due[1]

        offered = 0
        rejected = 0
        errors = 0
        fin_cnt = 0
        fin_lat = 0.0     # latency in steps, summed over requests finishing now
        ok_now = 0
        fail_now = 0
        tokens = min(tokens + mu_eff * cfg.dt, max(mu_eff * cfg.bucket_s, 1.0))
        total_here = int(n.sum())

        if total_here > 0:
            if policy.blocking():
                # circuit breaker is open: everything fails immediately
                failed += total_here
                fail_now += total_here
                fin_cnt += total_here
                fin_lat += total_here * s - so.sum()
            else:
                offered = total_here
                attempts += offered
                retry_attempts += offered - int(n[0])
                take = min(offered, int(tokens))
                if take >= offered:
                    acc = n.copy()
                elif take <= 0:
                    acc = np.zeros_like(n)
                else:
                    acc = rng.multivariate_hypergeometric(n, take)
                tokens -= take

                frac = np.divide(acc, n, out=np.zeros(K + 1), where=n > 0)
                so_acc = so * frac
                rej = n - acc
                so_rej = so - so_acc
                rejected = int(rej.sum())

                # transient errors: B accepted the attempt but it failed anyway
                err_p = err_fn(t) if err_fn is not None else 0.0
                if err_p > 0.0 and acc.sum() > 0:
                    bad = rng.binomial(acc, err_p)
                    bad_frac = np.divide(bad, acc, out=np.zeros(K + 1), where=acc > 0)
                    so_bad = so_acc * bad_frac
                    acc = acc - bad
                    so_acc = so_acc - so_bad
                    errors = int(bad.sum())
                    transient_errors += errors
                    rej = rej + bad                  # they follow the same retry path ...
                    so_rej = so_rej + so_bad         # ... but are NOT counted as overload rejections

                n_acc = int(acc.sum())
                succeeded += n_acc
                ok_now += n_acc
                fin_cnt += n_acc
                fin_lat += n_acc * s - so_acc.sum()
                for i in range(K + 1):               # latency histogram of successes
                    c = int(acc[i])
                    if c:
                        b = min(nbins - 1, max(0, int(round(s - so_acc[i] / c))))
                        hist[b] += c
                        if ev_lo <= s < ev_hi:
                            hist_ev[b] += c

                for i in range(K + 1):
                    r = int(rej[i])
                    if r == 0:
                        continue
                    mean_origin = so_rej[i] / r
                    allowed = policy.allow(r, i + 1) if i < K else 0
                    allowed = int(min(max(allowed, 0), r))
                    denied = r - allowed
                    if denied:
                        failed += denied
                        fail_now += denied
                        fin_cnt += denied
                        fin_lat += denied * (s - mean_origin)
                    if allowed:
                        for d, c in policy.schedule(i + 1, allowed, rng, cfg.dt):
                            if c <= 0:
                                continue
                            s2 = s + max(1, int(d))
                            slot = pending.get(s2)
                            if slot is None:
                                slot = [np.zeros(K + 1, dtype=np.int64), np.zeros(K + 1)]
                                pending[s2] = slot
                            slot[0][i + 1] += c
                            slot[1][i + 1] += c * mean_origin

        lat_steps += fin_lat
        if ev_lo <= s < ev_hi:
            ev_cnt += fin_cnt
            ev_lat += fin_lat

        policy.observe(offered, rejected, cfg.dt, errors)

        # 3) autoscaler of B
        ts_off[s] = offered
        if s > 0 and s % eval_steps == 0:
            lo = max(0, s - win_steps)
            avg = ts_off[lo:s].sum() / ((s - lo) * cfg.dt)
            desired = max(cfg.mu0, avg / cfg.target_util)
            if desired > latest_target * 1.05:
                pending_scale.append((s + delay_steps, desired))
                latest_target = desired
                low_since = None
            elif not pending_scale and desired < mu * 0.95:
                if low_since is None:
                    low_since = t
                elif t - low_since >= cfg.scale_down_after_s:
                    mu = desired
                    latest_target = desired
                    low_since = None
            else:
                low_since = None

        cap_seconds += mu * cfg.dt
        ts_retry[s] = (offered - int(n[0])) if total_here > 0 and not policy.blocking() else 0
        ts_rej[s] = rejected
        ts_mu[s] = mu
        ts_alive[s] = mu_eff
        ts_on[s] = 1.0 if getattr(policy, "retries_on", True) and not getattr(policy, "is_open", False) else 0.0
        ts_new[s] = new
        ts_ok[s] = ok_now
        ts_fail[s] = fail_now
        ts_err[s] = errors

    finished = succeeded + failed
    lat_sum = lat_steps * cfg.dt

    # recovery: first run of `healthy_for_s` healthy seconds after the event starts
    off_s = ts_off.reshape(-1, spb).sum(axis=1)
    fail_s = ts_fail.reshape(-1, spb).sum(axis=1)       # requests that finally FAILED in that second
    done_s = fail_s + ts_ok.reshape(-1, spb).sum(axis=1)
    ev0 = int(round(cfg.event_start_s))
    healthy = np.divide(fail_s, done_s, out=np.zeros_like(fail_s), where=done_s > 0) < cfg.healthy_below
    time_to_healthy = float(len(off_s) - ev0)
    run_len = 0
    for sec in range(ev0, len(off_s)):
        run_len = run_len + 1 if healthy[sec] else 0
        if run_len >= cfg.healthy_for_s:
            time_to_healthy = float(sec - cfg.healthy_for_s + 1 - ev0)
            break

    metrics = {
        "total_requests": total_new,
        "finished": finished,
        "succeeded": succeeded,
        "failed": failed,
        "failure_rate": failed / finished if finished else 0.0,
        "retry_attempts": retry_attempts,
        "retries_per_request": retry_attempts / total_new if total_new else 0.0,
        "total_attempts": attempts,
        "avg_latency_s": _clean(lat_sum / finished) if finished else 0.0,
        "avg_latency_event_s": _clean(ev_lat * cfg.dt / ev_cnt) if ev_cnt else 0.0,
        "wait_seconds_billed": _clean(lat_sum),               # proxy for Service A (Lambda-like) billing
        "capacity_seconds": cap_seconds,              # proxy for Service B (DB / replicas) billing
        "peak_capacity": float(ts_mu.max()),
        "peak_retries_per_s": float(ts_retry.reshape(-1, spb).sum(axis=1).max()),
        # --- extension metrics ---
        "success_rate": succeeded / finished if finished else 1.0,
        "amplification": attempts / total_new if total_new else 1.0,   # attempts reaching B per request
        "transient_errors": transient_errors,
        "p50_latency_s": _percentile(hist, 0.50, cfg.dt),
        "p95_latency_s": _percentile(hist, 0.95, cfg.dt),
        "p99_latency_s": _percentile(hist, 0.99, cfg.dt),
        "p99_latency_event_s": _percentile(hist_ev, 0.99, cfg.dt),
        "time_to_healthy_s": time_to_healthy,
    }
    series = {
        "offered_per_s": off_s,
        "retries_per_s": ts_retry.reshape(-1, spb).sum(axis=1),
        "rejected_per_s": ts_rej.reshape(-1, spb).sum(axis=1),
        "capacity": ts_mu.reshape(-1, spb).mean(axis=1),
        "retries_on": ts_on.reshape(-1, spb).mean(axis=1),
        # --- extension series ---
        "new_per_s": ts_new.reshape(-1, spb).sum(axis=1),
        "succeeded_per_s": ts_ok.reshape(-1, spb).sum(axis=1),
        "failed_per_s": ts_fail.reshape(-1, spb).sum(axis=1),
        "errors_per_s": ts_err.reshape(-1, spb).sum(axis=1),
        "capacity_alive": ts_alive.reshape(-1, spb).mean(axis=1),   # capacity that is really serving
    }
    return metrics, series
