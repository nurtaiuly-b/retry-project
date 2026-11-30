"""Turns results/runs.csv into charts and a summary table.

  python -m runner.analyze

Writes to results/:
  fig_<scenario>.png        4 metrics vs feedback delay, one line per policy
  fig_timeline_<sc>.png     per-second success rate and bottleneck load (one run each)
  fig_ablation.png          adaptive vs adaptive_stale (the modification on / off)
  summary.md                mean of every metric for every configuration
"""
import csv
import os
from collections import defaultdict
from statistics import mean

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from runner.scenarios import POLICIES, SCENARIOS  # noqa: E402

RESULTS = "results"
METRICS = [("success_rate", "Success rate (user requests)"),
           ("p99_ms", "p99 latency of successful requests, ms"),
           ("amplification", "Retry amplification (requests hitting inventory per user request)"),
           ("recovery_s", "Recovery time after the bad period, s")]
COLORS = {"none": "#7f7f7f", "backoff": "#d62728", "static": "#ff7f0e",
          "adaptive": "#1f77b4", "adaptive_stale": "#2ca02c",
          "signal": "#17becf", "signal_stale": "#8c564b", "cb": "#9467bd",
          "signal_stale_v2": "#e377c2", "retryguard": "#bcbd22", "guard_budget": "#111111"}
LABELS = {"none": "no retries", "backoff": "exp. backoff + jitter", "static": "static budget",
          "adaptive": "adaptive budget [2]", "adaptive_stale": "adaptive + staleness (ours)",
          "signal": "adaptive, signal only", "signal_stale": "signal only + staleness (ours)",
          "cb": "circuit breaker", "signal_stale_v2": "signal only + staleness v2 (our fix)",
          "retryguard": "RetryGuard", "guard_budget": "RetryGuard + budget"}
PAIRS = [("adaptive", "adaptive_stale"), ("signal", "signal_stale"), ("signal_stale", "signal_stale_v2")]


def load_runs():
    with open(os.path.join(RESULTS, "runs.csv"), newline="") as f:
        return list(csv.DictReader(f))


def aggregate(runs):
    groups = defaultdict(list)
    for r in runs:
        groups[(r["scenario"], r["policy"], int(r["feedback_delay_ms"]))].append(r)
    agg = {}
    for key, rows in groups.items():
        agg[key] = {m: mean(float(r[m]) for r in rows) for m, _ in METRICS}
        agg[key]["overload_success_rate"] = mean(float(r["overload_success_rate"]) for r in rows)
        agg[key]["goodput_rps"] = mean(float(r["goodput_rps"]) for r in rows)
        agg[key]["p95_ms"] = mean(float(r["p95_ms"]) for r in rows)
        agg[key]["timeout"] = mean(float(r["timeout"]) for r in rows)
        agg[key]["fail"] = mean(float(r["fail"]) for r in rows)
        agg[key]["n"] = len(rows)
    return agg


def plot_vs_delay(agg, scenario):
    delays = sorted({k[2] for k in agg if k[0] == scenario})
    if not delays:
        return
    fig, axes = plt.subplots(2, 2, figsize=(13, 9))
    for ax, (metric, title) in zip(axes.flat, METRICS):
        for pol in POLICIES:
            pts = [(d, agg[(scenario, pol, d)][metric]) for d in delays if (scenario, pol, d) in agg]
            if pts:
                ax.plot([p[0] for p in pts], [p[1] for p in pts], marker="o",
                        color=COLORS[pol], label=LABELS[pol],
                        linewidth=2.5 if pol.startswith("adaptive") else 1.5)
        ax.set_title(title, fontsize=10)
        ax.set_xlabel("overload feedback delay, ms")
        ax.set_xticks(delays)
        ax.grid(alpha=0.3)
    axes[0][0].legend(fontsize=8)
    fig.suptitle(f"Scenario: {scenario}", fontsize=14)
    fig.tight_layout()
    fig.savefig(os.path.join(RESULTS, f"fig_{scenario}.png"), dpi=110)
    plt.close(fig)


def plot_timeline(scenario, delay):
    sc = SCENARIOS[scenario]
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(12, 8), sharex=True)
    found = False
    for pol in POLICIES:
        path = os.path.join(RESULTS, "timelines", f"{scenario}_{pol}_{delay}_0.csv")
        if not os.path.exists(path):
            continue
        found = True
        with open(path, newline="") as f:
            rows = list(csv.DictReader(f))
        sec = [int(r["second"]) for r in rows]
        rate = [int(r["ok"]) / int(r["sent"]) if int(r["sent"]) else None for r in rows]
        inv = [int(r["inventory_received"]) for r in rows]
        ax1.plot(sec, rate, color=COLORS[pol], label=LABELS[pol], marker=".")
        ax2.plot(sec, inv, color=COLORS[pol], label=LABELS[pol], marker=".")
    if not found:
        plt.close(fig)
        return
    for ax in (ax1, ax2):
        ax.axvspan(*sc["overload"], color="red", alpha=0.08)
        ax.grid(alpha=0.3)
    ax1.set_ylabel("success rate per second")
    ax2.set_ylabel("requests reaching inventory per second\n(capacity ~100/s)")
    ax2.axhline(100, color="black", linestyle="--", linewidth=1)
    ax2.set_xlabel("time, s (red area = bad period)")
    ax1.legend(fontsize=8)
    fig.suptitle(f"Timeline: scenario '{scenario}', feedback delay {delay} ms", fontsize=13)
    fig.tight_layout()
    fig.savefig(os.path.join(RESULTS, f"fig_timeline_{scenario}_{delay}.png"), dpi=110)
    plt.close(fig)


def plot_ablation(agg):
    """One row per (base policy, + staleness) pair: modification switched off vs on."""
    fig, axes = plt.subplots(len(PAIRS), 3, figsize=(17, 5 * len(PAIRS)), squeeze=False)
    drawn = False
    for row, (off, on) in enumerate(PAIRS):
        keys = sorted({(k[0], k[2]) for k in agg if k[1] == off and (k[0], on, k[2]) in agg})
        if not keys:
            continue
        drawn = True
        labels = [f"{s}\n{d} ms" for s, d in keys]
        x = range(len(keys))
        for ax, metric, title in zip(axes[row], ["success_rate", "amplification", "p99_ms"],
                                     ["Success rate", "Retry amplification", "p99 latency, ms"]):
            a = [agg[(s, off, d)][metric] for s, d in keys]
            b = [agg[(s, on, d)][metric] for s, d in keys]
            ax.bar([i - 0.2 for i in x], a, width=0.4, color=COLORS[off], label=f"{LABELS[off]} (off)")
            ax.bar([i + 0.2 for i in x], b, width=0.4, color=COLORS[on], label=f"{LABELS[on]} (on)")
            ax.set_xticks(list(x))
            ax.set_xticklabels(labels, fontsize=8)
            ax.set_title(title)
            ax.grid(alpha=0.3, axis="y")
        axes[row][0].legend(fontsize=8)
    if not drawn:
        plt.close(fig)
        return
    fig.suptitle("Ablation: the staleness modification switched off vs on", fontsize=13)
    fig.tight_layout()
    fig.savefig(os.path.join(RESULTS, "fig_ablation.png"), dpi=110)
    plt.close(fig)


def write_summary(agg):
    lines = ["# Results summary (mean over repeats)", ""]
    for scenario in SCENARIOS:
        delays = sorted({k[2] for k in agg if k[0] == scenario})
        if not delays:
            continue
        lines += [f"## Scenario `{scenario}`", "",
                  "| delay ms | policy | success | success in bad period | goodput req/s | p95/p99 ms "
                  "| amplification | recovery s | failed | timed out | runs |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
        for d in delays:
            for pol in POLICIES:
                a = agg.get((scenario, pol, d))
                if not a:
                    continue
                lines.append(f"| {d} | {LABELS[pol]} | {a['success_rate']:.3f} | "
                             f"{a['overload_success_rate']:.3f} | {a['goodput_rps']:.1f} | "
                             f"{a['p95_ms']:.0f} / {a['p99_ms']:.0f} | "
                             f"{a['amplification']:.2f} | {a['recovery_s']:.1f} | {a['fail']:.0f} | "
                             f"{a['timeout']:.0f} | {a['n']} |")
        lines.append("")
    with open(os.path.join(RESULTS, "summary.md"), "w") as f:
        f.write("\n".join(lines))


def main():
    runs = load_runs()
    agg = aggregate(runs)
    for scenario in SCENARIOS:
        plot_vs_delay(agg, scenario)
        for d in sorted({k[2] for k in agg if k[0] == scenario}):
            plot_timeline(scenario, d)
    plot_ablation(agg)
    write_summary(agg)
    print(f"{len(runs)} runs analysed; charts and summary.md written to {RESULTS}/")


if __name__ == "__main__":
    main()
