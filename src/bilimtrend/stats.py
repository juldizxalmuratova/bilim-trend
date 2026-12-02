"""Pre-registered statistics (docs/analysis_plan.md sections 4, 6, 7; Amendments 1 and 4).

Built on bilimtrend.panel.load_panel (one valid snapshot per work per UTC day, from data/raw).

Definitions (section 4)
    g(w,t) = c(w,t) - c(w,t-1)                          absolute daily growth, consecutive UTC days only
    r(w,t) = log1p(c(w,t)) - log1p(c(w,t-1))            relative daily growth
    gbar(w), rbar(w)                                    work-level means over valid day-pairs
    eligible work                                       at least MIN_PAIRS (17) valid day-pairs of 21
    persistent grower (Amendment 1)                     g > 0 on >= 60% of valid pairs AND
                                                        (c_last - c_first) / c_first >= 2%

Missing is never zero: a pair exists only if BOTH days have a valid snapshot.

Tests (section 6, alpha = 0.05, two-sided)
    H1   Welch ANOVA on rbar by subject; omega-squared with a stratified bootstrap CI;
         Games-Howell post-hoc (Amendment 1: used as they are, NO extra Holm step);
         sensitivity: Kruskal-Wallis + Dunn (Holm-adjusted: an implementation choice,
         the plan names no adjustment for Dunn) and the same tests on gbar.
    RQ1  recent (first publication 2020+) vs older: Welch t, Hedges g with CI, Mann-Whitney.
    RQ3  edition count vs rbar: Spearman (primary), Pearson on log1p(edition count).
    RQ4  subject vs persistent-grower status: chi-square, permutation (Monte Carlo) p-value
         when any expected cell count is below 5; Cramer's V.
    Holm correction across RQ1, RQ3, RQ4.

Robustness (section 7 + Amendment 4): growth definition, coverage rule (17 / 12 / >=1 pairs),
top 1% by starting count removed, persistence threshold 50/60/70%, and pairs 20-28 h apart.

Run:  python -m bilimtrend.stats --raw data/raw --out reports/results
The output says FINAL only for the complete window with the pre-registered coverage rule;
anything else is labelled EXPLORATORY and must not be reported as the pre-registered result.
"""
from __future__ import annotations

import argparse
import itertools
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from .panel import SUBJECTS, load_panel

WINDOW_FIRST, WINDOW_LAST = date(2026, 11, 16), date(2026, 12, 7)
MIN_PAIRS = 17                    # section 4: 17 of 21 day-pairs
ALPHA = 0.05
SEED = 50000363
ELAPSED_HOURS = (20.0, 28.0)      # Amendment 4


# ----------------------------------------------------------------------------- pairs and work table
def daily_pairs(panel, first=WINDOW_FIRST, last=WINDOW_LAST):
    """One row per (work, day) whose previous calendar day is ALSO valid for that work."""
    cols = ["work_key", "day", "c_prev", "c", "g", "r"]
    p = panel[(panel["day"] >= first) & (panel["day"] <= last)]
    if p.empty:
        return pd.DataFrame(columns=cols)
    counts = p.pivot(index="work_key", columns="day", values="count")
    have = set(counts.columns)
    rows = []
    for d in sorted(have):
        q = d - timedelta(1)
        if q not in have:
            continue
        a, b = counts[q], counts[d]
        ok = a.notna() & b.notna()
        if not ok.any():
            continue
        a, b = a[ok].astype(float), b[ok].astype(float)
        rows.append(pd.DataFrame({"work_key": a.index, "day": d, "c_prev": a.to_numpy(),
                                  "c": b.to_numpy(), "g": (b - a).to_numpy(),
                                  "r": (np.log1p(b) - np.log1p(a)).to_numpy()}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=cols)


def snapshot_times(raw_dir):
    """{UTC day: started_utc Timestamp} of the run that supplies each day's snapshot
    (scheduled run first, then earliest; same rule as the panel)."""
    best = {}
    for sp in sorted(Path(raw_dir).glob("*/*/run_summary.json")):
        s = json.loads(sp.read_text(encoding="utf-8"))
        started = s.get("started_utc")
        obs_path = sp.parent / "observations.csv"
        if not started or not obs_path.exists():
            continue
        t = pd.Timestamp(started)
        t = t.tz_localize("UTC") if t.tzinfo is None else t.tz_convert("UTC")
        obs = pd.read_csv(obs_path, usecols=["obs_date"], nrows=1, dtype=str)
        if obs.empty:
            continue
        day = pd.to_datetime(obs["obs_date"].iloc[0]).date()
        key = (0 if s.get("trigger") == "scheduled" else 1, t)
        if day not in best or key < best[day][0]:
            best[day] = (key, t)
    return {d: v[1] for d, v in best.items()}


def filter_pairs_by_elapsed(pairs, times, lo=ELAPSED_HOURS[0], hi=ELAPSED_HOURS[1]):
    """Keep pairs whose two snapshots were started lo..hi hours apart (Amendment 4)."""
    if pairs.empty:
        return pairs
    def ok(d):
        a, b = times.get(d - timedelta(1)), times.get(d)
        return a is not None and b is not None and lo <= (b - a).total_seconds() / 3600.0 <= hi
    keep = {d: ok(d) for d in pairs["day"].unique()}
    return pairs[pairs["day"].map(keep).astype(bool)].reset_index(drop=True)


def work_table(panel, pairs=None, min_pairs=MIN_PAIRS, persistence=0.6, rel_change=0.02,
               first=WINDOW_FIRST, last=WINDOW_LAST):
    """One row per work: rbar, gbar, n_pairs, eligibility, persistence flag, descriptors."""
    p = panel[(panel["day"] >= first) & (panel["day"] <= last)].sort_values("day")
    if pairs is None:
        pairs = daily_pairs(panel, first, last)
    meta = p.groupby("work_key").agg(
        subject=("subject", "last"), list_name=("list_name", "last"),
        first_publish_year=("first_publish_year", "last"),
        edition_count=("edition_count", "median"),
        c_first=("count", "first"), c_last=("count", "last"), n_snapshots=("count", "size"))
    meta["net_change"] = meta["c_last"] - meta["c_first"]
    meta["net_rel_change"] = np.where(meta["c_first"] > 0, meta["net_change"] / meta["c_first"].where(meta["c_first"] > 0), np.nan)
    if pairs.empty:
        agg = pd.DataFrame(columns=["n_pairs", "g_bar", "r_bar", "share_pos", "share_zero"])
    else:
        q = pairs.assign(pos=(pairs["g"] > 0).astype(float), zero=(pairs["g"] == 0).astype(float))
        agg = q.groupby("work_key").agg(n_pairs=("g", "size"), g_bar=("g", "mean"), r_bar=("r", "mean"),
                                        share_pos=("pos", "mean"), share_zero=("zero", "mean"))
    wt = meta.join(agg, how="left")
    wt["n_pairs"] = wt["n_pairs"].fillna(0).astype(int)
    wt["eligible"] = wt["n_pairs"] >= min_pairs
    wt["persistent"] = (wt["share_pos"] >= persistence) & (wt["net_rel_change"] >= rel_change)
    wt.loc[wt["n_pairs"] == 0, "persistent"] = False
    wt["persistent"] = wt["persistent"].fillna(False).astype(bool)
    wt["recent"] = np.where(wt["first_publish_year"].isna(), np.nan, (wt["first_publish_year"] >= 2020).astype(float))
    return wt.reset_index()


# ----------------------------------------------------------------------------- test building blocks
def holm(p):
    """Holm step-down adjusted p-values (same order as input)."""
    p = np.asarray(p, dtype=float)
    m = len(p)
    order = np.argsort(p)
    adj = np.empty(m)
    run = 0.0
    for rank, i in enumerate(order):
        run = max(run, min(1.0, (m - rank) * p[i]))
        adj[i] = run
    return adj


def welch_anova(groups):
    """Welch's heteroscedastic one-way ANOVA. Returns dict F, df1, df2, p (NaN if undefined)."""
    g = [np.asarray(x, dtype=float) for x in groups]
    k = len(g)
    nan = {"F": np.nan, "df1": k - 1, "df2": np.nan, "p": np.nan}
    if k < 2 or any(len(x) < 2 for x in g):
        return nan
    n = np.array([len(x) for x in g], dtype=float)
    m = np.array([x.mean() for x in g])
    v = np.array([x.var(ddof=1) for x in g])
    if np.any(v <= 0):
        return nan
    w = n / v
    W = w.sum()
    mw = (w * m).sum() / W
    lam = (((1 - w / W) ** 2) / (n - 1)).sum()
    F = ((w * (m - mw) ** 2).sum() / (k - 1)) / (1 + 2 * (k - 2) / (k ** 2 - 1) * lam)
    df2 = (k ** 2 - 1) / (3 * lam)
    return {"F": float(F), "df1": k - 1, "df2": float(df2), "p": float(stats.f.sf(F, k - 1, df2))}


def omega_squared(groups):
    """Omega-squared of the one-way layout: (SSb - (k-1) MSw) / (SSt + MSw). May be slightly negative."""
    g = [np.asarray(x, dtype=float) for x in groups]
    k, N = len(g), sum(len(x) for x in g)
    if k < 2 or N <= k:
        return np.nan
    grand = np.concatenate(g).mean()
    ssb = sum(len(x) * (x.mean() - grand) ** 2 for x in g)
    ssw = sum(((x - x.mean()) ** 2).sum() for x in g)
    msw = ssw / (N - k)
    return float((ssb - (k - 1) * msw) / (ssb + ssw + msw))


def omega_squared_ci(groups, n_boot=2000, seed=SEED):
    """Percentile 95% CI: works resampled WITHIN each subject (stratified bootstrap)."""
    rng = np.random.default_rng(seed)
    g = [np.asarray(x, dtype=float) for x in groups]
    vals = np.array([omega_squared([rng.choice(x, size=len(x), replace=True) for x in g])
                     for _ in range(n_boot)])
    vals = vals[~np.isnan(vals)]
    if len(vals) == 0:
        return (np.nan, np.nan)
    return (float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5)))


def games_howell(groups):
    """Pairwise Games-Howell. groups: dict name -> array. Returns DataFrame (no extra Holm step)."""
    names = list(groups)
    k = len(names)
    rows = []
    for a, b in itertools.combinations(names, 2):
        x, y = np.asarray(groups[a], float), np.asarray(groups[b], float)
        n1, n2, v1, v2 = len(x), len(y), x.var(ddof=1), y.var(ddof=1)
        diff = x.mean() - y.mean()
        se2 = v1 / n1 + v2 / n2
        if se2 <= 0:
            rows.append((a, b, diff, np.nan, np.nan, np.nan, np.nan, np.nan, np.nan))
            continue
        se = np.sqrt(se2)
        t = diff / se
        df = se2 ** 2 / ((v1 / n1) ** 2 / (n1 - 1) + (v2 / n2) ** 2 / (n2 - 1))
        p = float(stats.studentized_range.sf(abs(t) * np.sqrt(2), k, df))
        half = float(stats.studentized_range.ppf(0.95, k, df) / np.sqrt(2) * se)
        rows.append((a, b, diff, se, t, df, p, diff - half, diff + half))
    return pd.DataFrame(rows, columns=["group_a", "group_b", "mean_diff", "se", "t", "df", "p",
                                       "ci_low", "ci_high"])


def dunn(groups):
    """Dunn's test after Kruskal-Wallis with the tie correction; Holm-adjusted p-values."""
    names = list(groups)
    arrs = [np.asarray(groups[s], float) for s in names]
    allv = np.concatenate(arrs)
    N = len(allv)
    ranks = stats.rankdata(allv)
    _, tc = np.unique(allv, return_counts=True)
    var0 = N * (N + 1) / 12.0 - (tc ** 3 - tc).sum() / (12.0 * (N - 1))
    mean_rank, start = {}, 0
    for s, x in zip(names, arrs):
        mean_rank[s] = ranks[start:start + len(x)].mean()
        start += len(x)
    rows = []
    for a, b in itertools.combinations(names, 2):
        na, nb = len(groups[a]), len(groups[b])
        z = (mean_rank[a] - mean_rank[b]) / np.sqrt(var0 * (1 / na + 1 / nb)) if var0 > 0 else np.nan
        rows.append((a, b, mean_rank[a] - mean_rank[b], z, float(2 * stats.norm.sf(abs(z))) if var0 > 0 else np.nan))
    df = pd.DataFrame(rows, columns=["group_a", "group_b", "rank_diff", "z", "p"])
    df["p_holm"] = holm(df["p"].fillna(1.0).to_numpy()) if len(df) else []
    return df


# ----------------------------------------------------------------------------- H1
def _subject_groups(wt, value, order=SUBJECTS):
    e = wt[wt["eligible"]]
    g = {s: e.loc[e["subject"] == s, value].dropna().to_numpy(dtype=float) for s in order}
    return {s: v for s, v in g.items() if len(v) >= 2}


def h1_test(wt, value="r_bar", n_boot=2000, seed=SEED):
    """H1 on one value per eligible work. Returns (summary dict, groups table, Games-Howell, Dunn)."""
    groups = _subject_groups(wt, value)
    names = list(groups)
    arrs = [groups[s] for s in names]
    summ = {"value": value, "n_eligible": int(sum(len(a) for a in arrs)), "groups": names}
    if len(arrs) < 2:
        summ.update(F=np.nan, df1=np.nan, df2=np.nan, p=np.nan, omega2=np.nan, omega2_ci_low=np.nan,
                    omega2_ci_high=np.nan, kruskal_H=np.nan, kruskal_p=np.nan, significant=False,
                    ordering=[], variance_ratio=np.nan)
        return summ, pd.DataFrame(), pd.DataFrame(), pd.DataFrame()
    wa = welch_anova(arrs)
    lo, hi = omega_squared_ci(arrs, n_boot, seed)
    kw = stats.kruskal(*arrs)
    var = np.array([a.var(ddof=1) for a in arrs])
    means = {s: float(groups[s].mean()) for s in names}
    summ.update(F=wa["F"], df1=wa["df1"], df2=wa["df2"], p=wa["p"], omega2=omega_squared(arrs),
                omega2_ci_low=lo, omega2_ci_high=hi, kruskal_H=float(kw.statistic), kruskal_p=float(kw.pvalue),
                significant=bool(wa["p"] < ALPHA), ordering=sorted(names, key=lambda s: -means[s]),
                variance_ratio=float(var.max() / var.min()) if var.min() > 0 else np.nan)
    table = pd.DataFrame({"subject": names, "n": [len(groups[s]) for s in names],
                          "mean": [means[s] for s in names],
                          "median": [float(np.median(groups[s])) for s in names],
                          "sd": [float(groups[s].std(ddof=1)) for s in names],
                          "skewness": [float(stats.skew(groups[s])) for s in names]})
    return summ, table, games_howell(groups), dunn(groups)


# ----------------------------------------------------------------------------- secondary questions
def rq1_recent_vs_older(wt, value="r_bar"):
    e = wt[wt["eligible"] & wt["recent"].notna() & wt[value].notna()]
    a, b = e.loc[e["recent"] == 1, value].to_numpy(float), e.loc[e["recent"] == 0, value].to_numpy(float)
    out = {"question": "RQ1 recent (2020+) vs older", "n_recent": len(a), "n_older": len(b)}
    if len(a) < 2 or len(b) < 2:
        return {**out, "statistic": np.nan, "p": np.nan, "effect": np.nan, "ci_low": np.nan, "ci_high": np.nan,
                "sensitivity_p": np.nan}
    t = stats.ttest_ind(a, b, equal_var=False)
    n1, n2 = len(a), len(b)
    sp = np.sqrt(((n1 - 1) * a.var(ddof=1) + (n2 - 1) * b.var(ddof=1)) / (n1 + n2 - 2))
    d = (a.mean() - b.mean()) / sp if sp > 0 else np.nan
    J = 1 - 3 / (4 * (n1 + n2) - 9)
    g = J * d
    se = np.sqrt((n1 + n2) / (n1 * n2) + g ** 2 / (2 * (n1 + n2 - 2)))
    mw = stats.mannwhitneyu(a, b, alternative="two-sided")
    return {**out, "statistic": float(t.statistic), "p": float(t.pvalue), "effect": float(g),
            "effect_name": "Hedges g (recent - older)", "ci_low": float(g - 1.96 * se),
            "ci_high": float(g + 1.96 * se), "sensitivity_p": float(mw.pvalue)}


def rq3_editions_vs_growth(wt, value="r_bar"):
    e = wt[wt["eligible"] & wt["edition_count"].notna() & wt[value].notna()]
    out = {"question": "RQ3 edition count vs growth", "n": len(e)}
    if len(e) < 3:
        return {**out, "statistic": np.nan, "p": np.nan, "effect": np.nan, "sensitivity_p": np.nan}
    rho = stats.spearmanr(e["edition_count"], e[value])
    pr = stats.pearsonr(np.log1p(e["edition_count"].to_numpy(float)), e[value].to_numpy(float))
    return {**out, "statistic": float(rho.statistic), "p": float(rho.pvalue), "effect": float(rho.statistic),
            "effect_name": "Spearman rho", "sensitivity_p": float(pr.pvalue),
            "pearson_r_log": float(pr.statistic)}


def _chi2_stat(counts):
    row, col, n = counts.sum(1, keepdims=True), counts.sum(0, keepdims=True), counts.sum()
    exp = row * col / n
    with np.errstate(divide="ignore", invalid="ignore"):
        return float(np.nansum((counts - exp) ** 2 / exp)), exp


def rq4_subject_vs_persistence(wt, n_perm=10000, seed=SEED):
    e = wt[wt["eligible"]]
    out = {"question": "RQ4 subject vs persistent grower", "n": len(e)}
    tab = pd.crosstab(e["subject"], e["persistent"].astype(int)).reindex(columns=[0, 1], fill_value=0)
    tab = tab.loc[tab.sum(axis=1) > 0]
    if len(tab) < 2 or (tab.sum(axis=0) == 0).any():
        return {**out, "statistic": np.nan, "p": np.nan, "effect": np.nan, "method": "undefined",
                "n_persistent": int(tab[1].sum()) if 1 in tab else 0}, tab
    counts = tab.to_numpy(float)
    chi2, exp = _chi2_stat(counts)
    N = counts.sum()
    v = float(np.sqrt(chi2 / N))                       # min(k-1, 2-1) = 1
    if (exp < 5).any():
        rng = np.random.default_rng(seed)
        s = np.repeat(np.arange(len(tab)), counts.sum(1).astype(int))
        f = np.concatenate([np.repeat([0, 1], c.astype(int)) for c in counts])
        # s and f above are aligned row by row: row i contributes counts[i,0] zeros then counts[i,1] ones
        hits = 0
        for _ in range(n_perm):
            c = np.bincount(s * 2 + rng.permutation(f), minlength=2 * len(tab)).reshape(len(tab), 2).astype(float)
            hits += _chi2_stat(c)[0] >= chi2 - 1e-12
        p, method = (hits + 1) / (n_perm + 1), f"Monte Carlo permutation ({n_perm})"
    else:
        p, method = float(stats.chi2_contingency(counts, correction=False)[1]), "chi-square"
    return {**out, "statistic": chi2, "df": (len(tab) - 1), "p": float(p), "effect": v,
            "effect_name": "Cramer's V", "method": method, "n_persistent": int(counts[:, 1].sum())}, tab


def secondary_family(wt):
    """RQ1, RQ3, RQ4 with Holm correction across the family."""
    r1, r3 = rq1_recent_vs_older(wt), rq3_editions_vs_growth(wt)
    r4, tab = rq4_subject_vs_persistence(wt)
    df = pd.DataFrame([r1, r3, r4])
    p = df["p"].fillna(1.0).to_numpy()
    df["p_holm"] = holm(p)
    df["significant_holm"] = df["p_holm"] < ALPHA
    return df, tab


# ----------------------------------------------------------------------------- robustness
def _row(name, wt, value, extra=None, n_boot=500):
    s, _, _, _ = h1_test(wt, value, n_boot=n_boot)
    counts = wt[wt["eligible"]].groupby("subject").size().to_dict()
    return {"scenario": name, "value": value, "n_eligible": s["n_eligible"],
            "n_by_subject": json.dumps({k: int(v) for k, v in sorted(counts.items())}),
            "F": s["F"], "p": s["p"], "omega2": s["omega2"], "kruskal_p": s["kruskal_p"],
            "significant": s["significant"], "ordering": ">".join(s["ordering"])}


def robustness_h1(panel, times=None, min_pairs=MIN_PAIRS, coverage_alts=(12, 1), n_boot=500,
                  first=WINDOW_FIRST, last=WINDOW_LAST):
    pairs = daily_pairs(panel, first, last)
    wt = work_table(panel, pairs, min_pairs)
    rows = [_row("primary: relative growth, coverage rule", wt, "r_bar", n_boot=n_boot),
            _row("growth definition: absolute change", wt, "g_bar", n_boot=n_boot)]
    for k in coverage_alts:
        rows.append(_row(f"coverage rule: at least {k} pairs", work_table(panel, pairs, k), "r_bar", n_boot=n_boot))
    e = wt[wt["eligible"]]
    if len(e):
        cut = e["c_first"].quantile(0.99)
        wt_top = wt.copy()
        wt_top.loc[wt_top["c_first"] > cut, "eligible"] = False
        rows.append(_row("extreme values: top 1% by starting count removed", wt_top, "r_bar", n_boot=n_boot))
    if times:
        pe = filter_pairs_by_elapsed(pairs, times)
        rows.append(_row("elapsed time: pairs 20-28 h apart only (Amendment 4)",
                         work_table(panel, pe, min_pairs), "r_bar", n_boot=n_boot))
    df = pd.DataFrame(rows)
    base = df.iloc[0]
    df["stable_vs_primary"] = [(r.significant == base.significant and r.ordering == base.ordering)
                               for r in df.itertuples()]
    return df


def robustness_persistence(panel, min_pairs=MIN_PAIRS, thresholds=(0.5, 0.6, 0.7),
                           first=WINDOW_FIRST, last=WINDOW_LAST):
    pairs = daily_pairs(panel, first, last)
    rows = []
    for t in thresholds:
        r4, _ = rq4_subject_vs_persistence(work_table(panel, pairs, min_pairs, persistence=t))
        rows.append({"threshold": t, "n": r4["n"], "n_persistent": r4.get("n_persistent"),
                     "chi2": r4["statistic"], "p": r4["p"], "cramers_v": r4["effect"],
                     "method": r4.get("method")})
    df = pd.DataFrame(rows)
    base = df.loc[df["threshold"] == 0.6].iloc[0]
    df["stable_vs_primary"] = [bool((r.p < ALPHA) == (base.p < ALPHA)) if pd.notna(r.p) and pd.notna(base.p) else False
                               for r in df.itertuples()]
    return df


# ----------------------------------------------------------------------------- driver
def run_all(raw_dir, out_dir, min_pairs=MIN_PAIRS, n_boot=2000):
    panel = load_panel(raw_dir)
    panel = panel[(panel["day"] >= WINDOW_FIRST) & (panel["day"] <= WINDOW_LAST)]
    if panel.empty:
        raise SystemExit("no valid snapshots in the collection window")
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    last_day = max(panel["day"])
    status = ("FINAL" if last_day == WINDOW_LAST and min_pairs == MIN_PAIRS
              else f"EXPLORATORY (data to {last_day}, coverage rule {min_pairs} pairs)")
    pairs = daily_pairs(panel)
    wt = work_table(panel, pairs, min_pairs)
    times = snapshot_times(raw_dir)

    n_days = panel["day"].nunique()
    n_works = panel["work_key"].nunique()
    coverage = len(panel) / (n_works * n_days)
    s_rel, tab, gh, dn = h1_test(wt, "r_bar", n_boot)
    s_abs, _, _, _ = h1_test(wt, "g_bar", n_boot)
    sec, contingency = secondary_family(wt)
    rob = robustness_h1(panel, times, min_pairs)
    rob_p = robustness_persistence(panel, min_pairs)

    desc = wt.groupby("subject").agg(works=("work_key", "size"), eligible=("eligible", "sum"),
                                     mean_share_zero=("share_zero", "mean"),
                                     persistent=("persistent", "sum")).reset_index()
    wt.to_csv(out / "work_level.csv", index=False)
    tab.to_csv(out / "h1_groups.csv", index=False)
    gh.to_csv(out / "h1_games_howell.csv", index=False)
    dn.to_csv(out / "h1_dunn.csv", index=False)
    sec.to_csv(out / "secondary.csv", index=False)
    contingency.to_csv(out / "rq4_contingency.csv")
    rob.to_csv(out / "robustness_h1.csv", index=False)
    rob_p.to_csv(out / "robustness_persistence.csv", index=False)
    desc.to_csv(out / "descriptives.csv", index=False)
    summary = {"status": status, "first_day": str(min(panel["day"])), "last_day": str(last_day),
               "unique_works": int(n_works), "days_with_data": int(n_days),
               "valid_snapshots": int(len(panel)), "coverage": float(coverage),
               "valid_pairs": int(len(pairs)), "eligible_works": int(wt["eligible"].sum()),
               "h1_relative": s_rel, "h1_absolute_sensitivity": s_abs}
    (out / "summary.json").write_text(json.dumps(summary, indent=2, default=str), encoding="utf-8")
    _write_report(out / "report.txt", summary, tab, gh, dn, sec, rob, rob_p)
    return summary


def _fmt(x, nd=4):
    return "nan" if x is None or (isinstance(x, float) and np.isnan(x)) else f"{x:.{nd}g}"


def _write_report(path, summary, tab, gh, dn, sec, rob, rob_p):
    s = summary["h1_relative"]
    L = [f"STATUS: {summary['status']}",
         f"window {summary['first_day']} .. {summary['last_day']}; works {summary['unique_works']}; "
         f"days {summary['days_with_data']}; valid snapshots {summary['valid_snapshots']}; "
         f"coverage {summary['coverage']:.3f}; eligible works {summary['eligible_works']}", "",
         "H1 Welch ANOVA on rbar (relative daily growth), one value per eligible work",
         f"  F({s['df1']}, {_fmt(s['df2'])}) = {_fmt(s['F'])}, p = {_fmt(s['p'])}, "
         f"omega2 = {_fmt(s['omega2'])} [95% CI {_fmt(s['omega2_ci_low'])}, {_fmt(s['omega2_ci_high'])}]",
         f"  Kruskal-Wallis H = {_fmt(s['kruskal_H'])}, p = {_fmt(s['kruskal_p'])}; "
         f"variance ratio {_fmt(s['variance_ratio'])}",
         f"  ordering of subject means (high to low): {' > '.join(s['ordering'])}", "",
         tab.to_string(index=False) if len(tab) else "(no groups)", "",
         "Games-Howell (no extra Holm step, Amendment 1)",
         gh.to_string(index=False) if len(gh) else "-", "",
         "Dunn (Holm-adjusted; sensitivity)", dn.to_string(index=False) if len(dn) else "-", "",
         "Secondary questions (Holm across RQ1, RQ3, RQ4)", sec.to_string(index=False), "",
         "Robustness of H1", rob.to_string(index=False), "",
         "Robustness of RQ4 persistence threshold", rob_p.to_string(index=False)]
    Path(path).write_text("\n".join(L) + "\n", encoding="utf-8")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Pre-registered statistics for BilimTrend")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--out", default="reports/results")
    ap.add_argument("--min-pairs", type=int, default=MIN_PAIRS,
                    help="coverage rule; anything but 17 makes the run EXPLORATORY")
    ap.add_argument("--boot", type=int, default=2000)
    a = ap.parse_args(argv)
    s = run_all(a.raw, a.out, a.min_pairs, a.boot)
    h = s["h1_relative"]
    print(f"{s['status']}")
    print(f"works {s['unique_works']}, eligible {s['eligible_works']}, coverage {s['coverage']:.3f}")
    print(f"H1: F={_fmt(h['F'])} p={_fmt(h['p'])} omega2={_fmt(h['omega2'])}  ordering {' > '.join(h['ordering'])}")
    print(f"wrote results to {a.out}")


if __name__ == "__main__":
    main()
