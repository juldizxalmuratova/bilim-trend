"""Tests for bilimtrend.forecast (synthetic fixtures only)."""
import numpy as np
import pandas as pd
import pytest
from synth import D0, write_series

from bilimtrend.forecast import (QuantileClipper, all_predictions, archive_predictions,
                                 cluster_bootstrap_mae_diff, metrics, select_hyperparameters, summary_table)
from bilimtrend.panel import load_panel, make_examples


def synthetic_examples(tmp_path, works=40, days=12, seed=1):
    rng = np.random.default_rng(seed)
    series = {}
    for i in range(works):
        c, row = int(rng.integers(20, 500)), []
        for _ in range(days):
            row.append(c)
            c += int(rng.choice([0, 0, 0, 0, 1, 2, 5]))
        series[f"/works/OL{i + 1}W"] = row
    write_series(tmp_path, D0, series)
    return make_examples(load_panel(tmp_path))


def test_metrics_match_hand_calculation():
    m = metrics([0, 0, 2, 4], [0, 1, 2, 1])
    assert m["mae"] == pytest.approx((0 + 1 + 0 + 3) / 4)
    assert m["rmse"] == pytest.approx(np.sqrt((0 + 1 + 0 + 9) / 4))
    assert m["n_nonzero"] == 2 and m["mae_nonzero"] == pytest.approx((0 + 3) / 2)


def test_zero_and_previous_baselines_predict_exactly_what_they_say(tmp_path):
    ex = synthetic_examples(tmp_path)
    origins = sorted(ex["origin"].unique())
    pred = all_predictions(ex[ex["origin"] <= origins[2]], ex[ex["origin"] >= origins[3]])
    assert (pred["pred_zero"] == 0).all() and (pred["pred_previous"] == pred["g0"]).all()


def test_all_models_predict_the_same_rows_with_finite_values(tmp_path):
    ex = synthetic_examples(tmp_path)
    origins = sorted(ex["origin"].unique())
    train, ev = ex[ex["origin"] <= origins[2]], ex[ex["origin"] >= origins[3]]
    pred = all_predictions(train, ev)
    assert len(pred) == len(ev) and list(pred["work_key"]) == list(ev["work_key"])
    for m in ("zero", "previous", "ridge", "rf"):
        assert np.isfinite(pred[f"pred_{m}"]).all()
    assert set(summary_table(pred).index) == {"zero", "previous", "ridge", "rf"}


def test_missing_edition_count_is_imputed_from_training_data_not_dropped(tmp_path):
    ex = synthetic_examples(tmp_path)
    origins = sorted(ex["origin"].unique())
    ex.loc[ex.index[::7], "log_edition"] = np.nan
    train, ev = ex[ex["origin"] <= origins[2]], ex[ex["origin"] >= origins[3]]
    pred = all_predictions(train, ev)
    assert len(pred) == len(ev) and np.isfinite(pred["pred_ridge"]).all()


def test_clipper_learns_its_bounds_from_training_rows_only():
    train = np.array([[0.0], [1.0], [2.0], [3.0], [4.0]] * 20)
    clip = QuantileClipper().fit(train)
    out = clip.transform(np.array([[-100.0], [2.0], [1000.0]]))
    assert out[0, 0] >= 0 and out[2, 0] <= 4 and out[1, 0] == 2.0


def test_cluster_bootstrap_is_deterministic_and_detects_a_clearly_better_model():
    rows = [(f"/works/OL{w}W", y) for w in range(30) for y in (0, 3, 0, 5)]
    df = pd.DataFrame(rows, columns=["work_key", "y"])
    df["pred_perfect"], df["pred_zero"] = df["y"].astype(float), 0.0
    a = cluster_bootstrap_mae_diff(df, "perfect", "zero", B=300, seed=7)
    b = cluster_bootstrap_mae_diff(df, "perfect", "zero", B=300, seed=7)
    assert a == b and a["diff"] < 0 and a["ci_high"] < 0 and a["works"] == 30


def test_hyperparameter_selection_uses_only_validation_rows_and_returns_both_models(tmp_path):
    ex = synthetic_examples(tmp_path)
    origins = sorted(ex["origin"].unique())
    train, val = ex[ex["origin"] <= origins[3]], ex[ex["origin"] >= origins[4]]
    chosen, scores = select_hyperparameters(train, val)
    assert set(chosen) == {"ridge", "rf"} and "alpha" in chosen["ridge"] and "max_depth" in chosen["rf"]
    with pytest.raises(ValueError, match="leakage"):
        select_hyperparameters(val, train)           # training on the future is refused


def test_prediction_archive_is_written_once_and_never_overwritten(tmp_path):
    ex = synthetic_examples(tmp_path / "raw")
    origins = sorted(ex["origin"].unique())
    pred = all_predictions(ex[ex["origin"] <= origins[2]], ex[ex["origin"] == origins[3]])
    path = archive_predictions(pred, tmp_path / "predictions" / "2026-11-20.csv")
    assert pd.read_csv(path).shape[0] == len(pred)
    with pytest.raises(FileExistsError):
        archive_predictions(pred, path)
