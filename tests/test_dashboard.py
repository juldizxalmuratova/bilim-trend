"""Dashboard data-layer tests on synthetic data (test only; no network, no database, no Streamlit)."""
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from bilimtrend import dashdata as D
from bilimtrend.panel import SUBJECTS

FIRST = date(2026, 11, 16)


def write_raw(root, days=22, per=6, skip=(), seed=3):
    rng = np.random.default_rng(seed)
    base = {}
    for si, s in enumerate(SUBJECTS):
        for i in range(per):
            base[f"/works/OL{si}{i:02d}W"] = (s, int(rng.integers(20, 300)))
    for d in range(days):
        if d in skip:
            continue
        day = FIRST + timedelta(d)
        run = root / day.isoformat() / f"{day:%Y%m%d}T032000Z"
        run.mkdir(parents=True)
        (run / "run_summary.json").write_text(json.dumps(
            {"trigger": "scheduled", "run_id": run.name, "started_utc": f"{day}T03:20:00Z"}))
        lines = ["obs_date,work_key,subject,list_name,want_to_read_count,edition_count,first_publish_year,status,observed_utc"]
        for k, (s, c) in base.items():
            lines.append(f"{day},{k},{s},TREND,{c + d * 2},10,2021,valid,{day}T03:21:00Z")
        (run / "observations.csv").write_text("\n".join(lines) + "\n")
    return base


def test_load_data_empty_folder_gives_empty_frame(tmp_path):
    assert D.load_data(tmp_path / "nope").empty


def test_coverage_missing_day_is_absent_not_zero(tmp_path):
    write_raw(tmp_path, days=6, skip=(2,))
    cov = D.coverage_by_day(D.load_data(tmp_path))
    assert FIRST + timedelta(2) not in cov.index
    assert (cov.to_numpy() == 6).all()


def test_growth_label_exploratory_until_window_complete(tmp_path):
    write_raw(tmp_path, days=10)
    _, summ, status = D.growth_by_subject(D.load_data(tmp_path), min_pairs=5)
    assert status.startswith("EXPLORATORY") and len(summ) == 4


def test_growth_label_final_for_full_window(tmp_path):
    write_raw(tmp_path, days=22)
    _, _, status = D.growth_by_subject(D.load_data(tmp_path))
    assert status == "FINAL"


def test_top_changes_at_most_five_per_subject(tmp_path):
    write_raw(tmp_path, days=10, per=8)
    wt, _, _ = D.growth_by_subject(D.load_data(tmp_path), min_pairs=5)
    assert D.top_changes(wt).groupby("subject").size().max() == 5


def test_work_series_keeps_gap(tmp_path):
    base = write_raw(tmp_path, days=6, skip=(3,))
    s = D.work_series(D.load_data(tmp_path), next(iter(base)))
    assert len(s) == 5 and FIRST + timedelta(3) not in set(s["day"])


def test_score_predictions_mae_and_pending(tmp_path):
    base = write_raw(tmp_path / "raw", days=3)
    panel = D.load_data(tmp_path / "raw")
    keys = list(base)
    o, t, t2 = FIRST + timedelta(1), FIRST + timedelta(2), FIRST + timedelta(3)
    rows = [{"work_key": k, "origin": str(o), "target_day": str(t), "pred_zero": 0.0,
             "pred_previous": 2.0, "pred_ridge": 2.0, "pred_rf": 1.0} for k in keys]
    rows += [{"work_key": k, "origin": str(t), "target_day": str(t2), "pred_zero": 0.0,
              "pred_previous": 2.0, "pred_ridge": 2.0, "pred_rf": 1.0} for k in keys]
    scores, pending = D.score_predictions(pd.DataFrame(rows), panel)
    got = scores[scores["origin"] == str(o)].set_index("model")["mae"]
    assert got["zero"] == pytest.approx(2.0) and got["Ridge"] == pytest.approx(0.0)
    assert got["Random Forest"] == pytest.approx(1.0)
    assert pending == [str(t)]  # day 4 not collected yet: not scored, not zero


@pytest.mark.parametrize("kw,fragment", [
    (dict(work_key="OL1W"), "work_key"),
    (dict(title="  "), "title is empty"),
    (dict(subject="cooking"), "subject"),
    (dict(obs_date="2026-13-40"), "YYYY-MM-DD"),
    (dict(obs_date="2999-01-01"), "future"),
    (dict(count=""), "missing"),
    (dict(count="-5"), "between"),
    (dict(count="12.5"), "whole number"),
    (dict(count="abc"), "whole number"),
    (dict(work_key="/works/OL999W"), "frozen cohort"),
])
def test_manual_entry_rejects_bad_input(kw, fragment):
    args = dict(work_key="/works/OL1W".replace("OL1W", "OL100W"), title="A book", subject="science",
                obs_date="2026-12-01", count="10", known_keys={"/works/OL100W"}, today=date(2026, 12, 3))
    args.update(kw)
    clean, errs = D.validate_manual_entry(**args)
    assert clean is None and any(fragment in e for e in errs)


def test_manual_entry_accepts_valid_and_zero_count():
    clean, errs = D.validate_manual_entry("/works/OL100W", "A book", "history", "2026-12-01", "0",
                                          {"/works/OL100W"}, date(2026, 12, 3))
    assert errs == [] and clean["want_to_read_count"] == 0


def test_manual_entry_saved_separately_and_labelled(tmp_path):
    base = write_raw(tmp_path / "raw", days=4)
    before = sorted(p.name for p in (tmp_path / "raw").rglob("*") if p.is_file())
    path = tmp_path / "manual" / "entries.csv"
    clean, _ = D.validate_manual_entry(next(iter(base)), "T", "science", "2026-11-17", "55", None, date(2026, 12, 3))
    D.save_manual_entry(path, clean, "checked by hand")
    D.save_manual_entry(path, clean)
    df = D.load_manual_entries(path)
    assert len(df) == 2 and set(df["source"]) == {"manual"}
    assert before == sorted(p.name for p in (tmp_path / "raw").rglob("*") if p.is_file())  # raw untouched
    assert len(D.load_data(tmp_path / "raw")) == len(base) * 4  # analysis panel ignores manual rows
