"""BilimTrend dashboard.  Run from the repo root:

    $env:PYTHONPATH = "src"
    streamlit run app/streamlit_app.py

Reads data/raw and predictions/ (files, no secrets, no database needed). Five views:
1 Data health, 2 Growth by subject, 3 Work explorer, 4 Forecast archive, 5 Manual entry.
"""
import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("BILIMTREND_ROOT") or Path(__file__).resolve().parents[1])
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import pandas as pd
import streamlit as st

from bilimtrend import dashdata as D
from bilimtrend.panel import SUBJECTS

RAW, PRED, MANUAL = ROOT / "data" / "raw", ROOT / "predictions", ROOT / "data" / "manual" / "entries.csv"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # science, technology, history, literature

st.set_page_config(page_title="BilimTrend", layout="wide")
st.title("BilimTrend: Open Library want-to-read growth")


@st.cache_data(show_spinner=False)
def _panel(_stamp):
    return D.load_data(RAW)


stamp = sum(p.stat().st_mtime_ns for p in RAW.glob("*/*/run_summary.json")) if RAW.exists() else 0
panel = _panel(stamp)
if panel.empty:
    st.warning("No collected data found in data/raw yet. Pull the latest commits (git pull) and reload.")
    st.stop()

wt, summ, status = D.growth_by_subject(panel)
first, last = min(panel["day"]), max(panel["day"])
st.caption(f"Data: {first} to {last} | {panel['work_key'].nunique()} works | results status: **{status}**")

view = st.sidebar.radio("View", ["1 Data health", "2 Growth by subject", "3 Work explorer",
                                  "4 Forecast archive", "5 Manual entry"])

if view.startswith("1"):
    st.subheader("Data health: valid works per day")
    cov = D.coverage_by_day(panel)
    st.line_chart(cov, color=COLORS)
    st.dataframe(cov.assign(total=cov.sum(axis=1)), width="stretch")
    st.caption("A missing day is shown as a gap, never as zero. Each work counts once per UTC day.")

elif view.startswith("2"):
    st.subheader("Relative growth by subject")
    if status.startswith("EXPLORATORY"):
        st.info(f"{status}. Not the pre-registered result: the final test uses all 22 days and 17 pairs.")
    st.dataframe(summ.round(5), width="stretch")
    st.bar_chart(summ.set_index("subject")["zero_share"], color="#257de0")
    st.caption("zero_share = share of day-pairs with no change. mean_r is the mean log1p growth per day "
               "(eligible works only). Official tests: python -m bilimtrend.stats.")

elif view.startswith("3"):
    st.subheader("Work explorer")
    st.markdown("**Largest net change per subject** (review aid, not a statistical result)")
    st.dataframe(D.top_changes(wt), width="stretch")
    subj = st.selectbox("Subject", list(SUBJECTS))
    keys = sorted(panel.loc[panel["subject"] == subj, "work_key"].unique())
    key = st.selectbox("Work", keys)
    ser = D.work_series(panel, key)
    st.line_chart(ser.set_index("day")["count"], color=COLORS[list(SUBJECTS).index(subj)])
    st.caption(f"{len(ser)} valid snapshots for {key}; gaps stay gaps.")

elif view.startswith("4"):
    st.subheader("Forecast archive vs realised change")
    preds = D.load_predictions(PRED)
    if preds.empty:
        st.info("No predictions archived yet.")
    else:
        scores, pending = D.score_predictions(preds, panel)
        st.write(f"Archived origins: {', '.join(sorted(map(str, preds['origin'].unique())))}")
        if not scores.empty:
            st.dataframe(scores.pivot(index="origin", columns="model", values="mae").round(4),
                         width="stretch")
            st.caption("Mean absolute error of the one-day-ahead change. Predictions are write-once; "
                       "the official test was evaluated once, on the origins of 3 and 4 Dec (see the README).")
        if pending:
            st.write(f"Outcome not collected yet for origin(s): {', '.join(pending)}")

else:
    st.subheader("Manual entry (kept separate)")
    st.warning("Manual entries are labelled source = manual. They are stored in data/manual/entries.csv and are "
               "never used by the statistics or the forecast.")
    known = set(panel["work_key"])
    with st.form("entry", clear_on_submit=True):
        wk = st.text_input("work_key (e.g. /works/OL12345W)")
        ttl = st.text_input("title")
        sj = st.selectbox("subject", list(SUBJECTS))
        dt = st.date_input("obs_date")
        cnt = st.text_input("want_to_read_count (whole number)")
        note = st.text_input("note (optional)")
        ok = st.form_submit_button("Validate and save")
    if ok:
        clean, errs = D.validate_manual_entry(wk, ttl, sj, dt, cnt, known)
        if errs:
            for e in errs:
                st.error(e)
        else:
            D.save_manual_entry(MANUAL, clean, note)
            st.success("Saved with source = manual.")
    st.markdown("**Entries so far**")
    st.dataframe(D.load_manual_entries(MANUAL), width="stretch")
