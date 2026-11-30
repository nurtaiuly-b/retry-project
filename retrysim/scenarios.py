"""Load scenarios. Service B starts with capacity mu0 = 100 req/s (see SimConfig).

Each scenario gives the NEW-request arrival rate lambda(t) in req/s.
rho = lambda / mu0 is the load relative to Service B's starting capacity.

Extension scenarios may also give:
  error_rate(t)       share of ACCEPTED attempts that fail anyway (transient errors)
  capacity_factor(t)  share of B's capacity that is alive (partial failure of B)
"""
from dataclasses import dataclass
from typing import Callable, Optional


@dataclass(frozen=True)
class Scenario:
    name: str
    description: str
    rate: Callable[[float], float]
    error_rate: Optional[Callable[[float], float]] = None
    capacity_factor: Optional[Callable[[float], float]] = None


SCENARIOS = {
    "stable": Scenario(
        "stable",
        "Balanced system: 80 req/s into capacity 100 (rho = 0.8). Retries should be harmless.",
        lambda t: 80.0,
    ),
    "mild": Scenario(
        "mild",
        "Mild overload: load jumps 80 -> 120 req/s at t=30s (rho = 1.2). B scales late.",
        lambda t: 80.0 if t < 30 else 120.0,
    ),
    "heavy": Scenario(
        "heavy",
        "Heavy overload: load jumps 80 -> 250 req/s at t=30s (rho = 2.5). B scales late.",
        lambda t: 80.0 if t < 30 else 250.0,
    ),
    "burst": Scenario(
        "burst",
        "Short DDoS-like burst: +400 req/s for 10s at t=30s, then back to 80 req/s.",
        lambda t: 480.0 if 30 <= t < 40 else 80.0,
    ),
}

# --- extension scenarios (not part of the baseline benchmark, see run_extended.py) ---
EXT_SCENARIOS = {
    "transient": Scenario(
        "transient",
        "Transient errors: 60 req/s, B is NOT overloaded, but 30% of attempts fail for 60s "
        "(t=30..90s). Here a retry is useful.",
        lambda t: 60.0,
        error_rate=lambda t: 0.3 if 30 <= t < 90 else 0.0,
    ),
    "degrade": Scenario(
        "degrade",
        "Partial failure: load stays 80 req/s, but half of B's replicas are down for 60s "
        "(t=30..90s, capacity 100 -> 50).",
        lambda t: 80.0,
        capacity_factor=lambda t: 0.5 if 30 <= t < 90 else 1.0,
    ),
}
ALL_SCENARIOS = {**SCENARIOS, **EXT_SCENARIOS}
