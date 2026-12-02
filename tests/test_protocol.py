"""Guards of the frozen forecasting protocol (SYNTHETIC fixtures only; windows shifted to fit the fixture)."""
from datetime import timedelta

import numpy as np
import pandas as pd
import pytest
from synth import D0, write_series

from bilimtrend.panel import load_panel, make_examples, make_features
from bilimtrend.protocol import (ProtocolError, evaluate_test, predict_origin, realised_outcomes,
                                 select_and_freeze)

DAY = lambda n: D0 + timedelta(n)                                   # noqa: E731
W = {"train_first": DAY(3), "train_last": DAY(9), "val_first": DAY(10), "val_last": DAY(11),
     "test_first": DAY(12), "test_last": DAY(13)}                   # freeze needs day 12; test outcomes arrive on days 13 and 14


def full_series(works=60, days=15, seed=5):
    rng = np.random.default_rng(seed)
    out = {}
    for i in range(works):
        c, row = int(rng.integers(20, 800)), []
        for _ in range(days):
            row.append(c)
            c += int(rng.choice([0, 0, 0, 0, 0, 1, 3, 12]))
        out[f"/works/OL{i + 1}W"] = row
    return out


@pytest.fixture
def stage(tmp_path):
    """stage(n) -> raw dir holding the first n collected days (the data as it stands on that morning)."""
    data = full_series()
    def make(n):
        raw = tmp_path / f"raw{n}"
        if not raw.exists():
            write_series(raw, D0, {k: v[:n] for k, v in data.items()})
        return raw
    return make


def freeze(stage, tmp_path, n=13, **kw):
    return select_and_freeze(stage(n), tmp_path / "model", W, cohort_sha=str(tmp_path / "none"), **kw)


def test_freeze_writes_model_and_a_manifest_whose_hash_matches_the_file(stage, tmp_path):
    m = freeze(stage, tmp_path)
    import hashlib
    assert hashlib.sha256((tmp_path / "model" / "model.joblib").read_bytes()).hexdigest() == m["model_sha256"]
    assert set(m["hyperparameters"]) == {"ridge", "rf"} and m["late_freeze"] is False
    assert m["rows"]["final_fit"] == m["rows"]["train"] + m["rows"]["validation"]
    assert m["latest_snapshot_day"] == DAY(12).isoformat()


def test_freeze_is_refused_a_second_time(stage, tmp_path):
    freeze(stage, tmp_path)
    with pytest.raises(ProtocolError, match="frozen once"):
        freeze(stage, tmp_path)


def test_freeze_is_refused_before_the_last_validation_outcome_has_arrived(stage, tmp_path):
    with pytest.raises(ProtocolError, match="has not arrived"):
        freeze(stage, tmp_path, n=12)                               # newest snapshot is day 11, need day 12


def test_freeze_is_refused_when_test_outcomes_are_already_visible_unless_declared_late(stage, tmp_path):
    with pytest.raises(ProtocolError, match="allow-late"):
        freeze(stage, tmp_path, n=14)
    m = freeze(stage, tmp_path, n=14, allow_late=True)
    assert m["late_freeze"] is True                                 # the exception is recorded, not hidden


def test_freezing_is_deterministic_for_the_same_data(stage, tmp_path):
    a = select_and_freeze(stage(13), tmp_path / "m1", W, cohort_sha=str(tmp_path / "none"))
    b = select_and_freeze(stage(13), tmp_path / "m2", W, cohort_sha=str(tmp_path / "none"))
    assert a["hyperparameters"] == b["hyperparameters"]
    pa, _ = predict_origin(stage(13), tmp_path / "m1", DAY(12), tmp_path / "p1")
    pb, _ = predict_origin(stage(13), tmp_path / "m2", DAY(12), tmp_path / "p2")
    assert pd.read_csv(pa).equals(pd.read_csv(pb))


def test_features_can_be_built_without_the_outcome_and_equal_the_later_features(stage):
    early = make_features(load_panel(stage(13)), DAY(12))           # day 13 (the outcome) does not exist yet
    assert "y" not in early.columns and len(early) > 0
    later = make_examples(load_panel(stage(14)))
    later = later[later["origin"] == DAY(12)].set_index("work_key")
    for col in ("g0", "g1", "g2", "log_count"):
        assert np.allclose(early.set_index("work_key")[col], later.loc[early["work_key"], col])


def test_predictions_are_archived_from_features_only_and_never_overwritten(stage, tmp_path):
    freeze(stage, tmp_path)
    path, n = predict_origin(stage(13), tmp_path / "model", DAY(12), tmp_path / "pred")
    df = pd.read_csv(path)
    assert n == len(df) > 0
    assert {"pred_zero", "pred_previous", "pred_ridge", "pred_rf"} <= set(df.columns) and "y" not in df.columns
    assert np.isfinite(df[["pred_ridge", "pred_rf"]]).all().all() and (df["pred_zero"] == 0).all()
    with pytest.raises(FileExistsError):
        predict_origin(stage(13), tmp_path / "model", DAY(12), tmp_path / "pred")


def test_prediction_is_refused_once_the_outcome_is_already_in_the_data(stage, tmp_path):
    freeze(stage, tmp_path)
    with pytest.raises(ProtocolError, match="already in data/raw"):
        predict_origin(stage(14), tmp_path / "model", DAY(12), tmp_path / "pred")


def test_prediction_is_refused_for_validation_origins_and_unseen_days(stage, tmp_path):
    freeze(stage, tmp_path)
    with pytest.raises(ProtocolError, match="not a test origin"):
        predict_origin(stage(13), tmp_path / "model", DAY(11), tmp_path / "pred")
    with pytest.raises(ProtocolError, match="no snapshot"):
        predict_origin(stage(13), tmp_path / "model", DAY(13), tmp_path / "pred")


def test_a_modified_model_file_is_detected_before_any_prediction(stage, tmp_path):
    freeze(stage, tmp_path)
    f = tmp_path / "model" / "model.joblib"
    f.write_bytes(f.read_bytes() + b"x")
    with pytest.raises(ProtocolError, match="SHA-256"):
        predict_origin(stage(13), tmp_path / "model", DAY(12), tmp_path / "pred")


def test_evaluation_matches_hand_calculation_and_runs_only_once(stage, tmp_path):
    freeze(stage, tmp_path)
    predict_origin(stage(13), tmp_path / "model", DAY(12), tmp_path / "pred")
    predict_origin(stage(14), tmp_path / "model", DAY(13), tmp_path / "pred")
    origins = [DAY(12), DAY(13)]
    result, table = evaluate_test(stage(15), tmp_path / "pred", tmp_path / "res", origins)
    truth = realised_outcomes(load_panel(stage(15)))
    truth = truth[truth["origin"].isin(origins)]
    assert result["evaluated_rows"] == len(truth) == int(table.loc["zero", "n"])
    assert table.loc["zero", "mae"] == pytest.approx(truth["y"].abs().mean(), abs=1e-4)
    assert (tmp_path / "res" / "test_evaluation.json").exists()
    with pytest.raises(ProtocolError, match="evaluated once"):
        evaluate_test(stage(15), tmp_path / "pred", tmp_path / "res", origins)


def test_evaluation_is_refused_when_a_prediction_file_or_an_outcome_is_missing(stage, tmp_path):
    freeze(stage, tmp_path)
    predict_origin(stage(13), tmp_path / "model", DAY(12), tmp_path / "pred")
    with pytest.raises(ProtocolError, match="missing archived prediction"):
        evaluate_test(stage(15), tmp_path / "pred", tmp_path / "res", [DAY(12), DAY(13)])
    with pytest.raises(ProtocolError, match="not collected yet"):
        evaluate_test(stage(13), tmp_path / "pred", tmp_path / "res2", [DAY(12)])
