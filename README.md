# Retry storms: RetryGuard baseline, delayed overload feedback, and a real testbed

Course project (Parallel & Distributed Computing, one semester).

**Baseline paper:** *RetryGuard: Preventing Self-Inflicted and Attack-Driven Retry Storms in Cloud
Applications* (Tavori, Bremler-Barr, Levy, Lavi; arXiv:2511.23278).

**Idea of the paper:** when a downstream service stays overloaded for a long time (for example it
scales slower than the caller), retries make things worse: they multiply the load and the cloud bill.
RetryGuard watches the rejection rate and **turns retries off** while the overload lasts, and back on
when it is over. New requests are never blocked.

**What this project does - three parts:**

| Part | What | Where |
|---|---|---|
| 1. Baseline | Re-implementation of RetryGuard in a small simulator, compared with 5 other retry methods | `retrysim/`, `run_benchmarks.py`, `run_sweep.py` |
| 2. Our extension | **Delayed overload feedback**: adaptive retry budgets when the "I am overloaded" signal arrives late or is lost; a staleness-aware budget (v1), its flaw and our fix (v2); a faster RetryGuard; a hybrid | `retrysim/policies_ext.py`, `run_extended.py` |
| 3. Check on a real system | The same policies on **four real HTTP microservices in Docker**, plus two web UIs | `testbed/`, `ui/` |

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
./run_all.sh            # Windows: .\run_all.ps1  - about 7 minutes: tests, all experiments, all figures
```

Step by step:

```bash
python -m pytest -q                    # 19 tests (baseline shape + extensions)
python run_benchmarks.py --seeds 20    # Part 1: baseline benchmark
python run_sweep.py --seeds 10         # Part 1: RetryGuard parameter sweep
python make_plots.py                   # Part 1: figures
python run_extended.py --seeds 20      # Part 2: 3,690 runs, about 3 minutes
python make_plots_ext.py               # Part 2: figures fig_ext_*.png
python -m ui.server                    # web UI of the simulator -> http://localhost:8090
```

Part 3 needs Docker Desktop:

```bash
cd testbed
docker compose up -d --build           # 4 services (+ an identical copy "shop B") and the dashboard
# live dashboard: http://localhost:8080
docker compose run --rm runner python -m runner.experiment --delays 0,3000 --reps 2   # full matrix
docker compose down
```

## Files

| File | What it is |
|---|---|
| `retrysim/engine.py` | The simulator (Service A calls Service B, B has a slow autoscaler). Extended with transient errors, partial failure of B, latency percentiles, recovery time |
| `retrysim/policies.py` | Baseline: 6 policies: RetryGuard, exp. backoff, jitter, retry budget, circuit breaker, no retries |
| `retrysim/policies_ext.py` | **Extension: 6 more policies** and the delayed `OverloadSignal` |
| `retrysim/scenarios.py` | Baseline scenarios: stable, mild, heavy, burst. Extension: transient, degrade |
| `run_benchmarks.py`, `run_sweep.py`, `make_plots.py` | Baseline experiments and figures |
| `run_extended.py`, `make_plots_ext.py` | **Extension experiments** (benchmark of all 12 policies, delay study, budget sweep, signal blackout) and figures |
| `ui/` | **Web UI of the simulator** (standard library only): five one-click stories, custom runs, results gallery |
| `testbed/` | **Real system**: 4 HTTP microservices in Docker, load generator, experiment runner, live dashboard |
| `tests/test_sanity.py` | Checks that the baseline results have the shape the paper predicts |
| `tests/test_extensions.py` | Checks the extensions, and that the baseline numbers did not change by one bit |
| `docs/` | Explanation in Russian, demo script |

## Part 1 - the model (short)

* New requests arrive at A as a Poisson process. A sends each one to B. B can serve `mu` req/s
  (token bucket, starts at 100 req/s); anything above that is **rejected**.
* A rejected request may be retried up to 5 times (the policy decides if and when). After that it **fails**.
* B has an **autoscaler**: every 10 s it looks at all attempts it received in the last 30 s
  (**including retries**) and asks for `offered / 0.9` capacity. New capacity arrives after 60 s. Scale-down needs 120 s of low load.
  So a retry storm makes B ask for too much capacity (over-scaling, the "Denial-of-Wallet" in the paper).
* Cost proxies: peak capacity of B, capacity-seconds of B, and total seconds requests spent waiting in A.

Scenarios (B starts at 100 req/s): **stable** 80 req/s; **mild** 80 -> 120 req/s; **heavy** 80 -> 250 req/s;
**burst** +400 req/s for 10 s (DDoS-like).

## Part 1 - baseline results (20 seeds, mean)

Full tables with standard deviations: `results/summary.md`. Figures: `results/figures/`.

| Scenario | Policy | Retries / request | Latency during overload (s) | Peak capacity of B | Failed |
|---|---|---|---|---|---|
| stable | all | 0 | 0 | 100 | 0 |
| mild | Exp. backoff | 0.31 | 0.52 | 442 | 2.2% |
| mild | **RetryGuard (30 s)** | **0.13** | **0.22** | **386** | 2.4% |
| mild | Retry budget | 0.05 | 0.02 | 179 | 2.3% |
| heavy | Exp. backoff | 0.57 | 1.26 | 1,340 | 8.4% |
| heavy | **RetryGuard (30 s)** | **0.24** | **0.52** | **1,311** | 8.8% |
| heavy | Retry budget | 0.04 | 0.02 | 354 | 9.3% |
| heavy | No retries | 0 | 0 | 278 | 9.9% |
| burst | Exp. backoff | 0.50 | 0.94 | 1,055 | 8.3% |
| burst | **RetryGuard (30 s)** | 0.50 | 0.94 | 1,055 | 8.3% |

### What we see

1. **The paper's problem is reproduced.** With plain retries, B receives about 5x more attempts than real
   requests during heavy overload, and the autoscaler over-provisions B by about 5x (1,340 vs the 278 req/s
   really needed). In the stable scenario retries are harmless.
2. **RetryGuard works, but only after it reacts.** With the paper's 30 s interval it cuts retries by about 58 %
   in mild and heavy overload and also lowers latency. It does **nothing in the burst scenario**, because the
   burst (10 s) is shorter than the detection time (30 s).
3. **The detection interval matters much more than the threshold** (`fig_retryguard_sweep.png`).
   With a 2-5 s interval, peak capacity in the heavy scenario falls from 1,311 to about 320-420 req/s, and
   it also helps in the burst scenario. The threshold (10/20/40 %) only matters in the mild scenario; in
   heavy and burst the rejection rate is far above all three values. This agrees with the paper's claim that the transition is sharp.
4. **In our simulation, a retry budget is cheaper than RetryGuard (30 s)** (354 vs 1,311 req/s peak in heavy).
   This is different from what the paper suggests (the paper says budgets still allow useless retries). The reason in
   our model: the budget limits retries immediately, while RetryGuard needs 30 s to notice, and the autoscaler
   has already counted the retries by then. Possible causes: our autoscaler is simpler than real ones, and the budget
   settings (20 % + 10 retries/s) are Linkerd's defaults. This is worth discussing, not hiding.
5. **Failures are about the same for all retry methods** (8-9 % in heavy): the capacity limit decides this, not the
   retry method. The circuit breaker fails more requests (13.5 %), because it blocks new requests too.

## Part 1 - limits (be honest in the report)

* This is a simulation, not AWS or Istio, so absolute numbers are **not comparable** with the paper's
  (98 % fewer retries, 3x fewer replicas). Only the shapes can be compared.
* The autoscaler, the token-bucket service and all parameters are our own simplifications.
* We track counts and mean latency, not full latency distributions, so there is no p95/p99.
* RetryGuard here is the binary ON/OFF version (Algorithm 1). The paper also mentions gradual re-enabling
  and recovery probes; they are not implemented.
* The circuit breaker is a simplified extra baseline; the paper does not test one.

## Part 2 - our extension: delayed overload feedback

**Question (from our proposal).** An *adaptive* retry budget shrinks when the callee reports
"I am overloaded". In a real system that signal is never instant: monitoring pipelines scrape every
10-15 s, health checks run every few seconds. **What happens to retry control when the signal arrives
late, or stops arriving?** The baseline already hints at the answer: RetryGuard's 30 s detection
interval is exactly such a delay, and finding 3 above says the interval matters most.

### What we added to the simulator

| Addition | In one sentence |
|---|---|
| `OverloadSignal` | B's overload level (rejected / offered, sampled every second) reaches the caller `delay_s` seconds late; during a *blackout* it does not arrive at all |
| `adaptive_budget` | budget = max ratio x (1 - L)^2, where L = max(remote signal, the caller's own failure rate) |
| `signal_budget` | the same with the remote signal only - isolates the effect of the delay |
| `stale_budget_v1` | the proposal's idea: an old signal is not trusted and counts as "overloaded" |
| `stale_budget_v2` | **our fix**: (1) the age is compared with the *normal* delay of the signal, so a signal that is always 10 s late is not "stale"; (2) an untrusted signal gives half of the budget instead of none |
| `retryguard_fast` | RetryGuard whose evidence counts (rate / threshold)^2 times: far above the threshold it switches off in seconds, near it it stays as patient as the paper |
| `guard_budget` | hybrid: a retry budget (limits at once) + RetryGuard's switch (removes the rest when overload lasts) |
| scenario `transient` | no overload, 30 % of attempts fail for 60 s - **the case where a retry is useful** |
| scenario `degrade` | partial failure: half of B's replicas are down for 60 s, demand does not change |
| metrics | success rate, p50/p95/p99 latency, amplification, time until fewer than 5 % of requests fail |

The baseline code path is untouched: `tests/test_extensions.py` checks that the original results are
reproduced **bit for bit**.

### Results (all numbers: `results/ext/ext_summary.md`, figures: `results/figures/fig_ext_*.png`)

**1. A late signal costs capacity, and the cost grows with the size of the budget.**
Peak capacity B has to buy in `heavy` (it really needs 278), `signal_budget`:

| Max budget | signal on time | 3 s late | 10 s late | 30 s late |
|---|---|---|---|---|
| 20 % (Linkerd default) | 300 | 306 | 318 | 354 |
| 100 % | 342 | 406 | 469 | 662 |
| 200 % | 364 | 449 | 650 | 1,047 |

With a small budget the delay is almost harmless - the budget itself is the safety net (a 30 s late
adaptive budget simply behaves like a fixed one: 354). With a generous budget a 30 s late signal brings
back most of the over-scaling (1,047 vs 1,340 for plain backoff). *The delay matters exactly as much as
the budget trusts the signal.*

**2. A local signal makes the delay harmless.** `adaptive_budget` also looks at the caller's own
failure rate, which is never late: 300 / 298 / 299 / 300 for the four delays, at every budget size.
The price: in `transient` it mistakes random errors for overload and answers 98.3 % instead of 99.99 %.

**3. Staleness v1 is safe but throws away useful retries.** With a signal 10 s or 30 s late, v1 never
trusts it, never retries, and in `transient` falls to 96.4 % success - exactly the "no retries" level.

**4. Our fix (v2) keeps the useful retries.** Same set-up: 99.99 % at 10 s, 99.8 % at 30 s. When the
signal *disappears* during an overload (blackout), v2 lands between "trust blindly" and "stop everything":
peak capacity 316 (plain: 354, v1: 277), and in `transient` it keeps 98.3 % (v1: 96.4 %).

| Signal is ... | plain adaptive | v1 | **v2** |
|---|---|---|---|
| late by a constant 10-30 s, overload (`heavy`, peak capacity) | 318-354 | 277 | 318-348 |
| late by a constant 10-30 s, transient errors (success) | 99.99 % | **96.4 %** | 99.8-99.99 % |
| lost during overload (`heavy`, peak capacity) | **354** | 277 | 316 |
| lost during transient errors (success) | 99.99 % | **96.4 %** | 98.3 % |

**5. RetryGuard's weak spot is its detection time, and it can be fixed.** Peak capacity of B:

| Scenario | RetryGuard (30 s) | `retryguard_fast` | Retry budget | `guard_budget` | No retries |
|---|---|---|---|---|---|
| heavy | 1,311 | **323** | 354 | 354 | 278 |
| burst | 1,055 | **341** | 286 | 286 | 237 |
| degrade | 346 | **107** | 128 | 128 | 100 |

The severity-adaptive version removes about 95 % of the over-scaling that RetryGuard leaves in `heavy`,
and still does nothing in `stable`. The hybrid sends fewer than half the retries of the budget alone
(0.017 vs 0.043 per request in `heavy`) at the same capacity.

**6. Partial failure shows the waste most clearly.** In `degrade` demand never grows, so B needs no
extra capacity (peak 100 with no retries). Plain backoff still makes the autoscaler buy 369 - capacity
that arrives after the replicas are already back.

**7. Failures hardly depend on the retry method** (as in the baseline): capacity decides how many
requests fail; the retry policy decides how much it costs.

## Part 3 - check on a real system (`testbed/`)

The simulator is a model, so we repeated the key comparisons on a small real distributed system:
**four HTTP microservices in Docker** (gateway -> orders -> inventory + payment), each in its own container,
with bounded queues, timeouts, retries at two layers and an overload signal (`GET /load`) that can be
delivered late. Details: `testbed/README.md`.

Two experiment sets (every run = 30 s of real traffic, seeded Poisson arrivals, 2 repeats):
`testbed/results_baseline/` (8 policies x 3 scenarios x 3 delays = 144 runs) and `testbed/results/ext/`
(the extension policies, 84 runs). Signal 3 s late:

| Policy | burst: success | burst: attempts on the bottleneck per request | degrade: success | transient: success |
|---|---|---|---|---|
| exp. backoff | 0.342 (never recovers) | 4.20 | 0.523 | 1.000 |
| static budget | 0.859 | 1.10 | 0.967 | 0.978 |
| adaptive, remote signal only | 0.858 | 1.13 | 0.968 | 0.999 |
| staleness v1 | 0.857 | 1.00 | 0.966 | **0.946** |
| staleness v2 (our fix) | 0.857 | 1.13 | 0.968 | **0.998** |
| RetryGuard (2 s interval) | 0.849 | 1.27 | 0.943 | 1.000 |
| RetryGuard + budget | 0.857 | **1.03** | 0.968 | 0.974 |

(0.86 is the ceiling in `burst`: 150 req/s arrive for 8 s and the bottleneck serves 100.)

**The simulator and the real system agree:**

| Finding | Simulator | Real services |
|---|---|---|
| Plain retries cause a storm | B receives ~5x the real load and over-scales 4.8x | 4.2-4.5 attempts per request on the bottleneck, success 34 % |
| Any retry budget prevents it | over-scaling 1.1-1.3x | 1.03-1.13 attempts per request, success at the ceiling |
| Small budget: a late signal is almost harmless | peak capacity 300 -> 306 (3 s late) | success 0.862 -> 0.858, attempts 1.09 -> 1.13 |
| Staleness v1 throws away useful retries | 97.4 % (3 s late), 96.4 % (>= 10 s) vs 99.99 % | 94.6 % vs 99.9 % |
| Our fix v2 keeps them | 99.99 % | 99.8 % |
| RetryGuard works, a budget is at least as good | peak 1,311 vs 354 (30 s detection) | success 0.849 vs 0.859, `degrade` 0.943 vs 0.967 |
| The hybrid sends the fewest retries | 0.017 vs 0.043 retries per request | 1.03 vs 1.10 attempts per request |

**What each side adds.** The testbed has real queues and timeouts, so it shows a *metastable failure*:
after the burst is over, plain backoff keeps the bottleneck at ~4x overload and the system never recovers
within the run. The simulator has an autoscaler and a cost model, so it shows the *money* side
(over-scaling) and can afford thousands of runs. One difference to note: in `transient` the testbed's
fixed budget (10 % of calls) is too small for a 30 % error rate (97-98 % success), so there the size of
the budget, not the policy family, is the limit.

## Web UIs

* **Simulator** - `python -m ui.server`, then http://localhost:8090. Five one-click stories (the problem,
  the paper's weak spot, our question, v1 vs v2, partial failure), custom runs of any two policies side by
  side, hover on the charts for exact values, and a gallery of all result figures. No Docker needed.
* **Live testbed** - `cd testbed && docker compose up -d`, then http://localhost:8080. Two identical
  "shops" of four real services; the same customers hit both; only the retry policy differs.

## Limits of the extensions

* The delay is a constant; real monitoring delays vary. The blackout is the only non-constant case we test.
* The overload level is the rejection rate seen at B. Real systems also publish queue length or CPU.
* v2 has two parameters of its own (fresh window 2 s, fallback 50 % of the budget); we did not sweep them.
* Latency percentiles are grouped (requests with the same attempt number that finish in the same 0.1 s
  step share their mean latency), so they are approximate.
* The testbed runs on one laptop: service times are simulated with `sleep`, the network delay is emulated.
* Still open from the first list: gradual re-enabling of RetryGuard, an attacker who times bursts to the
  detection interval.