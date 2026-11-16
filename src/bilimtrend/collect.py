"""Daily follow-up collection for the FROZEN cohort (analysis plan sections 2 and 3).

    python -m bilimtrend.collect --cohort data/cohort/cohort_frozen.csv --out data/raw --trigger scheduled

Per run it writes, inside data/raw/<UTC date>/<run id>/ (never overwriting anything):
  NNN_batchXX_tryY.body / .meta.json   every request attempt: URL, UTC time, status, raw body
  observations.csv                     one row per cohort work: valid | missing | quarantine
  quarantine.jsonl                     rejected records with reasons and the raw document
  run_summary.json                     coverage, per-batch R3 audit, attempts, code and cohort identity

Rules: a work that is not returned, a failed batch, or an absent/null primary count is MISSING
(blank in the CSV), never zero. A genuine 0 stays 0. Invalid values go to quarantine.
"""
import argparse
import csv
import json
import os
import subprocess
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from bilimtrend.cohort import cohort_fingerprint
from bilimtrend.openlibrary import RunRecorder, utc_now_iso
from bilimtrend.validation import reconcile_ids, validate_work_doc

BATCH_SIZE = 50
MAX_ATTEMPTS = 3
BACKOFF_SECONDS = (5, 15)  # wait before attempt 2 and attempt 3
FIELDS = ("key,title,first_publish_year,want_to_read_count,currently_reading_count,"
          "already_read_count,edition_count")
COUNT_COLS = ("want_to_read_count", "currently_reading_count", "already_read_count", "edition_count")
OBS_COLUMNS = ["run_id", "obs_date", "observed_utc", "work_key", "subject", "list_name",
               "status", "reason", *COUNT_COLS, "first_publish_year", "source_url", "raw_file"]


def load_cohort(path):
    with open(path, newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    need = {"subject", "work_key", "list_name"}
    if not rows or not need <= set(rows[0]):
        raise ValueError(f"cohort file must have columns {sorted(need)} and at least one row")
    keys = [r["work_key"] for r in rows]
    if len(keys) != len(set(keys)):
        raise ValueError("cohort file has duplicate work_key values")
    return rows


def cohort_members(rows):
    return [(r["subject"], r["work_key"], r["list_name"]) for r in rows]


def check_fingerprint(rows, fingerprint_path):
    """Refuse to collect if the cohort file differs from the frozen fingerprint."""
    expected = Path(fingerprint_path).read_text().strip()
    actual = cohort_fingerprint(cohort_members(rows))
    if actual != expected:
        raise ValueError(f"cohort fingerprint mismatch: file gives {actual}, frozen value is {expected}")
    return actual


MIN_COVERAGE_TO_SKIP = 0.95


def already_collected(out_base, day, min_coverage=MIN_COVERAGE_TO_SKIP):
    """True if a run for this UTC day is ok with coverage >= min_coverage (used by backup runs)."""
    for f in sorted((Path(out_base) / day).glob("*/run_summary.json")):
        try:
            summary = json.loads(f.read_text())
        except ValueError:
            continue
        if summary.get("ok") and summary.get("coverage", 0) >= min_coverage:
            return True
    return False


def _git_commit():
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha
    try:
        out = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True,
                             timeout=10, check=True)
        return out.stdout.strip()
    except Exception:
        return None


def fetch_batch(rec, n, keys, sleep=time.sleep):
    """One R3 batch lookup with limited retries; every attempt is saved as evidence."""
    q = "key:(" + " OR ".join(keys) + ")"   # format proven in the 15 Nov feasibility run
    metas = []
    for attempt in range(1, MAX_ATTEMPTS + 1):
        res = rec.get(f"batch{n:02d}_try{attempt}", {"q": q, "fields": FIELDS, "limit": len(keys)})
        metas.append(res["meta"])
        if res["ok"]:
            return res, metas
        if attempt < MAX_ATTEMPTS:
            sleep(BACKOFF_SECONDS[attempt - 1])
    return None, metas


def _raw_file(rec, label):
    found = sorted(Path(rec.run_dir).glob(f"*_{label}.body"))
    return found[0].name if found else ""


def collect(rows, rec, trigger, fingerprint="", sleep=time.sleep):
    started = utc_now_iso()
    obs_date = started[:10]
    run_id = Path(rec.run_dir).name
    keys = [r["work_key"] for r in rows]
    by_key = {r["work_key"]: r for r in rows}
    observations, quarantined, batches = [], [], []

    def add(key, status, reason, values=None, observed="", url="", raw=""):
        values = values or {}
        row = {"run_id": run_id, "obs_date": obs_date, "observed_utc": observed,
               "work_key": key, "subject": by_key[key]["subject"], "list_name": by_key[key]["list_name"],
               "status": status, "reason": reason, "source_url": url, "raw_file": raw}
        for col in (*COUNT_COLS, "first_publish_year"):
            v = values.get(col)
            row[col] = "" if v is None else v      # None stays blank: missing is never zero
        observations.append(row)

    for n, start in enumerate(range(0, len(keys), BATCH_SIZE), start=1):
        batch_keys = keys[start:start + BATCH_SIZE]
        res, metas = fetch_batch(rec, n, batch_keys, sleep)
        info = {"batch": n, "requested": len(batch_keys), "attempts": len(metas), "ok": res is not None}
        if res is None:
            info["last_error"] = {k: metas[-1].get(k) for k in ("http_status", "error")}
            for k in batch_keys:
                add(k, "missing", "batch failed after retries")
            batches.append(info)
            continue

        meta = res["meta"]
        raw = _raw_file(rec, meta["label"])
        parsed = res["parsed"] if isinstance(res["parsed"], dict) else {}
        docs = parsed.get("docs", []) if isinstance(parsed.get("docs", []), list) else []
        audit = reconcile_ids(batch_keys, [d.get("key") for d in docs if isinstance(d, dict)])
        info["audit"] = audit
        batches.append(info)

        first = {}
        for d in docs:
            if isinstance(d, dict):
                first.setdefault(d.get("key"), d)       # duplicates: first one wins, audit reports them
        for k in batch_keys:
            doc = first.get(k)
            common = dict(observed=meta["utc_timestamp"], url=meta["request_url"], raw=raw)
            if doc is None:
                add(k, "missing", "not returned by batch lookup", **common)
                continue
            v = validate_work_doc(doc)
            if v["status"] == "quarantine":
                reason = "; ".join(v["issues"])
                quarantined.append({"run_id": run_id, "work_key": k, "reasons": v["issues"], "document": doc})
                add(k, "quarantine", reason, v, **common)
            elif v["want_to_read_count"] is None:
                add(k, "missing", "want_to_read_count absent or null", v, **common)
            else:
                add(k, "valid", "", v, **common)

    run_dir = Path(rec.run_dir)
    with open(run_dir / "observations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OBS_COLUMNS)
        w.writeheader()
        w.writerows(observations)
    with open(run_dir / "quarantine.jsonl", "w", encoding="utf-8") as f:
        for item in quarantined:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")

    counts = Counter(o["status"] for o in observations)
    valid_by_subject = Counter(o["subject"] for o in observations if o["status"] == "valid")
    summary = {
        "run_id": run_id, "obs_date": obs_date, "trigger": trigger,
        "started_utc": started, "finished_utc": utc_now_iso(),
        "git_commit": _git_commit(), "python": sys.version.split()[0],
        "cohort_size": len(rows), "cohort_fingerprint": fingerprint,
        "batch_size": BATCH_SIZE, "max_attempts": MAX_ATTEMPTS,
        "counts": {s: counts.get(s, 0) for s in ("valid", "missing", "quarantine")},
        "valid_by_subject": dict(valid_by_subject),
        "coverage": round(counts.get("valid", 0) / len(rows), 4),
        "batches": batches, "ok": counts.get("valid", 0) > 0,
    }
    (run_dir / "run_summary.json").write_text(json.dumps(summary, indent=2))
    return summary


def main(argv=None, today=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cohort", required=True)
    ap.add_argument("--out", default="data/raw")
    ap.add_argument("--trigger", choices=["scheduled", "manual"], default="manual")
    ap.add_argument("--fingerprint", default=None, help="default: <cohort file>.sha256 next to the cohort")
    ap.add_argument("--skip-if-collected", action="store_true",
                    help="do nothing if this UTC day already has a successful run (backup schedules)")
    ap.add_argument("--window-end", default=None, metavar="YYYY-MM-DD",
                    help="last UTC day to collect; later runs do nothing (approved window ends 2026-12-07)")
    args = ap.parse_args(argv)

    day = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if args.window_end and day > args.window_end:
        print(f"outside the approved collection window: {day} is after {args.window_end}; nothing collected")
        return 0
    rows = load_cohort(args.cohort)
    fp = check_fingerprint(rows, args.fingerprint or Path(args.cohort).with_suffix(".sha256"))
    if args.skip_if_collected and already_collected(args.out, day):
        print(f"skip: a successful run for {day} already exists")
        return 0
    rec = RunRecorder(Path(args.out) / day)
    s = collect(rows, rec, args.trigger, fingerprint=fp)
    c = s["counts"]
    print(f"run {s['run_id']} ({args.trigger}): valid {c['valid']}/{s['cohort_size']} "
          f"({s['coverage']:.1%}), missing {c['missing']}, quarantine {c['quarantine']}; "
          f"batches ok {sum(b['ok'] for b in s['batches'])}/{len(s['batches'])}")
    return 0 if s["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
