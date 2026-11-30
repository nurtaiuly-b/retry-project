"""Extension policies: our contribution on top of the RetryGuard baseline.

Research question (from our proposal, "Adaptive Retry Budgeting under Delayed Overload
Feedback"): an adaptive retry budget shrinks when the callee says "I am overloaded".
That signal is never instant in a real system (monitoring pipelines, health-check
intervals, gossip). What happens when it arrives LATE, or stops arriving at all?

Policies added here (all share exponential backoff for the timing of a retry):

  adaptive_budget   budget = max_ratio * (1 - L)^2, where L = max(remote signal, local failure rate)
  signal_budget     the same, but L = remote signal ONLY  -> isolates the effect of the delay
  stale_budget_v1   signal_budget + "do not trust an old signal: assume OVERLOADED"   (proposal idea)
  stale_budget_v2   our fix of v1: age is measured against the NORMAL delay of the signal,
                    and an untrusted signal falls back to a small fixed budget, not to zero
  retryguard_fast   RetryGuard whose detection gets faster when the overload is severe
  guard_budget      hybrid: a retry budget (acts at once) + RetryGuard's full stop (acts when overload lasts)

The engine is not aware of any of this: a policy sees (offered, rejected, errors) every
step and delays that information itself (class OverloadSignal).
"""
from __future__ import annotations

import math
from collections import deque

from .policies import POLICIES, Policy, RetryBudget, RetryGuard


class OverloadSignal:
    """What the caller knows about B's overload, and how OLD that knowledge is.

    Every `sample_s` seconds B's overload level is measured: level = rejected / offered (0..1).
    The caller sees a sample only `delay_s` seconds after it was measured.
    During a `blackout` (t0, t1) samples are lost: the feedback channel itself is down
    (a partial failure of the monitoring path), so the caller keeps its last value and
    that value gets older and older.
    """

    def __init__(self, delay_s: float = 0.0, sample_s: float = 1.0, blackout=None, count_errors: bool = False):
        self.delay_s, self.sample_s, self.blackout, self.count_errors = delay_s, sample_s, blackout, count_errors
        self.reset()

    def reset(self):
        self.t = 0.0
        self._off = self._bad = 0
        self._acc_t = 0.0
        self.queue: deque = deque()     # samples on their way to the caller: (measured_at, level)
        self.value = 0.0                # newest level the caller has seen
        self.measured_at = 0.0          # when that level was measured
        self.base_age = None            # normal age of a freshly delivered sample (= the usual delay)

    def observe(self, offered: int, rejected: int, dt: float, errors: int = 0):
        self.t += dt
        self._off += offered
        self._bad += rejected + (errors if self.count_errors else 0)
        self._acc_t += dt
        if self._acc_t + 1e-9 >= self.sample_s:
            level = self._bad / self._off if self._off > 0 else 0.0
            lost = self.blackout is not None and self.blackout[0] <= self.t < self.blackout[1]
            if not lost:
                self.queue.append((self.t, level))
            self._off = self._bad = 0
            self._acc_t = 0.0
        while self.queue and self.queue[0][0] + self.delay_s <= self.t + 1e-9:
            self.measured_at, self.value = self.queue.popleft()
            age = self.t - self.measured_at
            self.base_age = age if self.base_age is None else min(self.base_age, age)

    @property
    def age(self) -> float:
        """Seconds since the visible level was measured."""
        return self.t - self.measured_at

    @property
    def excess_age(self) -> float:
        """How much OLDER the visible level is than a normally delivered one."""
        return max(0.0, self.age - (self.base_age or 0.0))


class AdaptiveBudget(RetryBudget):
    """Retry budget that shrinks when the callee is overloaded.

    g = budget fraction in 0..1.  Tokens gained per new request = max_ratio * g,
    the bucket itself also shrinks to max_tokens * g, so the reaction is immediate.

      stale = "off":  g = (1 - L)^2                      L = remote signal
      stale = "v1":   L' = trust * L + (1 - trust) * 1   an old signal counts as "overloaded"
                      trust falls from 1 to 0 between age = fresh_s and fresh_s + decay_s
      stale = "v2":   g = trust * (1 - L)^2 + (1 - trust) * fallback
                      trust uses the EXCESS age (age above the normal delay), and an
                      untrusted signal gives a modest fixed budget instead of none.
      use_local:      g is also limited by the caller's own failure rate (no delay).
    """

    name = "adaptive_budget"
    label = "Adaptive budget"
    use_local = True
    stale = "off"

    def __init__(self, max_ratio=0.2, min_per_s=10.0, max_tokens=300.0, feedback_delay_s=0.0, blackout=None,
                 fresh_s=2.0, decay_s=3.0, fallback=0.5, sample_s=1.0, use_local=None, stale=None, **kw):
        super().__init__(ratio=max_ratio, min_per_s=min_per_s, max_tokens=max_tokens, **kw)
        self.feedback_delay_s, self.blackout = feedback_delay_s, blackout
        self.fresh_s, self.decay_s, self.fallback, self.sample_s = fresh_s, decay_s, fallback, sample_s
        if use_local is not None:
            self.use_local = use_local
        if stale is not None:
            self.stale = stale

    def reset(self, cfg):
        super().reset(cfg)
        self.remote = OverloadSignal(self.feedback_delay_s, self.sample_s, self.blackout)
        self.local = OverloadSignal(0.0, self.sample_s, None, count_errors=True)
        self.last_g = 1.0

    def _trust(self, age: float) -> float:
        if age <= self.fresh_s:
            return 1.0
        return max(0.0, 1.0 - (age - self.fresh_s) / self.decay_s)

    def budget_fraction(self) -> float:
        L = min(1.0, self.remote.value)
        if self.stale == "v1":
            trust = self._trust(self.remote.age)
            L = trust * L + (1.0 - trust) * 1.0
            g = (1.0 - L) ** 2
        elif self.stale == "v2":
            trust = self._trust(self.remote.excess_age)
            g = trust * (1.0 - L) ** 2 + (1.0 - trust) * self.fallback
        else:
            g = (1.0 - L) ** 2
        if self.use_local:
            g = min(g, (1.0 - min(1.0, self.local.value)) ** 2)
        return g

    def on_new(self, n, dt):
        g = self.last_g = self.budget_fraction()
        self.tokens = min(self.max_tokens * g, self.tokens + g * (self.ratio * n + self.min_per_s * dt))

    def observe(self, offered, rejected, dt, errors=0):
        self.remote.observe(offered, rejected, dt, 0)
        self.local.observe(offered, rejected, dt, errors)


class SignalBudget(AdaptiveBudget):
    name = "signal_budget"
    label = "Adaptive budget, remote signal only"
    use_local = False


class StaleBudgetV1(AdaptiveBudget):
    name = "stale_budget_v1"
    label = "Staleness-aware v1 (old signal = overloaded)"
    use_local = False
    stale = "v1"


class StaleBudgetV2(AdaptiveBudget):
    name = "stale_budget_v2"
    label = "Staleness-aware v2 (our fix)"
    use_local = False
    stale = "v2"


class RetryGuardFast(RetryGuard):
    """RetryGuard with severity-adaptive detection.

    The baseline needs `interval_s` seconds above the threshold before it turns retries
    off, whatever the rejection rate is. Our sweep shows that this interval is what
    matters most. Here every sample above the threshold counts (rate / threshold)^power
    times: just above the threshold -> as patient as the paper; far above it -> off in a
    few seconds. Turning retries back ON stays slow (full interval) to avoid flapping.
    """

    name = "retryguard_fast"
    label = "RetryGuard, severity-adaptive"

    def __init__(self, power=2.0, **kw):
        super().__init__(**kw)
        self.power = power

    def observe(self, offered, rejected, dt, errors=0):
        self._off += offered
        self._rej += rejected
        self._t += dt
        if self._t + 1e-9 < self.sample_s:
            return
        rate = self._rej / self._off if self._off > 0 else 0.0
        self._off = self._rej = 0
        self._t = 0.0
        if rate < self.threshold:
            self.low += 1
            self.high = 0
        elif rate > self.threshold:
            self.high += (rate / self.threshold) ** self.power
            self.low = 0
        else:
            self.low = self.high = 0
        if self.low >= self.need:
            self.retries_on = True
        elif self.high >= self.need:
            self.retries_on = False


class GuardBudget(RetryGuard):
    """Hybrid: a Linkerd-style retry budget AND RetryGuard's on/off switch.

    The budget limits retries from the very first second (no detection time), RetryGuard
    then removes the remaining, useless retries when the overload lasts.
    """

    name = "guard_budget"
    label = "RetryGuard + budget (hybrid)"

    def __init__(self, ratio=0.2, min_per_s=10.0, max_tokens=300.0, **kw):
        super().__init__(**kw)
        self.ratio, self.min_per_s, self.max_tokens = ratio, min_per_s, max_tokens

    def reset(self, cfg):
        super().reset(cfg)
        self.tokens = self.max_tokens

    def on_new(self, n, dt):
        self.tokens = min(self.max_tokens, self.tokens + self.ratio * n + self.min_per_s * dt)

    def allow(self, n, attempt):
        if not self.retries_on:
            return 0
        a = int(min(n, math.floor(self.tokens)))
        self.tokens -= a
        return a


# name -> factory. Order = plotting order.
EXT_POLICIES = {
    "adaptive_budget": AdaptiveBudget,
    "signal_budget": SignalBudget,
    "stale_budget_v1": StaleBudgetV1,
    "stale_budget_v2": StaleBudgetV2,
    "retryguard_fast": RetryGuardFast,
    "guard_budget": GuardBudget,
}
ALL_POLICIES = {**POLICIES, **EXT_POLICIES}


def make_policy(name: str, **kwargs) -> Policy:
    """Create a fresh policy object by name (baseline or extension)."""
    return ALL_POLICIES[name](**kwargs)
