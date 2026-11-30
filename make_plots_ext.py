"""Figures for the extension experiments. Run after run_extended.py.

    python make_plots_ext.py      ->  results/figures/fig_ext_*.png

One job per figure:
  fig_ext_overview      magnitude  -> heat tables (one hue each), all policies x all scenarios
  fig_ext_guard_family  change over time -> lines, the RetryGuard family
  fig_ext_delay         effect of the signal delay -> lines, the adaptive-budget family
  fig_ext_budget_sweep  ordered parameter (budget size) -> one-hue ramp
  fig_ext_blackout      comparison -> grouped bars
Colours follow the entity: baseline policies keep the colours of make_plots.py.
"""
import csv
import os

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap

from make_plots import COLORS, GRID, INK, INK2, SURFACE, legend
from retrysim import ALL_POLICIES, ALL_SCENARIOS, make_policy
from run_extended import DELAY_POLICIES, DELAYS, RATIOS

OUT = "results/figures"
EXT = "results/ext"
os.makedirs(OUT, exist_ok=True)

# validated (dataviz skill, light surface): no adjacent pair is hard to tell apart, also with CVD.
# The two families never share a figure, so green / violet can be used in both.
EXT_COLORS = {
    "adaptive_budget": "#008300", "signal_budget": "#6250d6", "stale_budget_v1": "#e34948", "stale_budget_v2": "#2a78d6",
    "retryguard_fast": "#6250d6", "guard_budget": "#008300",
}
COL = {**COLORS, **EXT_COLORS}
MARK = {"retry_budget": "D", "adaptive_budget": "o", "signal_budget": "s", "stale_budget_v1": "v", "stale_budget_v2": "^"}
SHORT = {
    "retry_budget": "Fixed budget (no signal)", "adaptive_budget": "Adaptive (signal + local)",
    "signal_budget": "Adaptive (signal only)", "stale_budget_v1": "Staleness-aware v1", "stale_budget_v2": "Staleness-aware v2 (our fix)",
    "retryguard": "RetryGuard (30 s)", "retryguard_fast": "RetryGuard, severity-adaptive", "guard_budget": "RetryGuard + budget",
    "backoff": "Exp. backoff", "no_retry": "No retries",
}
BLUE = LinearSegmentedColormap.from_list("seq_blue", ["#eef4fd", "#cde2fb", "#86b6ef", "#3987e5", "#1c5cab", "#0d366b"])
ORANGE = LinearSegmentedColormap.from_list("seq_orange", ["#fdf1ea", "#f9cdb6", "#f2a27c", "#eb6834", "#b0481f", "#6f2c12"])
RAMP = ["#86b6ef", "#3987e5", "#1c5cab", "#0d366b"]       # ordinal: budget 20 % -> 200 %


def table(path, keys):
    d = {}
    for r in csv.DictReader(open(path)):
        d[tuple(r[k] for k in keys)] = {k: float(v) for k, v in r.items() if k not in keys}
    return d


# ---------------------------------------------------------------- 1. overview heat tables
def fig_overview():
    S = table(f"{EXT}/bench_summary.csv", ["scenario", "policy"])
    scns = [s for s in ALL_SCENARIOS if s != "stable"]
    pols = list(ALL_POLICIES)
    panels = [
        ("Over-scaling of B: peak capacity / peak with no retries", BLUE, "{:.1f}x",
         lambda s, p: S[(s, p)]["peak_capacity_mean"] / S[(s, "no_retry")]["peak_capacity_mean"]),
        ("Failed requests (%)", ORANGE, "{:.1f}", lambda s, p: 100 * S[(s, p)]["failure_rate_mean"]),
    ]
    fig, axes = plt.subplots(1, 2, figsize=(13.5, 6.2))
    for ax, (title, cmap, fmt, fn) in zip(axes, panels):
        M = np.array([[fn(s, p) for s in scns] for p in pols])
        im = ax.imshow(M, cmap=cmap, aspect="auto", vmin=M.min(), vmax=M.max())
        for i in range(len(pols)):
            for j in range(len(scns)):
                dark = (M[i, j] - M.min()) / max(1e-9, M.max() - M.min()) > 0.55
                ax.text(j, i, fmt.format(M[i, j]), ha="center", va="center", fontsize=9, color="#ffffff" if dark else INK)
        ax.set_xticks(range(len(scns)))
        ax.set_xticklabels(scns)
        ax.set_yticks(range(len(pols)))
        ax.set_yticklabels([make_policy(p).label for p in pols] if ax is axes[0] else [])
        ax.set_title(title)
        ax.grid(False)
        ax.axhline(5.5, color=SURFACE, lw=4)          # baseline (above) | our extensions (below)
        for sp in ax.spines.values():
            sp.set_visible(False)
        ax.tick_params(length=0)
    axes[0].text(-0.02, 1.06, "above the gap: baseline policies   -   below: our extensions", transform=axes[0].transAxes,
                 fontsize=9, color=INK2)
    fig.tight_layout()
    fig.savefig(f"{OUT}/fig_ext_overview.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- 2. RetryGuard family over time
def fig_guard_family():
    ts = np.load(f"{EXT}/timeseries_ext.npz")
    scns = ["heavy", "burst", "degrade"]
    pols = ["retryguard", "backoff", "retryguard_fast", "retry_budget", "guard_budget", "no_retry"]
    rows = [("retries_per_s", "Retry attempts sent to B (per second)"), ("capacity", "Capacity B pays for (req/s)")]
    fig, axes = plt.subplots(2, 3, figsize=(14.5, 6.6), sharex=True)
    X = np.arange(300)
    for c, scn in enumerate(scns):
        for r, (key, ylabel) in enumerate(rows):
            ax = axes[r, c]
            for pol in pols:
                ax.plot(X, ts[f"{scn}|{pol}|{key}"][:300], color=COL[pol], lw=2, ls="--" if pol == "no_retry" else "-",
                        label=SHORT[pol], zorder=10 if pol in ("retryguard_fast", "guard_budget") else 3)
            if r == 0:
                ax.set_title(f"{scn}: " + ALL_SCENARIOS[scn].description.split(":")[0].lower())
            if c == 0:
                ax.set_ylabel(ylabel)
            if r == 1:
                ax.set_xlabel("time (s)")
            ax.set_ylim(bottom=0)
    legend(fig, axes[0, 0].get_legend_handles_labels(), ncol=6)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    fig.savefig(f"{OUT}/fig_ext_guard_family.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- 3. delay of the overload signal
def fig_delay():
    D = table(f"{EXT}/delay_study.csv", ["scenario", "policy", "delay_s"])
    panels = [("heavy", "peak_capacity", "Peak capacity of B (req/s)"), ("burst", "peak_capacity", "Peak capacity of B (req/s)"),
              ("degrade", "peak_capacity", "Peak capacity of B (req/s)"), ("transient", "success_rate", "Success rate")]
    fig, axes = plt.subplots(1, 4, figsize=(15.5, 4.3))
    x = np.arange(len(DELAYS))
    for ax, (scn, key, ylabel) in zip(axes, panels):
        for pol in DELAY_POLICIES:
            y = [D[(scn, pol, str(d))][key + "_mean"] for d in DELAYS]
            e = [D[(scn, pol, str(d))][key + "_std"] for d in DELAYS]
            ax.errorbar(x, y, e, color=COL[pol], lw=2, marker=MARK[pol], ms=6.5, capsize=2, label=SHORT[pol],
                        ls=":" if pol == "retry_budget" else "-", zorder=10 if pol == "stale_budget_v2" else 3)
        ax.set_xticks(x)
        ax.set_xticklabels([str(d) for d in DELAYS])
        ax.set_xlabel("delay of the overload signal (s)")
        ax.set_ylabel(ylabel)
        ax.set_title(scn + ("  (retries are useful here)" if scn == "transient" else ""))
    legend(fig, axes[0].get_legend_handles_labels(), ncol=5)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(f"{OUT}/fig_ext_delay.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- 4. size of the budget x delay
def fig_budget_sweep():
    B = table(f"{EXT}/budget_sweep.csv", ["scenario", "policy", "max_ratio", "delay_s"])
    fig, axes = plt.subplots(2, 2, figsize=(11.5, 7), sharex=True, sharey="col")
    x = np.arange(len(DELAYS))
    for r, pol in enumerate(["signal_budget", "adaptive_budget"]):
        for c, scn in enumerate(["heavy", "burst"]):
            ax = axes[r, c]
            for ratio, col in zip(RATIOS, RAMP):
                y = [B[(scn, pol, str(ratio), str(d))]["peak_capacity_mean"] for d in DELAYS]
                e = [B[(scn, pol, str(ratio), str(d))]["peak_capacity_std"] for d in DELAYS]
                ax.errorbar(x, y, e, color=col, lw=2, marker="o", ms=6, capsize=2, label=f"max budget {int(ratio * 100)} %")
                ax.annotate(f"{int(ratio * 100)} %", (x[-1], y[-1]), xytext=(6, 0), textcoords="offset points", va="center",
                            fontsize=9, color=INK2)
            ax.set_title(f"{scn} - {SHORT[pol]}")
            ax.set_xticks(x)
            ax.set_xticklabels([str(d) for d in DELAYS])
            ax.set_xlim(-0.3, len(DELAYS) - 0.4)
            ax.set_ylim(bottom=0)
            if c == 0:
                ax.set_ylabel("Peak capacity of B (req/s)")
            if r == 1:
                ax.set_xlabel("delay of the overload signal (s)")
    legend(fig, axes[0, 0].get_legend_handles_labels(), ncol=4)
    fig.tight_layout(rect=(0, 0, 1, 0.94))
    fig.savefig(f"{OUT}/fig_ext_budget_sweep.png", dpi=160)
    plt.close(fig)


# ---------------------------------------------------------------- 5. signal blackout
def fig_blackout():
    K = table(f"{EXT}/blackout.csv", ["scenario", "policy"])
    fig, axes = plt.subplots(1, 2, figsize=(12.5, 4.6), gridspec_kw={"width_ratios": [3, 1.25]})
    w = 0.15
    scns = ["heavy", "burst", "degrade"]
    x = np.arange(len(scns))
    for i, pol in enumerate(DELAY_POLICIES):
        m = [K[(s, pol)]["peak_capacity_mean"] for s in scns]
        e = [K[(s, pol)]["peak_capacity_std"] for s in scns]
        axes[0].bar(x + (i - 2) * w, m, w * 0.86, yerr=e, color=COL[pol], label=SHORT[pol], error_kw=dict(ecolor=INK2, lw=0.8, capsize=2))
        f = 100 * K[("transient", pol)]["failure_rate_mean"]
        axes[1].bar(i * w, f, w * 0.86, color=COL[pol])
        axes[1].text(i * w, f + 0.08, f"{f:.1f}", ha="center", fontsize=9, color=INK)
    axes[0].set_xticks(x)
    axes[0].set_xticklabels(scns)
    axes[0].set_title("Overload while the signal is lost: peak capacity of B (req/s)")
    axes[1].set_xticks([])
    axes[1].set_title("transient: failed requests (%)")
    for ax in axes:
        ax.grid(axis="x", visible=False)
    legend(fig, axes[0].get_legend_handles_labels(), ncol=5)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(f"{OUT}/fig_ext_blackout.png", dpi=160)
    plt.close(fig)


if __name__ == "__main__":
    fig_overview()
    fig_guard_family()
    fig_delay()
    fig_budget_sweep()
    fig_blackout()
    print("extension figures saved in", OUT)
