"""Data access and validation for the Streamlit dashboard (no Streamlit import here, so it is testable).

Source of truth is data/raw (same files that `bilimtrend.load` puts in PostgreSQL). Manual entries are kept in
a SEPARATE file (data/manual/entries.csv, source = "manual") and are NEVER read by the statistics or the
forecast: they are only shown on the dashboard, labelled as manual.
"""
from __future__ import annotations

import csv
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

from . import stats as S
from .panel import SUBJECTS, load_panel

MANUAL_COLUMNS = ["entered_utc", "source", "work_key", "title", "subject", "obs_date",
                  "want_to_read_count", "note"]
MAX_COUNT = 10_000_000


# ----------------------------------------------------------------------------- read side
def load_data(raw_dir):
    """Valid snapshots, one per work per UTC day (scheduled first). Empty frame if nothing is collected yet."""
    raw = Path(raw_dir)
    if not raw.exists() or not any(raw.glob("*/*/run_summary.json")):
        return pd.DataFrame(columns=["day", "work_key", "subject", "list_name", "count",
                                     "edition_count", "first_publish_year"])
    return load_panel(raw)


def coverage_by_day(panel):
    """Valid works per day and subject (pivot). Missing days are simply absent, never zero-filled."""
    if panel.empty:
        return pd.DataFrame(columns=list(SUBJECTS))
    t = panel.groupby(["day", "subject"])["work_key"].nunique().unstack("subject")
    return t.reindex(columns=list(SUBJECTS))


def growth_by_subject(panel, min_pairs=S.MIN_PAIRS):
    """Work table plus a subject summary. Label is FINAL only for the complete window and the 17-pair rule."""
    if panel.empty:
        return pd.DataFrame(), pd.DataFrame(), "NO DATA"
    p = panel[(panel["day"] >= S.WINDOW_FIRST) & (panel["day"] <= S.WINDOW_LAST)]
    if p.empty:
        return pd.DataFrame(), pd.DataFrame(), "NO DATA"
    wt = S.work_table(p, S.daily_pairs(p), min_pairs)
    last = max(p["day"])
    status = "FINAL" if (last == S.WINDOW_LAST and min_pairs == S.MIN_PAIRS) else \
        f"EXPLORATORY (data to {last}, coverage rule {min_pairs} pairs)"
    el = wt[wt["eligible"]]
    summ = el.groupby("subject").agg(works=("work_key", "size"), mean_r=("r_bar", "mean"),
                                     median_r=("r_bar", "median"), mean_g=("g_bar", "mean"),
                                     zero_share=("share_zero", "mean"),
                                     persistent=("persistent", "sum")).reindex(list(SUBJECTS)).reset_index()
    return wt, summ, status


def work_series(panel, work_key):
    """Count per day for one work; days without a valid snapshot are absent (gaps stay gaps)."""
    s = panel[panel["work_key"] == work_key].sort_values("day")
    return s[["day", "count"]].reset_index(drop=True)


def top_changes(wt, n=5):
    """Top n works per subject by net change. A review aid, not a statistical result."""
    if wt.empty:
        return wt
    cols = ["subject", "work_key", "c_first", "c_last", "net_change", "n_snapshots"]
    return (wt.sort_values("net_change", ascending=False).groupby("subject", sort=False)
            .head(n)[cols].sort_values(["subject", "net_change"], ascending=[True, False]).reset_index(drop=True))


def load_predictions(pred_dir):
    files = sorted(Path(pred_dir).glob("pred_*.csv")) if Path(pred_dir).exists() else []
    if not files:
        return pd.DataFrame()
    return pd.concat([pd.read_csv(f, encoding="utf-8") for f in files], ignore_index=True)


PRED_COLS = {"zero": "pred_zero", "previous growth": "pred_previous", "Ridge": "pred_ridge",
             "Random Forest": "pred_rf"}


def score_predictions(preds, panel):
    """MAE per origin day and model on the days whose outcome is already collected.

    Realised change = c(target) - c(origin), only when both days have a valid snapshot. Origins whose target day
    is not collected yet are reported as pending, not scored.
    """
    if preds.empty or panel.empty:
        return pd.DataFrame(columns=["origin", "model", "n", "mae"]), []
    cnt = panel.set_index(["work_key", "day"])["count"]
    rows, pending = [], []
    for origin, g in preds.groupby("origin"):
        o, t = pd.to_datetime(origin).date(), pd.to_datetime(g["target_day"].iloc[0]).date()
        a = cnt.reindex(pd.MultiIndex.from_arrays([g["work_key"], [o] * len(g)])).to_numpy(dtype=float)
        b = cnt.reindex(pd.MultiIndex.from_arrays([g["work_key"], [t] * len(g)])).to_numpy(dtype=float)
        y = b - a
        ok = ~np.isnan(y)
        if ok.sum() == 0:
            pending.append(str(origin))
            continue
        for name, col in PRED_COLS.items():
            rows.append({"origin": str(origin), "model": name, "n": int(ok.sum()),
                         "mae": float(np.mean(np.abs(g[col].to_numpy(dtype=float)[ok] - y[ok])))})
    return pd.DataFrame(rows, columns=["origin", "model", "n", "mae"]), pending


# ----------------------------------------------------------------------------- manual entry (kiritish)
def validate_manual_entry(work_key, title, subject, obs_date, count, known_keys=None, today=None):
    """Return (clean_dict, errors). Rules mirror the collector: a count is a whole number >= 0; missing is not zero."""
    errors = []
    today = today or datetime.now(timezone.utc).date()
    key = (work_key or "").strip()
    if not (key.startswith("/works/OL") and key.endswith("W") and key[9:-1].isdigit()):
        errors.append("work_key must look like /works/OL12345W")
    elif known_keys is not None and key not in known_keys:
        errors.append("work_key is not in the frozen cohort")
    ttl = (title or "").strip()
    if not ttl:
        errors.append("title is empty")
    elif len(ttl) > 300:
        errors.append("title is longer than 300 characters")
    if subject not in SUBJECTS:
        errors.append(f"subject must be one of {', '.join(SUBJECTS)}")
    try:
        d = obs_date if isinstance(obs_date, date) else datetime.strptime(str(obs_date), "%Y-%m-%d").date()
        if d > today:
            errors.append("obs_date is in the future")
    except ValueError:
        d = None
        errors.append("obs_date must be YYYY-MM-DD")
    c = None
    if count is None or (isinstance(count, str) and not count.strip()):
        errors.append("count is missing (a missing count is not zero: leave the entry out instead)")
    else:
        try:
            if isinstance(count, float) and not float(count).is_integer():
                raise ValueError
            c = int(count)
            if c < 0 or c > MAX_COUNT:
                errors.append(f"count must be between 0 and {MAX_COUNT}")
        except (TypeError, ValueError):
            errors.append("count must be a whole number")
    if errors:
        return None, errors
    return {"work_key": key, "title": ttl, "subject": subject, "obs_date": d.isoformat(),
            "want_to_read_count": c}, []


def save_manual_entry(path, clean, note=""):
    """Append one validated row. Returns the stored row. Never touches data/raw."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    row = {"entered_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "source": "manual",
           **clean, "note": note.strip()}
    new = not p.exists()
    with p.open("a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=MANUAL_COLUMNS)
        if new:
            w.writeheader()
        w.writerow(row)
    return row


def load_manual_entries(path):
    p = Path(path)
    if not p.exists():
        return pd.DataFrame(columns=MANUAL_COLUMNS)
    return pd.read_csv(p, encoding="utf-8")
