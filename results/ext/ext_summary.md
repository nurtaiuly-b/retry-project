# Extension experiments - summary tables

Mean over seeds. Baseline set-up of the simulator (B starts at 100 req/s, slow autoscaler).

## 1. All policies x all scenarios (20 seeds)

### stable
Balanced system: 80 req/s into capacity 100 (rho = 0.8). Retries should be harmless.

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0 | 1 | 100 | 0 | 0 |
| Exp. backoff | 0 | 1 | 100 | 0 | 0 |
| Backoff + jitter | 0 | 1 | 100 | 0 | 0 |
| Retry budget | 0 | 1 | 100 | 0 | 0 |
| Circuit breaker | 0 | 1 | 100 | 0 | 0 |
| No retries | 0 | 1 | 100 | 0 | 0 |
| Adaptive budget | 0 | 1 | 100 | 0 | 0 |
| Adaptive budget, remote signal only | 0 | 1 | 100 | 0 | 0 |
| Staleness-aware v1 (old signal = overloaded) | 0 | 1 | 100 | 0 | 0 |
| Staleness-aware v2 (our fix) | 0 | 1 | 100 | 0 | 0 |
| RetryGuard, severity-adaptive | 0 | 1 | 100 | 0 | 0 |
| RetryGuard + budget (hybrid) | 0 | 1 | 100 | 0 | 0 |

### mild
Mild overload: load jumps 80 -> 120 req/s at t=30s (rho = 1.2). B scales late.

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0.128 | 0.977 | 386 | 3.1 | 0 |
| Exp. backoff | 0.306 | 0.978 | 442 | 3.1 | 0 |
| Backoff + jitter | 0.303 | 0.978 | 436 | 1.98 | 35.1 |
| Retry budget | 0.0454 | 0.977 | 179 | 0.3 | 45.8 |
| Circuit breaker | 0.0727 | 0.908 | 151 | 1.5 | 0 |
| No retries | 0 | 0.973 | 135 | 0 | 83.8 |
| Adaptive budget | 0.027 | 0.976 | 157 | 0.11 | 65 |
| Adaptive budget, remote signal only | 0.027 | 0.976 | 157 | 0.11 | 65 |
| Staleness-aware v1 (old signal = overloaded) | 0.027 | 0.976 | 157 | 0.11 | 65 |
| Staleness-aware v2 (our fix) | 0.027 | 0.976 | 157 | 0.11 | 65 |
| RetryGuard, severity-adaptive | 0.0115 | 0.977 | 159 | 0.25 | 0 |
| RetryGuard + budget (hybrid) | 0.039 | 0.977 | 179 | 0.28 | 46 |

### heavy
Heavy overload: load jumps 80 -> 250 req/s at t=30s (rho = 2.5). B scales late.

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0.237 | 0.913 | 1,311 | 3.1 | 70 |
| Exp. backoff | 0.566 | 0.916 | 1,340 | 3.1 | 71.4 |
| Backoff + jitter | 0.567 | 0.915 | 1,344 | 1.91 | 71 |
| Retry budget | 0.0425 | 0.907 | 354 | 0.1 | 80 |
| Circuit breaker | 0.139 | 0.865 | 362 | 1.5 | 76 |
| No retries | 0 | 0.901 | 278 | 0 | 90 |
| Adaptive budget | 0.0129 | 0.904 | 300 | 0.1 | 87.1 |
| Adaptive budget, remote signal only | 0.0129 | 0.904 | 300 | 0.1 | 87.1 |
| Staleness-aware v1 (old signal = overloaded) | 0.0129 | 0.904 | 300 | 0.1 | 87.1 |
| Staleness-aware v2 (our fix) | 0.0129 | 0.904 | 300 | 0.1 | 87.1 |
| RetryGuard, severity-adaptive | 0.00974 | 0.908 | 323 | 0.02 | 80.8 |
| RetryGuard + budget (hybrid) | 0.0173 | 0.907 | 354 | 0.1 | 80 |

### burst
Short DDoS-like burst: +400 req/s for 10s at t=30s, then back to 80 req/s.

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0.502 | 0.917 | 1,055 | 3.1 | 15.9 |
| Exp. backoff | 0.502 | 0.917 | 1,055 | 3.1 | 15.9 |
| Backoff + jitter | 0.493 | 0.916 | 1,040 | 1.9 | 13.9 |
| Retry budget | 0.0306 | 0.915 | 286 | 0.1 | 10.9 |
| Circuit breaker | 0.179 | 0.894 | 439 | 0.82 | 16 |
| No retries | 0 | 0.914 | 237 | 0 | 10.1 |
| Adaptive budget | 0.00971 | 0.914 | 253 | 0 | 10 |
| Adaptive budget, remote signal only | 0.00971 | 0.914 | 253 | 0 | 10 |
| Staleness-aware v1 (old signal = overloaded) | 0.00971 | 0.914 | 253 | 0 | 10 |
| Staleness-aware v2 (our fix) | 0.00971 | 0.914 | 253 | 0 | 10 |
| RetryGuard, severity-adaptive | 0.0637 | 0.914 | 341 | 0.3 | 10.2 |
| RetryGuard + budget (hybrid) | 0.0306 | 0.915 | 286 | 0.1 | 10.9 |

### transient
Transient errors: 60 req/s, B is NOT overloaded, but 30% of attempts fail for 60s (t=30..90s). Here a retry is useful.

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0.0512 | 1 | 100 | 0.68 | 0 |
| Exp. backoff | 0.0512 | 1 | 100 | 0.68 | 0 |
| Backoff + jitter | 0.0514 | 1 | 100 | 0.41 | 0 |
| Retry budget | 0.0512 | 1 | 100 | 0.68 | 0 |
| Circuit breaker | 0.0512 | 1 | 100 | 0.68 | 0 |
| No retries | 0 | 0.964 | 100 | 0 | 60 |
| Adaptive budget | 0.0269 | 0.983 | 100 | 0.29 | 0 |
| Adaptive budget, remote signal only | 0.0512 | 1 | 100 | 0.68 | 0 |
| Staleness-aware v1 (old signal = overloaded) | 0.0512 | 1 | 100 | 0.68 | 0 |
| Staleness-aware v2 (our fix) | 0.0512 | 1 | 100 | 0.68 | 0 |
| RetryGuard, severity-adaptive | 0.0512 | 1 | 100 | 0.68 | 0 |
| RetryGuard + budget (hybrid) | 0.0512 | 1 | 100 | 0.68 | 0 |

### degrade
Partial failure: load stays 80 req/s, but half of B's replicas are down for 60s (t=30..90s, capacity 100 -> 50).

| Policy | Retries / request | Success rate | Peak capacity of B | p99 latency in the event (s) | Time to healthy (s) |
|---|---|---|---|---|---|
| RetryGuard | 0.18 | 0.955 | 346 | 3.1 | 60 |
| Exp. backoff | 0.375 | 0.957 | 369 | 3.1 | 63 |
| Backoff + jitter | 0.375 | 0.957 | 367 | 2 | 61.5 |
| Retry budget | 0.0461 | 0.955 | 128 | 0.25 | 60 |
| Circuit breaker | 0.0935 | 0.903 | 112 | 1.5 | 65 |
| No retries | 0 | 0.955 | 100 | 0 | 60 |
| Adaptive budget | 0.0162 | 0.955 | 102 | 0.1 | 60.1 |
| Adaptive budget, remote signal only | 0.0162 | 0.955 | 102 | 0.1 | 60.1 |
| Staleness-aware v1 (old signal = overloaded) | 0.0162 | 0.955 | 102 | 0.1 | 60.1 |
| Staleness-aware v2 (our fix) | 0.0162 | 0.955 | 102 | 0.1 | 60.1 |
| RetryGuard, severity-adaptive | 0.0119 | 0.955 | 107 | 0.16 | 60 |
| RetryGuard + budget (hybrid) | 0.0268 | 0.955 | 128 | 0.11 | 60.1 |

## 2. Delay of the overload signal (10 seeds)

Peak capacity of B (req/s; lower = less over-scaling) and, for `transient`, the success rate.

### mild - peak capacity of B

| Policy | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| Retry budget | 179 | 179 | 179 | 179 | 179 |
| Adaptive budget | 158 | 154 | 155 | 156 | 158 |
| Adaptive budget, remote signal only | 158 | 162 | 164 | 168 | 179 |
| Staleness-aware v1 (old signal = overloaded) | 158 | 162 | 141 | 134 | 134 |
| Staleness-aware v2 (our fix) | 158 | 162 | 164 | 168 | 175 |

### heavy - peak capacity of B

| Policy | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| Retry budget | 354 | 354 | 354 | 354 | 354 |
| Adaptive budget | 300 | 299 | 298 | 299 | 300 |
| Adaptive budget, remote signal only | 300 | 302 | 306 | 318 | 354 |
| Staleness-aware v1 (old signal = overloaded) | 300 | 302 | 284 | 277 | 277 |
| Staleness-aware v2 (our fix) | 300 | 302 | 306 | 318 | 348 |

### burst - peak capacity of B

| Policy | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| Retry budget | 286 | 286 | 286 | 286 | 286 |
| Adaptive budget | 253 | 253 | 253 | 253 | 253 |
| Adaptive budget, remote signal only | 253 | 256 | 263 | 286 | 286 |
| Staleness-aware v1 (old signal = overloaded) | 253 | 256 | 244 | 237 | 237 |
| Staleness-aware v2 (our fix) | 253 | 256 | 263 | 286 | 280 |

### degrade - peak capacity of B

| Policy | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| Retry budget | 128 | 128 | 128 | 128 | 128 |
| Adaptive budget | 101 | 101 | 101 | 101 | 101 |
| Adaptive budget, remote signal only | 101 | 107 | 109 | 112 | 128 |
| Staleness-aware v1 (old signal = overloaded) | 101 | 107 | 100 | 100 | 100 |
| Staleness-aware v2 (our fix) | 101 | 107 | 109 | 112 | 122 |

### transient - success rate

| Policy | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| Retry budget | 0.9999 | 0.9999 | 0.9999 | 0.9999 | 0.9999 |
| Adaptive budget | 0.9827 | 0.9827 | 0.9827 | 0.9827 | 0.9827 |
| Adaptive budget, remote signal only | 0.9999 | 0.9999 | 0.9999 | 0.9999 | 0.9999 |
| Staleness-aware v1 (old signal = overloaded) | 0.9999 | 0.9999 | 0.9735 | 0.9642 | 0.9642 |
| Staleness-aware v2 (our fix) | 0.9999 | 0.9999 | 0.9999 | 0.9999 | 0.9982 |

## 3. Size of the budget x delay of the signal (10 seeds)

Peak capacity of B in the `heavy` scenario. A late signal costs more when the budget is larger.

### Adaptive budget, remote signal only

| Max budget | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| 20 % | 300 | 302 | 306 | 318 | 354 |
| 50 % | 327 | 337 | 345 | 375 | 470 |
| 100 % | 342 | 358 | 406 | 469 | 662 |
| 200 % | 364 | 389 | 449 | 650 | 1,047 |

### Adaptive budget

| Max budget | delay 0 s | delay 1 s | delay 3 s | delay 10 s | delay 30 s |
|---|---|---|---|---|---|
| 20 % | 300 | 299 | 298 | 299 | 300 |
| 50 % | 327 | 319 | 316 | 311 | 314 |
| 100 % | 342 | 333 | 330 | 331 | 333 |
| 200 % | 364 | 359 | 361 | 361 | 364 |

## 4. Signal blackout: no overload signal from t = 25 s to 150 s (10 seeds)

| Policy | heavy: peak capacity | burst: peak capacity | degrade: peak capacity | transient: success rate |
|---|---|---|---|---|
| Retry budget | 354 | 286 | 128 | 0.9999 |
| Adaptive budget | 300 | 253 | 101 | 0.9827 |
| Adaptive budget, remote signal only | 354 | 286 | 128 | 0.9999 |
| Staleness-aware v1 (old signal = overloaded) | 277 | 237 | 100 | 0.9642 |
| Staleness-aware v2 (our fix) | 316 | 263 | 106 | 0.9829 |
