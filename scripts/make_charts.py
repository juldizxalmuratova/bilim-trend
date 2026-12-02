"""Static charts for the report from data/raw (and reports/results after bilimtrend.stats has run).

    python scripts/make_charts.py --raw data/raw --results reports/results --out reports/figures

Six charts (PNG). Subject colours are fixed categorical slots 1-4 of the validated palette; every chart also
names the subject on an axis or label, so colour is never the only cue.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from bilimtrend.panel import SUBJECTS, load_panel
from bilimtrend import stats as S

COLORS = {"science": "#257de0", "technology": "#f47230", "history": "#00b894", "literature": "#f2a600"}
INK, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def style(ax, title, xlabel="", ylabel=""):
    ax.set_title(title, loc="left", fontsize=12, color=INK, fontweight="bold")
    ax.set_xlabel(xlabel, color=MUTED)
    ax.set_ylabel(ylabel, color=MUTED)
    ax.tick_params(colors=MUTED)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, out, name):
    fig.tight_layout()
    fig.savefig(Path(out) / name, dpi=160, facecolor="white")
    plt.close(fig)
    print("wrote", Path(out) / name)


def chart_coverage(panel, out):
    n_works = panel["work_key"].nunique()
    per_day = panel.groupby("day")["work_key"].nunique()
    fig, ax = plt.subplots(figsize=(8, 3.8))
    ax.bar([d.strftime("%d %b") for d in per_day.index], per_day.values, color=COLORS["science"], width=0.7)
    ax.axhline(n_works, color=MUTED, linewidth=1, linestyle="--")
    ax.text(0, n_works, f" cohort = {n_works} works", va="bottom", color=MUTED, fontsize=9)
    ax.set_ylim(0, n_works * 1.12)
    plt.setp(ax.get_xticklabels(), rotation=60, ha="right")
    style(ax, "Valid snapshots per collection day", "UTC day", "works with a valid snapshot")
    save(fig, out, "fig1_coverage_per_day.png")


def chart_zero_share(pairs, panel, out):
    meta = panel.groupby("work_key")["subject"].last()
    p = pairs.assign(subject=pairs["work_key"].map(meta))
    share = p.groupby("subject")["g"].apply(lambda x: (x == 0).mean()).reindex(SUBJECTS)
    n = p.groupby("subject").size().reindex(SUBJECTS)
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    bars = ax.bar(SUBJECTS, share.values * 100, color=[COLORS[s] for s in SUBJECTS], width=0.6)
    for b, v, k in zip(bars, share.values, n.values):
        ax.text(b.get_x() + b.get_width() / 2, v * 100 + 1, f"{v * 100:.0f}%\n(n={int(k)})", ha="center",
                color=INK, fontsize=9)
    ax.set_ylim(0, 112)
    style(ax, "Day-pairs with no change in want-to-read count", "", "% of valid day-pairs")
    save(fig, out, "fig2_zero_change_share.png")


def chart_rbar(wt, out):
    e = wt[wt["eligible"]]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    rng = np.random.default_rng(1)
    for i, s in enumerate(SUBJECTS):
        v = e.loc[e["subject"] == s, "r_bar"].dropna().to_numpy()
        if len(v) == 0:
            continue
        ax.boxplot(v, positions=[i], widths=0.45, showfliers=False, medianprops={"color": INK, "linewidth": 2},
                   boxprops={"color": MUTED}, whiskerprops={"color": MUTED}, capprops={"color": MUTED})
        ax.scatter(i + rng.uniform(-0.18, 0.18, len(v)), v, s=9, color=COLORS[s], alpha=0.55, linewidths=0)
        ax.text(i, ax.get_ylim()[1], "", ha="center")
    ax.set_xticks(range(len(SUBJECTS)))
    ax.set_xticklabels([f"{s}\n(n={int((e['subject'] == s).sum())})" for s in SUBJECTS])
    style(ax, "H1: mean relative daily growth per work (rbar)", "", "mean of log1p(c_t) - log1p(c_t-1)")
    save(fig, out, "fig3_relative_growth_by_subject.png")


def chart_trajectories(panel, out):
    first_day = panel["day"].min()
    base = panel[panel["day"] == first_day].set_index("work_key")["count"]
    p = panel[panel["work_key"].isin(base[base > 0].index)].copy()
    p["idx"] = p["count"] / p["work_key"].map(base) - 1
    fig, ax = plt.subplots(figsize=(8, 4.2))
    for s in SUBJECTS:
        g = p[p["subject"] == s].groupby("day")["idx"].median() * 100
        if g.empty:
            continue
        x = [(d - first_day).days for d in g.index]
        ax.plot(x, g.values, color=COLORS[s], linewidth=2)
        ax.text(x[-1] + 0.15, g.values[-1], s, color=INK, va="center", fontsize=9)
    ax.set_xlim(0, (panel["day"].max() - first_day).days + 3)
    style(ax, "Median cumulative change in want-to-read count", f"days since {first_day:%d %b}",
          "% change vs first snapshot")
    save(fig, out, "fig4_median_change_over_time.png")


def chart_persistent(wt, out):
    e = wt[wt["eligible"]]
    sh = e.groupby("subject")["persistent"].mean().reindex(SUBJECTS)
    n = e.groupby("subject").size().reindex(SUBJECTS)
    fig, ax = plt.subplots(figsize=(6.5, 3.8))
    bars = ax.bar(SUBJECTS, sh.values * 100, color=[COLORS[s] for s in SUBJECTS], width=0.6)
    for b, v, k in zip(bars, sh.values, n.values):
        ax.text(b.get_x() + b.get_width() / 2, v * 100 + 1, f"{v * 100:.0f}%\n(n={int(k)})", ha="center",
                color=INK, fontsize=9)
    ax.set_ylim(0, max(10, np.nanmax(sh.values) * 100 * 1.3))
    style(ax, "Persistent growers (g>0 on 60% of pairs, net change >= 2%)", "", "% of eligible works")
    save(fig, out, "fig5_persistent_growers.png")


def chart_robustness(results, out):
    path = Path(results) / "robustness_h1.csv"
    if not path.exists():
        print("skip fig6: run `python -m bilimtrend.stats` first")
        return
    r = pd.read_csv(path)
    fig, ax = plt.subplots(figsize=(8.5, 4))
    y = np.arange(len(r))[::-1]
    ax.scatter(r["omega2"], y, s=60, color=[COLORS["science"] if ok else COLORS["technology"]
                                            for ok in r["stable_vs_primary"]], zorder=3)
    for yi, o, ok in zip(y, r["omega2"], r["stable_vs_primary"]):
        ax.text(o, yi + 0.28, f"{o:.2f}" + ("" if ok else "  (differs from primary)"), fontsize=8, color=INK)
    ax.set_yticks(y)
    ax.set_yticklabels(r["scenario"].str.replace("primary: ", "", regex=False), fontsize=8)
    ax.set_xlim(left=min(0, r["omega2"].min() - 0.02))
    style(ax, "Robustness of H1: effect size (omega-squared) by scenario", "omega-squared", "")
    ax.grid(axis="x", color=GRID)
    ax.grid(axis="y", visible=False)
    save(fig, out, "fig6_h1_robustness.png")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--results", default="reports/results")
    ap.add_argument("--out", default="reports/figures")
    a = ap.parse_args()
    Path(a.out).mkdir(parents=True, exist_ok=True)
    panel = load_panel(a.raw)
    panel = panel[(panel["day"] >= S.WINDOW_FIRST) & (panel["day"] <= S.WINDOW_LAST)]
    pairs = S.daily_pairs(panel)
    full = panel["day"].max() == S.WINDOW_LAST
    # complete window: the pre-registered 17 pairs; partial window: 80% of the pairs available so far (exploratory)
    min_pairs = S.MIN_PAIRS if full else max(1, int(0.8 * (panel["day"].nunique() - 1)))
    wt = S.work_table(panel, pairs, min_pairs=min_pairs)
    chart_coverage(panel, a.out)
    chart_zero_share(pairs, panel, a.out)
    chart_rbar(wt, a.out)
    chart_trajectories(panel, a.out)
    chart_persistent(wt, a.out)
    chart_robustness(a.results, a.out)


if __name__ == "__main__":
    main()
