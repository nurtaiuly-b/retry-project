"""Tests for the extensions: delayed overload feedback, new policies, new scenarios, new metrics.

Run: python -m pytest -q      (or: python tests/test_extensions.py)
"""
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from retrysim import ALL_POLICIES, ALL_SCENARIOS, OverloadSignal, SimConfig, make_policy, run

CFG = SimConfig(duration=300.0)


def avg(scn, pol, key, seeds=range(2), **kw):
    return float(np.mean([run(ALL_SCENARIOS[scn], make_policy(pol, **kw), s, CFG)[0][key] for s in seeds]))


# ------------------------------------------------------------------ the baseline must not move
def test_baseline_results_are_bit_identical():
    """The extensions must not change one number of the original RetryGuard re-implementation.
    Expected values: results/raw.csv of the baseline commit."""
    m, _ = run(ALL_SCENARIOS["heavy"], make_policy("backoff"), 0, SimConfig())
    assert (m["total_requests"], m["succeeded"], m["failed"], m["retry_attempts"]) == (120003, 110012, 9991, 67585)
    assert m["peak_capacity"] == 1366.851851851852
    m, _ = run(ALL_SCENARIOS["burst"], make_policy("retryguard"), 3, SimConfig())
    assert (m["total_requests"], m["succeeded"], m["failed"], m["retry_attempts"]) == (43740, 40104, 3636, 21903)


def test_same_seed_gives_same_result():
    a, _ = run(ALL_SCENARIOS["transient"], make_policy("stale_budget_v2", feedback_delay_s=3), 7, CFG)
    b, _ = run(ALL_SCENARIOS["transient"], make_policy("stale_budget_v2", feedback_delay_s=3), 7, CFG)
    assert a == b


# ------------------------------------------------------------------ the overload signal
def test_signal_is_delivered_late():
    sig = OverloadSignal(delay_s=3.0, sample_s=1.0)
    for step in range(100):                 # 10 s: the first 5 s are fully rejected, then healthy
        sig.observe(10, 10 if step < 50 else 0, 0.1)
        if abs(sig.t - 3.5) < 1e-6:
            assert sig.value == 0.0         # nothing has arrived yet
        if abs(sig.t - 5.5) < 1e-6:
            assert sig.value == 1.0         # overload is visible, about 3 s late
            assert 3.0 <= sig.age <= 4.1
    assert sig.value == 0.0                 # at t = 10 the caller sees the healthy sample measured at t = 7
    assert 2.99 <= sig.age <= 4.1
    assert sig.excess_age <= 1.01           # constant delay -> not "stale"


def test_blackout_freezes_the_signal_and_it_gets_old():
    sig = OverloadSignal(delay_s=0.0, sample_s=1.0, blackout=(2.0, 50.0))
    for _ in range(200):                    # 20 s of full overload, but the signal is lost after t = 2
        sig.observe(10, 10, 0.1)
    assert sig.value == 1.0 and sig.measured_at <= 2.0
    assert sig.age > 17 and sig.excess_age > 16


# ------------------------------------------------------------------ new scenarios
def test_transient_errors_are_fixed_by_retries_without_overload():
    assert avg("transient", "no_retry", "success_rate") < 0.97
    assert avg("transient", "backoff", "success_rate") > 0.999
    assert avg("transient", "backoff", "peak_capacity") == 100.0        # B never had to scale


def test_partial_failure_makes_plain_retries_overscale():
    assert avg("degrade", "no_retry", "peak_capacity") == 100.0         # demand did not grow ...
    assert avg("degrade", "backoff", "peak_capacity") > 250.0           # ... retries make B buy capacity anyway
    assert avg("degrade", "adaptive_budget", "peak_capacity") < 115.0


# ------------------------------------------------------------------ our research question
def test_late_signal_costs_capacity_and_more_so_with_a_big_budget():
    small0 = avg("heavy", "signal_budget", "peak_capacity", feedback_delay_s=0)
    small30 = avg("heavy", "signal_budget", "peak_capacity", feedback_delay_s=30)
    big = dict(max_ratio=2.0, min_per_s=100.0, max_tokens=3000.0)
    big0 = avg("heavy", "signal_budget", "peak_capacity", feedback_delay_s=0, **big)
    big30 = avg("heavy", "signal_budget", "peak_capacity", feedback_delay_s=30, **big)
    assert small30 > small0                               # a late signal always costs something
    assert small30 < 1.3 * small0                         # ... but a small budget bounds the damage
    assert big30 > 2.0 * big0                             # ... a big one does not


def test_local_failure_signal_makes_the_delay_harmless():
    a = avg("heavy", "adaptive_budget", "peak_capacity", feedback_delay_s=0)
    b = avg("heavy", "adaptive_budget", "peak_capacity", feedback_delay_s=30)
    assert abs(a - b) < 0.05 * a


def test_staleness_v1_stops_useful_retries_and_v2_keeps_them():
    none = avg("transient", "no_retry", "success_rate")
    v1 = avg("transient", "stale_budget_v1", "success_rate", feedback_delay_s=30)
    v2 = avg("transient", "stale_budget_v2", "success_rate", feedback_delay_s=30)
    assert abs(v1 - none) < 0.005                         # v1 behaves like "no retries" (after its first tokens)
    assert v2 > 0.99
    assert avg("transient", "stale_budget_v1", "success_rate", feedback_delay_s=0) > 0.999   # fresh signal: v1 is fine


def test_staleness_helps_when_the_signal_disappears():
    bo = (25.0, 150.0)
    plain = avg("heavy", "signal_budget", "peak_capacity", blackout=bo)
    v1 = avg("heavy", "stale_budget_v1", "peak_capacity", blackout=bo)
    v2 = avg("heavy", "stale_budget_v2", "peak_capacity", blackout=bo)
    assert v1 < v2 < plain                                # v2 sits between "trust blindly" and "stop everything"


# ------------------------------------------------------------------ RetryGuard family
def test_severity_adaptive_retryguard_reacts_inside_a_short_burst():
    assert avg("burst", "retryguard_fast", "peak_capacity") < 0.5 * avg("burst", "retryguard", "peak_capacity")
    assert avg("heavy", "retryguard_fast", "peak_capacity") < 0.5 * avg("heavy", "retryguard", "peak_capacity")
    # and it stays quiet when nothing is wrong
    assert abs(avg("stable", "retryguard_fast", "retries_per_request") - avg("stable", "backoff", "retries_per_request")) < 0.02


def test_hybrid_never_retries_more_than_the_budget_alone():
    assert avg("heavy", "guard_budget", "retries_per_request") <= avg("heavy", "retry_budget", "retries_per_request")
    assert avg("heavy", "guard_budget", "peak_capacity") <= 1.02 * avg("heavy", "retry_budget", "peak_capacity")


# ------------------------------------------------------------------ new metrics
def test_metrics_are_consistent_for_every_policy():
    for pol in ALL_POLICIES:
        m, ts = run(ALL_SCENARIOS["burst"], make_policy(pol), 1, CFG)
        assert m["finished"] <= m["total_requests"]
        assert m["p50_latency_s"] <= m["p95_latency_s"] <= m["p99_latency_s"]
        assert abs(m["success_rate"] + m["failure_rate"] - 1.0) < 1e-9
        assert m["amplification"] >= 1.0 - 1e-9 or pol == "circuit_breaker"   # the breaker may send LESS than 1 attempt
        assert 0.0 <= m["time_to_healthy_s"] <= CFG.duration
        assert len(ts["capacity"]) == int(CFG.duration)


if __name__ == "__main__":      # run without pytest:  python tests/test_extensions.py
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok  ", name)
