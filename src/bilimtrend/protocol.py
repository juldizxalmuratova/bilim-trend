"""The frozen forecasting protocol (docs/analysis_plan.md section 5), as three guarded commands.

    python -m bilimtrend.protocol select-freeze     after the 3 Dec snapshot: choose hyperparameters on
                                                    VALIDATION origins, refit once on train+validation,
                                                    save the model + a provenance manifest (hash, windows, data)
    python -m bilimtrend.protocol predict --origin 2026-12-03
                                                    archive predictions for ONE test origin, built from
                                                    features only, BEFORE its outcome exists
    python -m bilimtrend.protocol evaluate          after the 7 Dec snapshot: evaluate the archived
                                                    predictions against the realised outcomes, once

Every command refuses to overwrite its output. `--rehearsal` runs the same code on earlier, already-known
days with shifted windows and writes to rehearsal/ (never commit that folder); it exists only to practise.

Guards that protect the integrity of the test:
  * select-freeze refuses until the last validation outcome has arrived, and refuses if any day after it
    is already in data/raw (test outcomes would be visible) unless --allow-late, which is recorded;
  * predict refuses if the origin's outcome day is already in data/raw (a prediction made after the
    outcome cannot be archived honestly) and if the model file does not match its recorded SHA-256;
  * evaluate refuses unless every test origin has an archived prediction file and its outcome has arrived.
"""
import argparse
import hashlib
import json
import platform
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn

from bilimtrend.collect import _git_commit
from bilimtrend.forecast import (MODELS, archive_predictions, cluster_bootstrap_mae_diff, select_hyperparameters,
                                 build_model, summary_table)
from bilimtrend.panel import (FEATURES, TEST_FIRST, TEST_LAST, TRAIN_FIRST, TRAIN_LAST, VAL_FIRST, VAL_LAST,
                              load_panel, make_examples, make_features)

REAL_WINDOWS = {"train_first": TRAIN_FIRST, "train_last": TRAIN_LAST, "val_first": VAL_FIRST, "val_last": VAL_LAST,
                "test_first": TEST_FIRST, "test_last": TEST_LAST}


class ProtocolError(Exception):
    pass


def _sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _days(panel):
    return sorted(set(panel["day"]))


def select_and_freeze(raw_dir, out_dir, windows=None, allow_late=False, rehearsal=False, cohort_sha="data/cohort/cohort_frozen.sha256"):
    w = windows or REAL_WINDOWS
    out_dir = Path(out_dir)
    if (out_dir / "model.joblib").exists():
        raise ProtocolError(f"{out_dir}/model.joblib already exists; the model is frozen once and never replaced")
    panel = load_panel(raw_dir)
    days = _days(panel)
    need = w["val_last"] + timedelta(1)
    if need not in days:
        raise ProtocolError(f"the last validation outcome ({need}) has not arrived yet; latest snapshot is "
                            f"{days[-1] if days else 'none'}. Freeze only after the {need} snapshot.")
    later = [d for d in days if d > need]
    if later and not allow_late and not rehearsal:
        raise ProtocolError(f"data already contains {later[0]} (test outcomes are visible). Freezing now is not "
                            "the planned procedure. If the freeze was genuinely late, rerun with --allow-late; "
                            "the manifest will record it and you must explain it in the report.")
    ex = make_examples(panel)
    ex = ex[ex["origin"] <= w["val_last"]]                      # nothing later than validation is ever touched
    train = ex[(ex["origin"] >= w["train_first"]) & (ex["origin"] <= w["train_last"])]
    val = ex[(ex["origin"] >= w["val_first"]) & (ex["origin"] <= w["val_last"])]
    if train.empty or val.empty:
        raise ProtocolError(f"empty split: train rows {len(train)}, validation rows {len(val)}")
    chosen, scores = select_hyperparameters(train, val)
    fit = pd.concat([train, val])                               # every outcome here arrived by `need`
    models = {k: build_model(k, **chosen[k]).fit(fit[FEATURES], fit["y"]) for k in ("ridge", "rf")}
    out_dir.mkdir(parents=True, exist_ok=True)
    joblib.dump(models, out_dir / "model.joblib")
    manifest = {
        "created_utc": _now(), "rehearsal": rehearsal, "late_freeze": bool(later), "git_commit": _git_commit(),
        "model_file": "model.joblib", "model_sha256": _sha256(out_dir / "model.joblib"),
        "windows": {k: v.isoformat() for k, v in w.items()}, "latest_snapshot_day": days[-1].isoformat(),
        "rows": {"train": int(len(train)), "validation": int(len(val)), "final_fit": int(len(fit))},
        "hyperparameters": chosen,
        "validation_mae_by_candidate": {f"{k[0]} {dict(k[1])}": round(v, 6) for k, v in scores.items()},
        "features": FEATURES,
        "cohort_fingerprint": Path(cohort_sha).read_text().strip() if Path(cohort_sha).exists() else None,
        "versions": {"python": platform.python_version(), "scikit-learn": sklearn.__version__,
                     "pandas": pd.__version__, "numpy": np.__version__}}
    (out_dir / "freeze_manifest.json").write_text(json.dumps(manifest, indent=2))
    return manifest


def predict_origin(raw_dir, model_dir, origin, out_dir, rehearsal=False):
    model_dir, out_dir = Path(model_dir), Path(out_dir)
    manifest = json.loads((model_dir / "freeze_manifest.json").read_text())
    if _sha256(model_dir / manifest["model_file"]) != manifest["model_sha256"]:
        raise ProtocolError("model file does not match the SHA-256 recorded at freeze time; refusing to predict")
    panel = load_panel(raw_dir)
    days = set(_days(panel))
    val_last = date.fromisoformat(manifest["windows"]["val_last"])
    if origin <= val_last:
        raise ProtocolError(f"{origin} is not a test origin (validation ended {val_last})")
    if origin not in days:
        raise ProtocolError(f"no snapshot for origin day {origin} yet")
    outcome_day = origin + timedelta(1)
    if outcome_day in days and not rehearsal:
        raise ProtocolError(f"the outcome day {outcome_day} is already in data/raw: a prediction made now could not "
                            "be archived honestly. Record the missed prediction in docs/decision_log.md.")
    feats = make_features(panel, origin)
    if feats.empty:
        raise ProtocolError(f"no work has valid snapshots on all lookback days for origin {origin}")
    models = joblib.load(model_dir / manifest["model_file"])
    pred = feats.copy()
    pred["pred_zero"] = 0.0
    pred["pred_previous"] = pred["g0"]
    for kind in ("ridge", "rf"):
        pred[f"pred_{kind}"] = models[kind].predict(pred[FEATURES])
    return archive_predictions(pred, Path(out_dir) / f"pred_{origin.isoformat()}.csv"), len(pred)


def realised_outcomes(panel):
    """Realised one-day change per (work, origin) where both days are valid and consecutive."""
    wide = panel.pivot(index="work_key", columns="day", values="count")
    rows = []
    for t in wide.columns:
        nxt = t + timedelta(1)
        if nxt in wide.columns:
            d = (wide[nxt] - wide[t]).dropna()
            rows.append(pd.DataFrame({"work_key": d.index, "origin": t, "y": d.to_numpy()}))
    return pd.concat(rows, ignore_index=True) if rows else pd.DataFrame(columns=["work_key", "origin", "y"])


def evaluate_test(raw_dir, pred_dir, out_dir, origins):
    out_dir = Path(out_dir)
    if (out_dir / "test_evaluation.json").exists():
        raise ProtocolError(f"{out_dir}/test_evaluation.json already exists; the test is evaluated once")
    missing = [o for o in origins if not (Path(pred_dir) / f"pred_{o.isoformat()}.csv").exists()]
    if missing:
        raise ProtocolError(f"missing archived prediction files for origins: {[m.isoformat() for m in missing]}")
    panel = load_panel(raw_dir)
    have = set(_days(panel))
    late = [o + timedelta(1) for o in origins if o + timedelta(1) not in have]
    if late:
        raise ProtocolError(f"outcome days not collected yet: {[d.isoformat() for d in late]}")
    preds = pd.concat([pd.read_csv(Path(pred_dir) / f"pred_{o.isoformat()}.csv", parse_dates=["origin"])
                       for o in origins], ignore_index=True)
    preds["origin"] = preds["origin"].dt.date
    joined = preds.merge(realised_outcomes(panel), on=["work_key", "origin"], how="inner")
    if joined.empty:
        raise ProtocolError("no archived prediction could be matched to a realised outcome")
    table = summary_table(joined)
    comparisons = {}
    for m in ("ridge", "rf", "previous"):
        for base in ("zero",) if m == "previous" else ("zero", "previous"):
            comparisons[f"{m}_vs_{base}"] = cluster_bootstrap_mae_diff(joined, m, base)
    by_subject = {s: summary_table(g).round(4).to_dict("index") for s, g in joined.groupby("subject")}
    result = {"created_utc": _now(), "origins": [o.isoformat() for o in origins],
              "archived_rows": int(len(preds)), "evaluated_rows": int(len(joined)),
              "dropped_for_missing_outcome": int(len(preds) - len(joined)),
              "metrics": table.round(4).to_dict("index"),
              "mae_difference_vs_baseline": {k: {a: round(b, 4) for a, b in v.items()} for k, v in comparisons.items()},
              "by_subject": by_subject, "git_commit": _git_commit()}
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "test_evaluation.json").write_text(json.dumps(result, indent=2))
    table.round(4).to_csv(out_dir / "test_metrics.csv")
    return result, table


def _date(text):
    return date.fromisoformat(text)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("command", choices=["select-freeze", "predict", "evaluate"])
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--rehearsal", action="store_true", help="practise on earlier days; writes under rehearsal/")
    ap.add_argument("--allow-late", action="store_true")
    ap.add_argument("--origin", type=_date, help="predict: the test origin day (YYYY-MM-DD)")
    ap.add_argument("--origins", type=_date, nargs="+", help="evaluate: origins (default: the four test origins)")
    for k in REAL_WINDOWS:
        ap.add_argument(f"--{k.replace('_', '-')}", type=_date, help="rehearsal window override")
    a = ap.parse_args(argv)

    base = Path("rehearsal") if a.rehearsal else Path(".")
    model_dir, pred_dir, res_dir = base / "models" / "model_freeze", base / "predictions", base / "results"
    windows = dict(REAL_WINDOWS)
    windows.update({k: getattr(a, k) for k in REAL_WINDOWS if getattr(a, k)})
    try:
        if a.command == "select-freeze":
            m = select_and_freeze(a.raw, model_dir, windows, a.allow_late, a.rehearsal)
            print(f"FROZEN ({'REHEARSAL' if a.rehearsal else 'real'}): {m['hyperparameters']}")
            print(f"rows train/validation/final-fit: {m['rows']}  model sha256 {m['model_sha256'][:16]}...")
            print(f"wrote {model_dir}/model.joblib and freeze_manifest.json  <- commit these (tag model-freeze)")
        elif a.command == "predict":
            if not a.origin:
                ap.error("predict needs --origin YYYY-MM-DD")
            path, n = predict_origin(a.raw, model_dir, a.origin, pred_dir, a.rehearsal)
            print(f"archived {n} predictions to {path}  <- commit and push BEFORE the next snapshot is collected")
        else:
            origins = a.origins or [windows["test_first"] + timedelta(i)
                                    for i in range((windows["test_last"] - windows["test_first"]).days + 1)]
            result, table = evaluate_test(a.raw, pred_dir, res_dir, origins)
            print(table.round(3).to_string())
            for k, v in result["mae_difference_vs_baseline"].items():
                print(f"MAE diff {k}: {v['diff']:+.3f}  95% CI [{v['ci_low']:+.3f}, {v['ci_high']:+.3f}]")
            print(f"evaluated rows {result['evaluated_rows']} of {result['archived_rows']} archived")
    except ProtocolError as exc:
        print(f"REFUSED: {exc}")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
