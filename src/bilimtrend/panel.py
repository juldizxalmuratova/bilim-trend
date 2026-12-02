"""Analysis panel and forecast examples built from data/raw (no database needed).

    panel    one analytical snapshot per work per UTC day (analysis plan section 2):
             scheduled run first, then the earliest valid observation (same rule as the
             daily_snapshots view in db/schema.sql)
    examples one row per (work, origin day t): features use ONLY snapshots t-3..t and the
             target is the one-day change c(t+1) - c(t)   (plan section 5)

Missing is never zero: a work without a valid snapshot on any needed day produces NO example for
that origin. A gap day therefore removes the examples that would cross it instead of inventing values.
"""
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

LOOKBACK = 3                                   # maximum feature lookback, plan section 5
RECENT_FROM_YEAR = 2020
SUBJECTS = ("science", "technology", "history", "literature")

# Chronological boundaries frozen in docs/analysis_plan.md section 5 (origin days, inclusive).
TRAIN_FIRST, TRAIN_LAST = date(2026, 11, 19), date(2026, 11, 28)
VAL_FIRST, VAL_LAST = date(2026, 11, 29), date(2026, 12, 2)
TEST_FIRST, TEST_LAST = date(2026, 12, 3), date(2026, 12, 6)

FEATURES = ["g0", "g1", "g2", "log_count", "log_edition", "recent",
            *[f"subj_{s}" for s in SUBJECTS]]


def load_panel(raw_dir):
    """Long table: day, work_key, subject, list_name, count, edition_count, first_publish_year."""
    frames = []
    for summary_path in sorted(Path(raw_dir).glob("*/*/run_summary.json")):
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        obs = pd.read_csv(summary_path.parent / "observations.csv", dtype=str, keep_default_na=False)
        obs = obs[obs["status"] == "valid"]
        if obs.empty:
            continue
        frames.append(pd.DataFrame({
            "day": pd.to_datetime(obs["obs_date"]).dt.date,
            "work_key": obs["work_key"], "subject": obs["subject"], "list_name": obs["list_name"],
            "count": pd.to_numeric(obs["want_to_read_count"]),
            "edition_count": pd.to_numeric(obs["edition_count"].replace("", np.nan)),
            "first_publish_year": pd.to_numeric(obs["first_publish_year"].replace("", np.nan)),
            "_rank": 0 if summary["trigger"] == "scheduled" else 1,
            "_observed": obs["observed_utc"], "_run": summary["run_id"]}))
    if not frames:
        return pd.DataFrame(columns=["day", "work_key", "subject", "list_name", "count",
                                     "edition_count", "first_publish_year"])
    panel = pd.concat(frames, ignore_index=True)
    panel = panel.sort_values(["work_key", "day", "_rank", "_observed", "_run"])
    panel = panel.drop_duplicates(["work_key", "day"], keep="first")
    return panel.drop(columns=["_rank", "_observed", "_run"]).reset_index(drop=True)


def split_of(origin):
    """'train' / 'validation' / 'test' by origin day, or 'outside' (before 19 Nov or after 6 Dec)."""
    if TRAIN_FIRST <= origin <= TRAIN_LAST:
        return "train"
    if VAL_FIRST <= origin <= VAL_LAST:
        return "validation"
    if TEST_FIRST <= origin <= TEST_LAST:
        return "test"
    return "outside"


def make_examples(panel, lookback=LOOKBACK, with_target=True, origins=None):
    """Forecast examples for every origin day whose lookback days (and target day) are all observed.

    with_target=False builds FEATURES ONLY (no target column, the day after the origin is not needed):
    this is how predictions are made before the outcome exists. `origins` limits the origin days built.
    """
    if panel.empty:
        return pd.DataFrame()
    counts = panel.pivot(index="work_key", columns="day", values="count")
    editions = panel.pivot(index="work_key", columns="day", values="edition_count")
    meta = panel.sort_values("day").groupby("work_key").agg(
        subject=("subject", "last"), list_name=("list_name", "last"),
        first_publish_year=("first_publish_year", "last"))
    have = set(counts.columns)
    out = []
    for t in sorted(have):
        if origins is not None and t not in origins:
            continue
        days = [t - timedelta(k) for k in range(lookback, -1, -1)]                      # t-3 .. t
        if with_target:
            days.append(t + timedelta(1))                                                # t+1 (the outcome)
        if not all(d in have for d in days):
            continue
        c = counts[days].dropna()                     # only works observed on ALL needed days
        if c.empty:
            continue
        m = c.to_numpy(dtype=float)                   # columns: t-3, t-2, t-1, t, t+1
        ex = pd.DataFrame({"work_key": c.index, "origin": t, "target_day": t + timedelta(1)})
        ex["g2"], ex["g1"], ex["g0"] = m[:, 1] - m[:, 0], m[:, 2] - m[:, 1], m[:, 3] - m[:, 2]
        ex["count_t"] = m[:, 3]
        if with_target:
            ex["y"] = m[:, 4] - m[:, 3]               # target: c(t+1) - c(t)
        ex["log_count"] = np.log1p(m[:, 3])
        ed = editions.loc[c.index, t].to_numpy(dtype=float)
        ex["log_edition"] = np.log1p(ed)              # stays NaN if unknown (imputed on train data only)
        info = meta.loc[c.index]
        ex["subject"] = info["subject"].to_numpy()
        ex["list_name"] = info["list_name"].to_numpy()
        year = info["first_publish_year"].to_numpy(dtype=float)
        ex["recent"] = np.where(np.isnan(year), np.nan, (year >= RECENT_FROM_YEAR).astype(float))
        for s in SUBJECTS:
            ex[f"subj_{s}"] = (ex["subject"] == s).astype(float)
        out.append(ex)
    if not out:
        return pd.DataFrame()
    ex = pd.concat(out, ignore_index=True)
    ex["split"] = [split_of(o) for o in ex["origin"]]
    return ex.sort_values(["origin", "work_key"]).reset_index(drop=True)


def assert_no_leakage(train, evaluate):
    """Every training outcome must already be known when the first evaluation origin is predicted."""
    if train.empty or evaluate.empty:
        return
    if max(train["target_day"]) > min(evaluate["origin"]):
        raise ValueError(f"leakage: a training outcome arrives on {max(train['target_day'])}, "
                         f"after the first evaluation origin {min(evaluate['origin'])}")
    overlap = set(zip(train["work_key"], train["origin"])) & set(zip(evaluate["work_key"], evaluate["origin"]))
    if overlap:
        raise ValueError(f"leakage: {len(overlap)} (work, origin) rows are in both train and evaluation")


def make_features(panel, origin, lookback=LOOKBACK):
    """Features for ONE origin day, built without the outcome (it may not exist yet)."""
    return make_examples(panel, lookback, with_target=False, origins={origin})
