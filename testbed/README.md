# Testbed: the same retry policies on real HTTP microservices

The simulator in `../retrysim` is a model. This folder checks its conclusions on a small real
distributed system: four HTTP services in Docker containers that call each other over the network,
with real queues, real timeouts and real retries at two layers.

```
 load generator ──► gateway ──► orders ──┬──► inventory   ← bottleneck, ~100 req/s
   (users, no                            └──► payment       ~200 req/s
    retries)
```

* Every service is the same Python program (`service/app.py`, aiohttp): W workers, a fixed processing
  time, a bounded queue. Queue full or waited longer than 1 s -> `503`.
* Callers retry at two layers (gateway -> orders, orders -> inventory/payment): up to 4 x 4 = 16
  attempts on inventory for one user request.
* Each service publishes its overload level at `GET /load`; the answer is the value measured
  `feedback_delay_ms` ago, so the **overload signal arrives late by a chosen amount**.
* `docker-compose.yml` starts two identical copies of the four services ("shop A" and "shop B") so the
  dashboard can run two policies side by side on exactly the same traffic.

## Policies (`service/client.py`)

| Testbed name | Simulator name | Behaviour |
|---|---|---|
| `none` | `no_retry` | never retry |
| `backoff` | `jitter` | up to 3 retries, exponential backoff with full jitter |
| `static` | `retry_budget` | fixed retry budget (10 % of calls) |
| `adaptive` | `adaptive_budget` | budget shrinks with max(remote signal, local failure rate) |
| `signal` | `signal_budget` | budget shrinks with the remote signal only |
| `adaptive_stale`, `signal_stale` | `stale_budget_v1` | old signal = "overloaded" |
| `signal_stale_v2` | `stale_budget_v2` | our fix: age relative to the normal delay, fallback to half the budget |
| `retryguard` | `retryguard` | Algorithm 1 of the paper (detection interval 2 s here, because a run lasts 30 s) |
| `guard_budget` | `guard_budget` | static budget + RetryGuard switch |
| `cb` | `circuit_breaker` | circuit breaker |

## Scenarios (`runner/scenarios.py`), 30 s each

| Scenario | What happens |
|---|---|
| `burst` | 60 req/s, then 150 req/s for 8 s (1.5 x the bottleneck), then 60 again |
| `degrade` | 60 req/s; inventory is 2 x slower for 10 s (partial failure) |
| `transient` | 60 req/s; inventory fails 30 % of requests for 6 s but is not overloaded |

## Run

```bash
docker compose up -d --build                 # 9 containers: shop A, shop B, dashboard
# live dashboard with five one-click stories:  http://localhost:8080

docker compose run --rm runner python -m runner.experiment --delays 0,3000 --reps 2      # everything
docker compose run --rm runner python -m runner.experiment \
    --scenarios burst --policies backoff,retryguard --delays 0 --reps 1 --out results/demo   # 1 minute
docker compose run --rm runner python -c "import runner.analyze as a; a.RESULTS='results/ext'; a.main()"

docker compose down
```

An interrupted experiment can be restarted; finished runs are skipped. Do not run an experiment and
dashboard stories at the same time: both send traffic to shop A.

## Results

* `results_baseline/` - the first full matrix: 3 scenarios x 3 delays (0 / 1 / 3 s) x 8 policies x 2
  repeats = 144 runs (`summary.md`, figures).
* `results/ext/` - the validation of the extension policies (RetryGuard, hybrid, staleness v2).

The main README of the project compares these numbers with the simulator.
