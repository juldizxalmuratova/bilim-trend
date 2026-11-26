"""One-day-ahead forecasting of the change in want_to_read_count (analysis plan section 5).

Models compared on IDENTICAL eligible examples:
    zero      predicts no change                      (baseline)
    previous  predicts yesterday's change g0          (baseline)
    ridge     Ridge regression                        (median-impute -> clip -> scale -> Ridge)
    rf        Random Forest regressor                 (median-impute -> forest)
Metrics: MAE (primary), RMSE, MAE on non-zero actual changes, and a cluster bootstrap over WORKS for the
paired MAE difference versus each baseline (the rows of one work are not independent).

Leakage rules: features come only from days <= origin (panel.make_examples); imputation values, clipping
bounds and scaling are fitted on the training rows only; every training outcome must already be known at the
first evaluation origin (panel.assert_no_leakage); hyperparameters are chosen on VALIDATION origins only;
test origins are never used for any choice. Predictions are archived, never overwritten.

    python -m bilimtrend.forecast dev --raw data/raw     development check on already-known training days
"""
import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.base import BaseEstimator, TransformerMixin
from sklearn.ensemble import RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from bilimtrend.panel import FEATURES, assert_no_leakage, load_panel, make_examples

MODELS = ("zero", "previous", "ridge", "rf")
BASELINES = ("zero", "previous")
RIDGE_ALPHAS = (0.1, 1.0, 10.0, 100.0, 1000.0)
RF_GRID = [{"max_depth": d, "min_samples_leaf": leaf} for d in (3, 6, 10) for leaf in (10, 30)]
DEFAULT_HP = {"ridge": {"alpha": 10.0}, "rf": {"max_depth": 6, "min_samples_leaf": 20}}
CLIP_QUANTILES = (0.005, 0.995)
BOOTSTRAP_B, SEED = 2000, 0


class QuantileClipper(BaseEstimator, TransformerMixin):
    """Clips each feature to quantile bounds learned on the TRAINING rows only."""

    def __init__(self, quantiles=CLIP_QUANTILES):
        self.quantiles = quantiles

    def fit(self, X, y=None):
        X = np.asarray(X, dtype=float)
        self.lo_, self.hi_ = np.quantile(X, self.quantiles[0], axis=0), np.quantile(X, self.quantiles[1], axis=0)
        return self

    def transform(self, X):
        return np.clip(np.asarray(X, dtype=float), self.lo_, self.hi_)


def build_model(kind, **hp):
    imputer = SimpleImputer(strategy="median", keep_empty_features=True)
    if kind == "ridge":
        return Pipeline([("impute", imputer), ("clip", QuantileClipper()), ("scale", StandardScaler()),
                         ("model", Ridge(alpha=hp.get("alpha", 10.0)))])
    if kind == "rf":
        return Pipeline([("impute", imputer),
                         ("model", RandomForestRegressor(n_estimators=200, random_state=SEED, n_jobs=1,
                                                         max_depth=hp.get("max_depth", 6),
                                                         min_samples_leaf=hp.get("min_samples_leaf", 20)))])
    raise ValueError(f"unknown model {kind!r}")


def all_predictions(train, evaluate, hp=None):
    """Copy of `evaluate` with one prediction column per model. Fits on `train` only."""
    assert_no_leakage(train, evaluate)
    hp = hp or DEFAULT_HP
    out = evaluate.copy()
    out["pred_zero"] = 0.0
    out["pred_previous"] = out["g0"]
    for kind in ("ridge", "rf"):
        model = build_model(kind, **hp[kind]).fit(train[FEATURES], train["y"])
        out[f"pred_{kind}"] = model.predict(evaluate[FEATURES])
    return out


def metrics(y, pred):
    y, pred = np.asarray(y, dtype=float), np.asarray(pred, dtype=float)
    err = pred - y
    nz = y != 0
    return {"n": int(len(y)), "mae": float(np.mean(np.abs(err))), "rmse": float(np.sqrt(np.mean(err ** 2))),
            "n_nonzero": int(nz.sum()), "mae_nonzero": float(np.mean(np.abs(err[nz]))) if nz.any() else float("nan")}


def summary_table(predicted):
    rows = {m: metrics(predicted["y"], predicted[f"pred_{m}"]) for m in MODELS}
    return pd.DataFrame(rows).T[["n", "mae", "rmse", "n_nonzero", "mae_nonzero"]]


def cluster_bootstrap_mae_diff(predicted, model, baseline, B=BOOTSTRAP_B, seed=SEED):
    """Mean(|model error| - |baseline error|) with a 95% CI from resampling WORKS (negative = model better)."""
    d = (predicted[f"pred_{model}"] - predicted["y"]).abs() - (predicted[f"pred_{baseline}"] - predicted["y"]).abs()
    per_work = d.groupby(predicted["work_key"]).agg(["sum", "count"])
    s, n = per_work["sum"].to_numpy(), per_work["count"].to_numpy()
    rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(s), size=(B, len(s)))
    draws = s[idx].sum(axis=1) / n[idx].sum(axis=1)
    return {"diff": float(s.sum() / n.sum()), "ci_low": float(np.quantile(draws, 0.025)),
            "ci_high": float(np.quantile(draws, 0.975)), "works": int(len(s))}


def select_hyperparameters(train, validation):
    """Choose hyperparameters by VALIDATION MAE only (never touches test origins)."""
    assert_no_leakage(train, validation)
    chosen, scores = {}, {}
    for kind, grid in (("ridge", [{"alpha": a} for a in RIDGE_ALPHAS]), ("rf", RF_GRID)):
        best = None
        for hp in grid:
            model = build_model(kind, **hp).fit(train[FEATURES], train["y"])
            mae = metrics(validation["y"], model.predict(validation[FEATURES]))["mae"]
            scores[(kind, tuple(sorted(hp.items())))] = mae
            if best is None or mae < best[0]:
                best = (mae, hp)
        chosen[kind] = best[1]
    return chosen, scores


def archive_predictions(predicted, path):
    """Write predictions once. An existing file is never overwritten (prediction archive, plan section 5)."""
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} already exists; predictions are archived once and never overwritten")
    path.parent.mkdir(parents=True, exist_ok=True)
    cols = ["work_key", "origin", "target_day", "subject", "list_name", *[f"pred_{m}" for m in MODELS]]
    predicted[cols].to_csv(path, index=False)
    return path


def dev_check(raw_dir):
    """Development check on the days already collected. NOT a result and NOT for choosing anything."""
    ex = make_examples(load_panel(raw_dir))
    if ex.empty:
        print("no forecast examples yet")
        return 1
    print(f"examples: {len(ex)} | origins {min(ex['origin'])} to {max(ex['origin'])}")
    print(ex.groupby("split")["origin"].agg(["count", "min", "max"]).to_string())
    known = ex[ex["split"] == "train"]
    origins = sorted(known["origin"].unique())
    if len(origins) < 4:
        print("fewer than 4 training origins so far; nothing to check yet")
        return 0
    cut = origins[-2]                       # last two training origins act as a pseudo hold-out
    train, hold = known[known["origin"] < cut], known[known["origin"] >= cut]
    pred = all_predictions(train, hold)
    print("\n*** DEVELOPMENT CHECK ONLY: default hyperparameters, tiny hold-out, not a result. "
          "Do NOT tune anything on this. ***")
    print(f"fit on origins {min(train['origin'])}..{max(train['origin'])}, "
          f"hold-out origins {min(hold['origin'])}..{max(hold['origin'])}")
    print(summary_table(pred).round(3).to_string())
    for m in ("previous", "ridge", "rf"):
        r = cluster_bootstrap_mae_diff(pred, m, "zero")
        print(f"MAE({m}) - MAE(zero) = {r['diff']:+.3f}  95% CI [{r['ci_low']:+.3f}, {r['ci_high']:+.3f}]  ({r['works']} works)")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["dev"])
    ap.add_argument("--raw", default="data/raw")
    args = ap.parse_args(argv)
    return dev_check(args.raw)


if __name__ == "__main__":
    sys.exit(main())
