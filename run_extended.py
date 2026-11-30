"""Extension experiments (our contribution on top of the RetryGuard baseline).

    python run_extended.py                 # everything, about 2 minutes on a laptop
    python run_extended.py --only delay    # one study: bench | delay | budget | blackout

Outputs (in results/ext/):
    bench_raw.csv / bench_summary.csv / bench_summary.md   all 12 policies x all 6 scenarios
    timeseries_ext.npz                                     per-second curves (mean over seeds)
    delay_study.csv      adaptive budgets vs the delay of the overload signal
    budget_sweep.csv     how the size of the budget changes the damage a late signal does
    blackout.csv         the overload signal stops arriving just before the trouble starts
    ext_summary.md       the tables for the report
"""
import argparse
import csv
import os
from multiprocessing import Pool

import numpy as np

from retrysim import ALL_POLICIES, ALL_SCENARIOS, SimConfig, make_policy, run

OUT = "results/ext"
KEYS = ["retries_per_request", "amplification", "success_rate", "failure_rate", "peak_capacity", "capacity_seconds",
        "avg_latency_event_s", "p99_latency_event_s", "p99_latency_s", "time_to_healthy_s"]
TS_KEYS = ["retries_per_s", "capacity", "capacity_alive", "offered_per_s", "new_per_s", "succeeded_per_s"]

DELAYS = [0, 1, 3, 10, 30]                       # seconds the overload signal is late
DELAY_POLICIES = ["retry_budget", "adaptive_budget", "signal_budget", "stale_budget_v1", "stale_budget_v2"]
DELAY_SCENARIOS = ["mild", "heavy", "burst", "degrade", "transient"]
RATIOS = [0.2, 0.5, 1.0, 2.0]                    # maximum retry budget (0.2 = Linkerd default, 2.0 = 2 retries per call)
BLACKOUT = (25.0, 150.0)                         # signal lost from 5 s before the event until its end


def scaled_budget(ratio):
    """Keep the shape of the budget, change only its size."""
    return {"max_ratio": ratio, "min_per_s": 10.0 * ratio / 0.2, "max_tokens": 300.0 * ratio / 0.2}


def one(job):
    study, scn, pol, kw, seed, want_ts = job
    m, ts = run(ALL_SCENARIOS[scn], make_policy(pol, **dict(kw)), seed, SimConfig())
    return study, scn, pol, kw, seed, {k: m[k] for k in KEYS}, ({k: ts[k] for k in TS_KEYS} if want_ts else None)


def stats(rows):
    return {k: (float(np.mean([r[k] for r in rows])), float(np.std([r[k] for r in rows]))) for k in KEYS}


def write_table(path, header, rows):
    with open(path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(header + [f"{k}_{x}" for k in KEYS for x in ("mean", "std")])
        for key, st in rows:
            w.writerow(list(key) + [v for k in KEYS for v in st[k]])


def group(res, study):
    g = {}
    for st, scn, pol, kw, _, m, _ in res:
        if st == study:
            g.setdefault((scn, pol, kw), []).append(m)
    return g


def fmt(v):
    return f"{v:,.0f}" if abs(v) >= 100 else f"{v:.3g}"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=20, help="seeds for the benchmark (the other studies use half)")
    ap.add_argument("--only", default="bench,delay,budget,blackout")
    a = ap.parse_args()
    only = set(a.only.split(","))
    os.makedirs(OUT, exist_ok=True)
    half = max(2, a.seeds // 2)

    jobs = []
    if "bench" in only:
        jobs += [("bench", s, p, (), seed, True) for s in ALL_SCENARIOS for p in ALL_POLICIES for seed in range(a.seeds)]
    if "delay" in only:
        for s in DELAY_SCENARIOS:
            for p in DELAY_POLICIES:
                for d in DELAYS:
                    kw = () if p == "retry_budget" else (("feedback_delay_s", float(d)),)
                    jobs += [("delay", s, p, kw + (("_delay", d),), seed, False) for seed in range(half)]
    if "budget" in only:
        for s in ["heavy", "burst"]:
            for p in ["signal_budget", "adaptive_budget"]:
                for r in RATIOS:
                    for d in DELAYS:
                        kw = tuple(scaled_budget(r).items()) + (("feedback_delay_s", float(d)),)
                        jobs += [("budget", s, p, kw + (("_ratio", r), ("_delay", d)), seed, False) for seed in range(half)]
    if "blackout" in only:
        for s in ["heavy", "burst", "degrade", "transient"]:
            for p in DELAY_POLICIES:
                kw = () if p == "retry_budget" else (("blackout", BLACKOUT),)
                jobs += [("blackout", s, p, kw, seed, False) for seed in range(half)]

    # keys that start with "_" only label a job, they are not policy arguments
    clean = [(st, s, p, tuple((k, v) for k, v in kw if not k.startswith("_")), seed, ts) for st, s, p, kw, seed, ts in jobs]
    with Pool() as pool:
        out = pool.map(one, clean, chunksize=8)
    res = [(st, s, p, kw, seed, m, ts) for (st, s, p, kw, seed, _), (_, _, _, _, _, m, ts) in zip(jobs, out)]

    md = ["# Extension experiments - summary tables", "",
          "Mean over seeds. Baseline set-up of the simulator (B starts at 100 req/s, slow autoscaler).", ""]

    if "bench" in only:
        with open(f"{OUT}/bench_raw.csv", "w", newline="") as f:
            w = csv.writer(f)
            w.writerow(["scenario", "policy", "seed"] + KEYS)
            for st, scn, pol, _, seed, m, _ in res:
                if st == "bench":
                    w.writerow([scn, pol, seed] + [m[k] for k in KEYS])
        g = group(res, "bench")
        write_table(f"{OUT}/bench_summary.csv", ["scenario", "policy"],
                    [((scn, pol), stats(g[(scn, pol, ())])) for scn in ALL_SCENARIOS for pol in ALL_POLICIES])
        ts_out = {}
        for scn in ALL_SCENARIOS:
            for pol in ALL_POLICIES:
                sers = [ts for st, s, p, _, _, _, ts in res if st == "bench" and s == scn and p == pol]
                for k in TS_KEYS:
                    ts_out[f"{scn}|{pol}|{k}"] = np.mean([x[k] for x in sers], axis=0)
        np.savez_compressed(f"{OUT}/timeseries_ext.npz", **ts_out)
        cols = [("retries_per_request", "Retries / request"), ("success_rate", "Success rate"),
                ("peak_capacity", "Peak capacity of B"), ("p99_latency_event_s", "p99 latency in the event (s)"),
                ("time_to_healthy_s", "Time to healthy (s)")]
        md += [f"## 1. All policies x all scenarios ({a.seeds} seeds)", ""]
        for scn, S in ALL_SCENARIOS.items():
            md += [f"### {scn}", S.description, "", "| Policy | " + " | ".join(c for _, c in cols) + " |", "|---|" + "---|" * len(cols)]
            for pol in ALL_POLICIES:
                st = stats(g[(scn, pol, ())])
                md.append(f"| {make_policy(pol).label} | " + " | ".join(fmt(st[k][0]) for k, _ in cols) + " |")
            md.append("")

    if "delay" in only:
        g = group(res, "delay")
        rows = []
        for (scn, pol, kw), ms in g.items():
            rows.append(((scn, pol, dict(kw)["_delay"]), stats(ms)))
        rows.sort(key=lambda r: (DELAY_SCENARIOS.index(r[0][0]), DELAY_POLICIES.index(r[0][1]), r[0][2]))
        write_table(f"{OUT}/delay_study.csv", ["scenario", "policy", "delay_s"], rows)
        look = {k: st for k, st in rows}
        md += [f"## 2. Delay of the overload signal ({half} seeds)", "",
               "Peak capacity of B (req/s; lower = less over-scaling) and, for `transient`, the success rate.", ""]
        for scn in DELAY_SCENARIOS:
            key = "success_rate" if scn == "transient" else "peak_capacity"
            md += [f"### {scn} - {'success rate' if scn == 'transient' else 'peak capacity of B'}", "",
                   "| Policy | " + " | ".join(f"delay {d} s" for d in DELAYS) + " |", "|---|" + "---|" * len(DELAYS)]
            for pol in DELAY_POLICIES:
                md.append(f"| {make_policy(pol).label} | " + " | ".join(
                    (f"{look[(scn, pol, d)][key][0]:.4f}" if scn == "transient" else fmt(look[(scn, pol, d)][key][0])) for d in DELAYS) + " |")
            md.append("")

    if "budget" in only:
        g = group(res, "budget")
        rows = []
        for (scn, pol, kw), ms in g.items():
            d = dict(kw)
            rows.append(((scn, pol, d["_ratio"], d["_delay"]), stats(ms)))
        rows.sort(key=lambda r: r[0])
        write_table(f"{OUT}/budget_sweep.csv", ["scenario", "policy", "max_ratio", "delay_s"], rows)
        look = {k: st for k, st in rows}
        md += [f"## 3. Size of the budget x delay of the signal ({half} seeds)", "",
               "Peak capacity of B in the `heavy` scenario. A late signal costs more when the budget is larger.", ""]
        for pol in ["signal_budget", "adaptive_budget"]:
            md += [f"### {make_policy(pol).label}", "", "| Max budget | " + " | ".join(f"delay {d} s" for d in DELAYS) + " |",
                   "|---|" + "---|" * len(DELAYS)]
            for r in RATIOS:
                md.append(f"| {int(r * 100)} % | " + " | ".join(fmt(look[("heavy", pol, r, d)]["peak_capacity"][0]) for d in DELAYS) + " |")
            md.append("")

    if "blackout" in only:
        g = group(res, "blackout")
        rows = [((scn, pol), stats(ms)) for (scn, pol, _), ms in g.items()]
        write_table(f"{OUT}/blackout.csv", ["scenario", "policy"], rows)
        look = {k: st for k, st in rows}
        scns = ["heavy", "burst", "degrade", "transient"]
        md += [f"## 4. Signal blackout: no overload signal from t = {BLACKOUT[0]:.0f} s to {BLACKOUT[1]:.0f} s ({half} seeds)", "",
               "| Policy | " + " | ".join(f"{s}: peak capacity" for s in scns[:3]) + " | transient: success rate |", "|---|---|---|---|---|"]
        for pol in DELAY_POLICIES:
            md.append(f"| {make_policy(pol).label} | " + " | ".join(fmt(look[(s, pol)]["peak_capacity"][0]) for s in scns[:3])
                      + f" | {look[('transient', pol)]['success_rate'][0]:.4f} |")
        md.append("")

    name = "ext_summary.md" if only >= {"bench", "delay", "budget", "blackout"} else "ext_summary_partial.md"
    with open(f"{OUT}/{name}", "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    print(f"done: {len(res)} runs -> {OUT}/")


if __name__ == "__main__":
    main()
