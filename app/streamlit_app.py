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

import altair as alt
import pandas as pd
import streamlit as st

from bilimtrend import dashdata as D
from bilimtrend.panel import SUBJECTS

RAW, PRED, MANUAL = ROOT / "data" / "raw", ROOT / "predictions", ROOT / "data" / "manual" / "entries.csv"
COLORS = ["#257de0", "#f47230", "#00b894", "#f2a600"]  # science, technology, history, literature
SUBJ = list(SUBJECTS)
COLOR_OF = {s: COLORS[i % len(COLORS)] for i, s in enumerate(SUBJ)}
SUBJECT_SCALE = alt.Scale(domain=SUBJ, range=[COLOR_OF[s] for s in SUBJ])

st.set_page_config(page_title="BilimTrend", page_icon=":books:", layout="wide")
st.markdown(
    """
    <style>
    h1 {background: linear-gradient(90deg, #257de0, #00b894); -webkit-background-clip: text;
        -webkit-text-fill-color: transparent; font-weight: 800;}
    div[data-testid="stMetric"] {background: #f3f6fb; border: 1px solid #e1e8f2; border-radius: 14px;
        padding: 14px 18px;}
    div[data-testid="stMetricValue"] {color: #1b4f8f;}
    .view-note {background: #eef5ff; border-left: 4px solid #257de0; border-radius: 6px;
        padding: 10px 14px; margin: 4px 0 14px 0; color: #1f2937;}
    </style>
    """,
    unsafe_allow_html=True,
)
st.title("BilimTrend: Open Library want-to-read growth")


def note(text):
    """One-line explanation shown above each chart."""
    st.markdown(f'<div class="view-note">{text}</div>', unsafe_allow_html=True)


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

cov = D.coverage_by_day(panel)
n_works = panel["work_key"].nunique()
n_days = len(cov)
n_valid = int(cov.sum().sum())
n_missing = max(n_works * n_days - n_valid, 0)
k1, k2, k3, k4 = st.columns(4)
k1.metric("Works in the frozen cohort", f"{n_works:,}")
k2.metric("Days collected", f"{n_days}")
k3.metric("Valid observations", f"{n_valid:,}")
k4.metric("Missing work-days", f"{n_missing:,}")

st.sidebar.markdown("### BilimTrend")
st.sidebar.caption("Tracking short-term changes in Open Library reader-interest counts.")
view = st.sidebar.radio("View", ["1 Data health", "2 Growth by subject", "3 Work explorer",
                                  "4 Forecast archive", "5 Manual entry"])

if view.startswith("1"):
    st.subheader("Data health: valid works per day")
    note("One row per subject, one column per day. Dark green means all 150 works were collected and valid; "
         "a pale or empty cell would mark a missing day.")
    long = cov.rename_axis("day").reset_index().melt("day", var_name="subject", value_name="valid works")
    long["day"] = pd.to_datetime(long["day"])
    chart = (
        alt.Chart(long)
        .mark_rect(stroke="white", strokeWidth=2, cornerRadius=3)
        .encode(
            x=alt.X("yearmonthdate(day):O", title="Day (UTC)", axis=alt.Axis(format="%d %b", labelAngle=-45)),
            y=alt.Y("subject:N", title=None, sort=SUBJ),
            color=alt.Color("valid works:Q", scale=alt.Scale(domain=[0, 150], range=["#e8f4ee", "#00805f"]),
                            legend=alt.Legend(title="Valid works", orient="top")),
            tooltip=["subject:N", alt.Tooltip("day:T", title="Day"), "valid works:Q"],
        )
        .properties(height=alt.Step(48))
    )
    st.altair_chart(chart, width="stretch")
    with st.expander("Show the table"):
        st.dataframe(cov.assign(total=cov.sum(axis=1)), width="stretch")
    st.caption("A missing day is shown as a gap, never as zero. Each work counts once per UTC day.")

elif view.startswith("2"):
    st.subheader("Relative growth by subject")
    if status.startswith("EXPLORATORY"):
        st.info(f"{status}. Not the pre-registered result: the final test uses all 22 days and 17 pairs.")
    note("Relative growth is the day-to-day change in log(1 + want-to-read count). The charts compare subjects; "
         "the formal tests are in the report and in python -m bilimtrend.stats.")
    st.dataframe(summ.round(5), width="stretch")
    left, right = st.columns(2)
    for col, title, container in (("mean_r", "Mean relative growth per day", left),
                                  ("zero_share", "Share of day-pairs with no change", right)):
        if col not in summ.columns:
            continue
        data = summ[["subject", col]].copy()
        base = alt.Chart(data).encode(
            x=alt.X("subject:N", title=None, sort=SUBJ, axis=alt.Axis(labelAngle=0)),
            y=alt.Y(f"{col}:Q", title=title,
                    scale=alt.Scale(domain=[0, float(data[col].max()) * 1.2 or 1])),
            color=alt.Color("subject:N", scale=SUBJECT_SCALE, legend=None),
            tooltip=["subject:N", alt.Tooltip(f"{col}:Q", format=".5f")],
        )
        bars = base.mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
        labels = base.mark_text(dy=-6, fontSize=12).encode(text=alt.Text(f"{col}:Q", format=".4f"))
        with container:
            st.altair_chart((bars + labels).properties(height=300), width="stretch")
    st.caption("zero_share = share of day-pairs with no change. mean_r is the mean log1p growth per day "
               "(eligible works only). Official tests: python -m bilimtrend.stats.")

elif view.startswith("3"):
    st.subheader("Work explorer")
    note("Pick a subject and a work to see its want-to-read count over time. Gaps stay gaps.")
    st.markdown("**Largest net change per subject** (review aid, not a statistical result)")
    st.dataframe(D.top_changes(wt), width="stretch")
    c1, c2 = st.columns([1, 3])
    with c1:
        subj = st.selectbox("Subject", SUBJ)
    keys = sorted(panel.loc[panel["subject"] == subj, "work_key"].unique())
    with c2:
        key = st.selectbox("Work", keys)
    ser = D.work_series(panel, key)
    plot = ser[["day", "count"]].copy()
    plot["day"] = pd.to_datetime(plot["day"])
    color = COLOR_OF[subj]
    chart = (
        alt.Chart(plot)
        .mark_line(point=alt.OverlayMarkDef(size=60), strokeWidth=3, color=color)
        .encode(
            x=alt.X("day:T", title="Day (UTC)"),
            y=alt.Y("count:Q", title="Want-to-read count", scale=alt.Scale(zero=False)),
            tooltip=[alt.Tooltip("day:T", title="Day"), alt.Tooltip("count:Q", title="Count")],
        )
        .properties(height=340)
    )
    st.altair_chart(chart, width="stretch")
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
            note("Lower is better. A model is only useful if its bar is lower than the zero-change baseline.")
            sc = scores.copy()
            sc["origin"] = sc["origin"].astype(str)
            base = alt.Chart(sc).encode(
                x=alt.X("model:N", axis=None),
                y=alt.Y("mae:Q", title="Mean absolute error", scale=alt.Scale(zero=True)),
                color=alt.Color("model:N", legend=alt.Legend(title="Model", orient="top")),
                tooltip=["origin:N", "model:N", alt.Tooltip("mae:Q", format=".4f")],
            )
            bars = base.mark_bar(cornerRadiusTopLeft=5, cornerRadiusTopRight=5)
            vals = base.mark_text(dy=-7, fontSize=12).encode(text=alt.Text("mae:Q", format=".3f"))
            chart = (bars + vals).properties(width=280, height=300).facet(
                column=alt.Column("origin:N", title="Forecast origin"))
            st.altair_chart(chart)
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
        sj = st.selectbox("subject", SUBJ)
        dt = st.date_input("obs_date")
        cnt = st.text_input("want_to_read_count (whole number)")
        note_text = st.text_input("note (optional)")
        ok = st.form_submit_button("Validate and save")
    if ok:
        clean, errs = D.validate_manual_entry(wk, ttl, sj, dt, cnt, known)
        if errs:
            for e in errs:
                st.error(e)
        else:
            D.save_manual_entry(MANUAL, clean, note_text)
            st.success("Saved with source = manual.")
    st.markdown("**Entries so far**")
    st.dataframe(D.load_manual_entries(MANUAL), width="stretch")
