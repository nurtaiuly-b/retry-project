"""retrysim - a small simulator for studying retry storms (baseline paper: RetryGuard).

POLICIES / SCENARIOS          the baseline set (RetryGuard re-implementation)
EXT_POLICIES / EXT_SCENARIOS  our extensions (delayed overload feedback, hybrids, new failures)
ALL_POLICIES / ALL_SCENARIOS  both together
"""
from .engine import SimConfig, run
from .policies import POLICIES
from .policies_ext import ALL_POLICIES, EXT_POLICIES, OverloadSignal, make_policy
from .scenarios import ALL_SCENARIOS, EXT_SCENARIOS, SCENARIOS

__all__ = ["SimConfig", "run", "POLICIES", "EXT_POLICIES", "ALL_POLICIES", "make_policy",
           "SCENARIOS", "EXT_SCENARIOS", "ALL_SCENARIOS", "OverloadSignal"]
