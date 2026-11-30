"""Experiment scenarios.

phases:  (start_s, end_s, user requests per second)   - Poisson arrivals
events:  (time_s, service, config changes)             - failure injection
overload: (start_s, end_s) of the "bad" period          - for recovery time

The bottleneck (inventory) handles about 100 requests/s.
"""

SCENARIOS = {
    # Sudden burst: users send 150 req/s for 8 s (1.5x the bottleneck capacity).
    "burst": {
        "duration": 30,
        "phases": [(0, 8, 60), (8, 16, 150), (16, 30, 60)],
        "events": [],
        "overload": (8, 16),
    },
    # Sustained overload: inventory becomes 2x slower for 10 s (capacity 100 -> 50 req/s)
    # while users keep sending 60 req/s.
    "degrade": {
        "duration": 30,
        "phases": [(0, 30, 60)],
        "events": [(8, "inventory", {"capacity_factor": 0.5}),
                   (18, "inventory", {"capacity_factor": 1.0})],
        "overload": (8, 18),
    },
    # Temporary failures: inventory fails 30% of requests with HTTP 500 for 6 s,
    # but it is NOT overloaded. Here retries are supposed to help.
    "transient": {
        "duration": 30,
        "phases": [(0, 30, 60)],
        "events": [(8, "inventory", {"error_rate": 0.3}),
                   (14, "inventory", {"error_rate": 0.0})],
        "overload": (8, 14),
    },
}

POLICIES = ["none", "backoff", "static", "adaptive", "adaptive_stale", "signal", "signal_stale", "signal_stale_v2",
            "retryguard", "guard_budget", "cb"]

SERVICES = {
    "gateway": "http://gateway:8000",
    "orders": "http://orders:8000",
    "inventory": "http://inventory:8000",
    "payment": "http://payment:8000",
}
