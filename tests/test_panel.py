"""Tests for bilimtrend.panel (synthetic fixtures only)."""
from datetime import date, timedelta

import numpy as np
import pytest
from synth import D0, write_run, write_series

from bilimtrend.panel import assert_no_leakage, load_panel, make_examples, split_of


def test_panel_keeps_one_snapshot_per_work_per_day_preferring_scheduled(tmp_path):
    write_run(tmp_path, D0, "20261116T010000Z", "manual", {"/works/OL1W": 100}, observed="01:00:00")
    write_run(tmp_path, D0, "20261116T032000Z", "scheduled", {"/works/OL1W": 111})
    p = load_panel(tmp_path)
    assert len(p) == 1 and p.loc[0, "count"] == 111


def test_missing_and_quarantined_rows_never_enter_the_panel_as_zero(tmp_path):
    write_run(tmp_path, D0, "20261116T032000Z", "scheduled",
              {"/works/OL1W": 5, "/works/OL2W": None, "/works/OL3W": 7},
              status={"/works/OL3W": "quarantine"})
    p = load_panel(tmp_path)
    assert list(p["work_key"]) == ["/works/OL1W"]


def test_example_features_and_target_are_computed_from_the_right_days(tmp_path):
    write_series(tmp_path, D0, {"/works/OL1W": [10, 12, 15, 15, 20]})
    ex = make_examples(load_panel(tmp_path))
    assert len(ex) == 1
    r = ex.iloc[0]
    assert r["origin"] == D0 + timedelta(3) and r["target_day"] == D0 + timedelta(4)
    assert (r["g2"], r["g1"], r["g0"], r["y"]) == (2, 3, 0, 5)
    assert r["log_count"] == pytest.approx(np.log1p(15))


def test_features_do_not_depend_on_the_future_outcome(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    write_series(a, D0, {"/works/OL1W": [10, 12, 15, 15, 20]})
    write_series(b, D0, {"/works/OL1W": [10, 12, 15, 15, 999]})       # only the day t+1 value differs
    ea, eb = make_examples(load_panel(a)).iloc[0], make_examples(load_panel(b)).iloc[0]
    for col in ("g0", "g1", "g2", "log_count", "log_edition", "recent"):
        assert ea[col] == eb[col] or (np.isnan(ea[col]) and np.isnan(eb[col]))
    assert ea["y"] != eb["y"]


def test_a_gap_day_removes_every_example_that_would_cross_it(tmp_path):
    gap = D0 + timedelta(2)                                               # 18 Nov has no valid snapshot
    write_series(tmp_path, D0, {"/works/OL1W": [10, 12, None, 15, 20, 22, 25, 26, 30, 31]})
    ex = make_examples(load_panel(tmp_path))
    assert len(ex) > 0                                                    # clean days after the gap still count
    for o in ex["origin"]:
        assert not (o - timedelta(3) <= gap <= o + timedelta(1)), f"origin {o} crosses the gap"


def test_work_missing_on_one_needed_day_is_dropped_but_other_works_remain(tmp_path):
    write_series(tmp_path, D0, {"/works/OL1W": [10, 12, 15, 15, 20], "/works/OL2W": [1, None, 3, 4, 5]})
    ex = make_examples(load_panel(tmp_path))
    assert set(ex["work_key"]) == {"/works/OL1W"}


def test_split_boundaries_follow_the_frozen_plan():
    assert split_of(date(2026, 11, 18)) == "outside"
    assert [split_of(date(2026, 11, d)) for d in (19, 28)] == ["train", "train"]
    assert [split_of(date(2026, 11, 29)), split_of(date(2026, 12, 2))] == ["validation", "validation"]
    assert [split_of(date(2026, 12, 3)), split_of(date(2026, 12, 6))] == ["test", "test"]
    assert split_of(date(2026, 12, 7)) == "outside"


def test_leakage_guard_rejects_training_outcomes_that_arrive_after_the_first_evaluation_origin(tmp_path):
    write_series(tmp_path, D0, {f"/works/OL{i}W": [10, 12, 15, 15, 20, 22, 25, 30] for i in range(1, 4)})
    ex = make_examples(load_panel(tmp_path))
    origins = sorted(ex["origin"].unique())
    train, ev = ex[ex["origin"] <= origins[1]], ex[ex["origin"] >= origins[2]]
    assert_no_leakage(train, ev)                                     # train targets known at first eval origin
    with pytest.raises(ValueError, match="leakage"):
        assert_no_leakage(ex[ex["origin"] <= origins[2]], ev)       # a training outcome arrives too late
    with pytest.raises(ValueError, match="leakage"):
        assert_no_leakage(ev, ev)                                    # same rows on both sides
