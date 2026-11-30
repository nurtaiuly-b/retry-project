"""HTTP client used by a service to call one downstream service, with a retry policy.

The same policies as in the simulator (retrysim/), here on real HTTP calls:

  none             one attempt, never retry.
  backoff          up to 3 retries, exponential backoff with full jitter.
  static           backoff + a fixed retry budget: retries may be at most ~10% of calls.
  adaptive         budget that shrinks when overload is seen (remote /load signal OR local failure rate).
  signal           adaptive budget driven ONLY by the remote /load signal (isolates the signal delay).
  adaptive_stale / signal_stale     + staleness v1: an old signal counts as "overloaded".
  signal_stale_v2  staleness v2 (our fix): age is measured against the NORMAL delay of the
                   signal; an untrusted signal gives a small fixed budget instead of none.
  retryguard       RetryGuard (Algorithm 1 of the paper): rejection rate above the threshold
                   for `rg_interval_s` -> retries OFF; below it for the same time -> ON.
  guard_budget     hybrid: static budget AND RetryGuard's switch.
  cb               circuit breaker: after many failures stop calling for 1 s, then one probe.

Retry budget = token bucket. Every new call adds `ratio` tokens (max 10); every retry
costs 1 token. ratio = 0.1 means "at most 1 retry per 10 calls".
"""
import asyncio
import random
import time
from collections import deque

import aiohttp

MAX_RETRIES = {"none": 0, "backoff": 3, "static": 3, "adaptive": 3, "adaptive_stale": 3, "signal": 3,
               "signal_stale": 3, "signal_stale_v2": 3, "retryguard": 3, "guard_budget": 3, "cb": 2}
ADAPTIVE = {  # policy -> (staleness mode, also use local failure rate)
    "adaptive": ("off", True), "adaptive_stale": ("v1", True),
    "signal": ("off", False), "signal_stale": ("v1", False), "signal_stale_v2": ("v2", False),
}
BACKOFF_BASE_S = 0.025      # first retry waits up to 50 ms, then 100, 200 (cap 400 ms)
BACKOFF_CAP_S = 0.4
STATIC_RATIO = 0.1          # static budget: retries <= 10% of calls
ADAPTIVE_MAX_RATIO = 0.2    # adaptive budget when everything is healthy: 20%
BUCKET_CAP = 10.0
WINDOW_S = 2.0              # local failure-rate window
MIN_SAMPLES = 10
CB_MIN_CALLS = 20
CB_FAILURE_THRESHOLD = 0.5
CB_OPEN_S = 1.0
LOAD_POLL_S = 0.1           # how often we ask the downstream for its /load
FRESH_S = 0.3               # staleness: signals younger than this are fully trusted
STALE_DECAY_S = 1.5         # ... trust falls to zero over the next 1.5 s
V2_FALLBACK = 0.5           # staleness v2: share of the full budget used when the signal is not trusted
RG_THRESHOLD = 0.2          # RetryGuard: rejection rate that counts as overload
RG_SAMPLE_S = 0.5           # RetryGuard: one rejection-rate sample every 0.5 s
OVERLOAD_KINDS = ("http_503", "http_502", "timeout")   # what RetryGuard counts as a rejection


class Downstream:
    def __init__(self, name, url, cfg, session):
        self.name = name
        self.url = url
        self.cfg = cfg
        self.session = session
        self.reset()

    def reset(self):
        self.stats = dict(calls=0, attempts=0, retries=0, ok=0, failed=0,
                          budget_denied=0, cb_fast_fail=0, guard_denied=0)
        self.tokens = 0.0
        self.window = deque()          # (monotonic time, ok) of recent attempts
        self.remote_load = 0.0
        self.remote_measured_at = time.time()
        self.base_age = None           # normal age of a fresh signal (= its usual delay)
        self.cb_state = "closed"
        self.cb_open_until = 0.0
        self.cb_probe = False
        # RetryGuard state
        self.rg_on = True
        self.rg_low = self.rg_high = 0
        self.rg_att = self.rg_rej = 0
        self.rg_t0 = time.monotonic()

    # ---------- network ----------
    async def _net_delay(self):
        d = self.cfg["network_delay_ms"] + random.uniform(-1, 1) * self.cfg["network_jitter_ms"]
        await asyncio.sleep(max(0.0, d) / 1000)

    async def _attempt(self):
        self.stats["attempts"] += 1
        await self._net_delay()
        timeout = aiohttp.ClientTimeout(total=self.cfg["attempt_timeout_ms"] / 1000)
        try:
            async with self.session.get(self.url + "/work", timeout=timeout) as resp:
                await resp.read()
                if resp.status == 200:
                    return True, "ok"
                return False, f"http_{resp.status}"
        except asyncio.TimeoutError:
            return False, "timeout"
        except aiohttp.ClientError:
            return False, "conn_error"

    async def poll_load(self):
        """Background task: keep the latest overload signal of the downstream."""
        while True:
            try:
                await self._net_delay()
                async with self.session.get(self.url + "/load",
                                            timeout=aiohttp.ClientTimeout(total=0.5)) as resp:
                    data = await resp.json()
                    self.remote_load = float(data["load"])
                    self.remote_measured_at = float(data["measured_at"])
                    age = max(0.0, time.time() - self.remote_measured_at)
                    self.base_age = age if self.base_age is None else min(self.base_age, age)
            except Exception:
                pass   # no fresh signal this time -> it simply gets older
            await asyncio.sleep(LOAD_POLL_S)

    # ---------- local failure rate ----------
    def _prune(self, now):
        while self.window and self.window[0][0] < now - WINDOW_S:
            self.window.popleft()

    def failure_rate(self):
        self._prune(time.monotonic())
        if len(self.window) < MIN_SAMPLES:
            return 0.0
        return sum(1 for _, ok in self.window if not ok) / len(self.window)

    # ---------- overload estimate ----------
    def signal_age(self):
        return max(0.0, time.time() - self.remote_measured_at)

    @staticmethod
    def _trust(age):
        return 1.0 if age <= FRESH_S else max(0.0, 1.0 - (age - FRESH_S) / STALE_DECAY_S)

    def budget_fraction(self, stale, use_local):
        """Share (0..1) of the full adaptive budget that may be used right now."""
        load = min(1.0, self.remote_load)
        if stale == "v1":
            trust = self._trust(self.signal_age())
            load = trust * load + (1.0 - trust) * 1.0          # unknown -> assume overloaded
            g = (1.0 - load) ** 2
        elif stale == "v2":
            trust = self._trust(max(0.0, self.signal_age() - (self.base_age or 0.0)))
            g = trust * (1.0 - load) ** 2 + (1.0 - trust) * V2_FALLBACK
        else:
            g = (1.0 - load) ** 2
        if use_local:
            g = min(g, (1.0 - self.failure_rate()) ** 2)
        return g

    def effective_load(self, stale_aware, use_local):
        """Kept for the dashboard / older callers: 1 - sqrt(budget fraction)."""
        return 1.0 - self.budget_fraction("v1" if stale_aware else "off", use_local) ** 0.5

    # ---------- retry budget ----------
    def _deposit(self):
        policy = self.cfg["policy"]
        if policy in ("static", "guard_budget"):
            ratio = STATIC_RATIO
        elif policy in ADAPTIVE:
            stale, use_local = ADAPTIVE[policy]
            ratio = ADAPTIVE_MAX_RATIO * self.budget_fraction(stale, use_local)
        else:
            return
        self.tokens = min(BUCKET_CAP, self.tokens + ratio)

    def _take_token(self):
        if self.tokens >= 1.0:
            self.tokens -= 1.0
            return True
        self.stats["budget_denied"] += 1
        return False

    def _may_retry(self):
        policy = self.cfg["policy"]
        if policy in ("backoff", "cb"):
            return True
        if policy == "retryguard":
            if not self.rg_on:
                self.stats["guard_denied"] += 1
            return self.rg_on
        if policy == "guard_budget":
            if not self.rg_on:
                self.stats["guard_denied"] += 1
                return False
            return self._take_token()
        if policy == "static" or policy in ADAPTIVE:
            return self._take_token()
        return False

    # ---------- RetryGuard (Algorithm 1) ----------
    def _retryguard(self, now, kind):
        self.rg_att += 1
        if kind in OVERLOAD_KINDS:
            self.rg_rej += 1
        if now - self.rg_t0 < RG_SAMPLE_S:
            return
        rate = self.rg_rej / self.rg_att if self.rg_att else 0.0
        self.rg_att = self.rg_rej = 0
        self.rg_t0 = now
        need = max(1, round(self.cfg.get("rg_interval_s", 2.0) / RG_SAMPLE_S))
        if rate < RG_THRESHOLD:
            self.rg_low += 1
            self.rg_high = 0
        elif rate > RG_THRESHOLD:
            self.rg_high += 1
            self.rg_low = 0
        else:
            self.rg_low = self.rg_high = 0
        if self.rg_low >= need:
            self.rg_on = True
        elif self.rg_high >= need:
            self.rg_on = False

    # ---------- circuit breaker ----------
    def _cb_allow(self):
        now = time.monotonic()
        if self.cb_state == "open":
            if now < self.cb_open_until:
                return False
            self.cb_state = "half_open"
            self.cb_probe = False
        if self.cb_state == "half_open":
            if self.cb_probe:
                return False
            self.cb_probe = True
        return True

    def _record(self, ok, kind="ok"):
        now = time.monotonic()
        self.window.append((now, ok))
        self._prune(now)
        policy = self.cfg["policy"]
        if policy in ("retryguard", "guard_budget"):
            self._retryguard(now, kind)
        if policy != "cb":
            return
        if self.cb_state == "half_open":
            self.cb_probe = False
            if ok:
                self.cb_state = "closed"
                self.window.clear()
            else:
                self.cb_state = "open"
                self.cb_open_until = now + CB_OPEN_S
        elif self.cb_state == "closed" and len(self.window) >= CB_MIN_CALLS:
            fails = sum(1 for _, k in self.window if not k)
            if fails / len(self.window) >= CB_FAILURE_THRESHOLD:
                self.cb_state = "open"
                self.cb_open_until = now + CB_OPEN_S
                self.window.clear()

    # ---------- one logical call (with retries) ----------
    async def call(self):
        self.stats["calls"] += 1
        self._deposit()
        policy = self.cfg["policy"]
        max_retries = MAX_RETRIES.get(policy, 0)
        attempt = 0
        while True:
            if policy == "cb" and not self._cb_allow():
                self.stats["cb_fast_fail"] += 1
                self.stats["failed"] += 1
                return False, "circuit_open"
            ok, kind = await self._attempt()
            self._record(ok, kind)
            if ok:
                self.stats["ok"] += 1
                return True, kind
            if attempt >= max_retries or not self._may_retry():
                self.stats["failed"] += 1
                return False, kind
            attempt += 1
            self.stats["retries"] += 1
            await asyncio.sleep(random.uniform(0, min(BACKOFF_CAP_S, BACKOFF_BASE_S * 2 ** attempt)))
