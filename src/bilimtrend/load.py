"""Load the raw collection files into PostgreSQL (idempotent, auditable).

    python -m bilimtrend.load --cohort data/cohort/cohort_frozen.csv --raw data/raw

Reads what bilimtrend.collect wrote: <raw>/<UTC date>/<run id>/{run_summary.json, observations.csv,
quarantine.jsonl, NNN_<label>.meta.json, NNN_<label>.body}. The raw files stay the source of truth;
the database can always be rebuilt from them.

Safety rules
  * cohort file must match its frozen .sha256 (same check the collector makes);
  * a run whose run_id is already loaded is skipped, so re-running never duplicates data;
  * each run loads in ONE transaction and is verified against its own run_summary.json
    (row counts and status counts); any mismatch rolls that run back and stops;
  * a blank count stays NULL (never 0); quarantined rows keep their counts NULL here and the
    original document is kept in quarantine_records.
"""
import argparse
import csv
import hashlib
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

import psycopg

from bilimtrend.collect import check_fingerprint, load_cohort

DEFAULT_URL = "postgresql://bilimtrend:bilimtrend@localhost:5432/bilimtrend"   # local docker only
SCHEMA_FILE = Path(__file__).resolve().parents[2] / "db" / "schema.sql"
COUNT_COLS = ("want_to_read_count", "currently_reading_count", "already_read_count", "edition_count")
REQ_STEM_RE = re.compile(r"^(\d+)_")


class LoadError(Exception):
    pass


def parse_int(text):
    """'' -> None (missing, never zero). Digits (with optional leading minus) -> int. Else ValueError."""
    if text is None:
        return None
    text = str(text).strip()
    if text == "":
        return None
    if not re.fullmatch(r"-?\d+", text):
        raise ValueError(f"not an integer: {text!r}")
    return int(text)


def parse_ts(text):
    text = (text or "").strip()
    return datetime.fromisoformat(text) if text else None


def snapshot_row(obs):
    """Build the snapshots insert tuple from one observations.csv row (a dict)."""
    status = obs["status"]
    if status not in ("valid", "missing", "quarantine"):
        raise ValueError(f"unknown status {status!r} for {obs.get('work_key')}")
    counts = [parse_int(obs[c]) for c in COUNT_COLS]
    if status == "quarantine":          # raw value is kept in quarantine_records.document
        counts = [None] * len(COUNT_COLS)
    return (obs["run_id"], obs["obs_date"], obs["work_key"], status, obs["reason"] or None,
            parse_ts(obs["observed_utc"]), *counts, parse_int(obs["first_publish_year"]),
            obs["source_url"] or None, obs["raw_file"] or None)


def discover_runs(raw_dir):
    """Run directories (those with run_summary.json), oldest first."""
    runs = [p.parent for p in Path(raw_dir).glob("*/*/run_summary.json")]
    return sorted(runs, key=lambda p: (p.parent.name, p.name))


def request_rows(run_dir, run_id):
    rows = []
    for meta_path in sorted(Path(run_dir).glob("*.meta.json")):
        m = REQ_STEM_RE.match(meta_path.name)
        if not m:
            continue
        meta = json.loads(meta_path.read_text())
        body_path = meta_path.with_name(meta_path.name.replace(".meta.json", ".body"))
        body = body_path.read_bytes() if body_path.exists() else None
        rows.append((run_id, int(m.group(1)), meta["label"], meta["request_url"],
                     parse_ts(meta["utc_timestamp"]), meta.get("http_status"), meta.get("elapsed_s"),
                     meta.get("error"), bool(meta.get("json_ok")), body_path.name,
                     None if body is None else len(body),
                     None if body is None else hashlib.sha256(body).hexdigest()))
    return rows


def apply_schema(conn):
    conn.execute(SCHEMA_FILE.read_text())
    conn.commit()


def load_cohort_works(conn, cohort_csv, fingerprint):
    rows = load_cohort(cohort_csv)
    data = [(r["work_key"], r["subject"], r["list_name"], r.get("title", ""),
             parse_int(r.get("first_publish_year")), parse_int(r.get("want_to_read_at_discovery")),
             fingerprint) for r in rows]
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO cohort_works (work_key, subject, list_name, title, first_publish_year,"
            " want_to_read_at_discovery, cohort_fingerprint) VALUES (%s,%s,%s,%s,%s,%s,%s)"
            " ON CONFLICT (work_key) DO NOTHING", data)
    conn.commit()
    return len(data)


def load_run(conn, run_dir, fingerprint):
    """Load one run in a single transaction; returns a small report or None if already loaded."""
    run_dir = Path(run_dir)
    summary = json.loads((run_dir / "run_summary.json").read_text())
    run_id = summary["run_id"]
    if summary["cohort_fingerprint"] != fingerprint:
        raise LoadError(f"{run_id}: run used cohort {summary['cohort_fingerprint']}, expected {fingerprint}")
    with conn.transaction():
        if conn.execute("SELECT 1 FROM collection_runs WHERE run_id = %s", (run_id,)).fetchone():
            return None
        c = summary["counts"]
        conn.execute(
            "INSERT INTO collection_runs (run_id, obs_date, trigger, started_utc, finished_utc, git_commit,"
            " python_version, cohort_fingerprint, cohort_size, batch_size, max_attempts, valid_count,"
            " missing_count, quarantine_count, coverage, ok, source_dir)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (run_id, summary["obs_date"], summary["trigger"], parse_ts(summary["started_utc"]),
             parse_ts(summary["finished_utc"]), summary.get("git_commit"), summary.get("python"),
             summary["cohort_fingerprint"], summary["cohort_size"], summary["batch_size"],
             summary["max_attempts"], c["valid"], c["missing"], c["quarantine"], summary["coverage"],
             summary["ok"], run_dir.as_posix()))
        with open(run_dir / "observations.csv", newline="", encoding="utf-8") as f:
            snaps = [snapshot_row(r) for r in csv.DictReader(f)]
        reqs = request_rows(run_dir, run_id)
        quarantine = []
        q_path = run_dir / "quarantine.jsonl"
        if q_path.exists():
            for line in q_path.read_text(encoding="utf-8").splitlines():
                if line.strip():
                    q = json.loads(line)
                    quarantine.append((q["run_id"], q["work_key"], json.dumps(q["reasons"]),
                                       json.dumps(q["document"], ensure_ascii=False)))
        with conn.cursor() as cur:
            cur.executemany("INSERT INTO api_requests VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)", reqs)
            cur.executemany(
                "INSERT INTO snapshots (run_id, obs_date, work_key, status, reason, observed_utc,"
                " want_to_read_count, currently_reading_count, already_read_count, edition_count,"
                " first_publish_year, source_url, raw_file) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                snaps)
            cur.executemany("INSERT INTO quarantine_records (run_id, work_key, reasons, document)"
                            " VALUES (%s,%s,%s::jsonb,%s::jsonb)", quarantine)
        # integrity check against the collector's own summary
        got = dict(conn.execute("SELECT status, count(*) FROM snapshots WHERE run_id = %s GROUP BY status",
                                (run_id,)).fetchall())
        for status in ("valid", "missing", "quarantine"):
            if got.get(status, 0) != c[status]:
                raise LoadError(f"{run_id}: {status} rows {got.get(status, 0)} != summary {c[status]}")
        if sum(got.values()) != summary["cohort_size"]:
            raise LoadError(f"{run_id}: {sum(got.values())} snapshot rows != cohort size {summary['cohort_size']}")
    return {"run_id": run_id, "snapshots": len(snaps), "requests": len(reqs), "quarantined": len(quarantine)}


def load_all(conn, cohort_csv, raw_dir):
    rows = load_cohort(cohort_csv)
    fingerprint = check_fingerprint(rows, Path(cohort_csv).with_suffix(".sha256"))
    apply_schema(conn)
    works = load_cohort_works(conn, cohort_csv, fingerprint)
    loaded, skipped = [], []
    for run_dir in discover_runs(raw_dir):
        report = load_run(conn, run_dir, fingerprint)
        (skipped if report is None else loaded).append(report or run_dir.name)
    return {"cohort_works": works, "runs_loaded": loaded, "runs_skipped": skipped}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--cohort", default="data/cohort/cohort_frozen.csv")
    ap.add_argument("--raw", default="data/raw")
    ap.add_argument("--database-url", default=os.environ.get("DATABASE_URL", DEFAULT_URL))
    args = ap.parse_args(argv)
    with psycopg.connect(args.database_url) as conn:
        rep = load_all(conn, args.cohort, args.raw)
    print(f"cohort works in database: {rep['cohort_works']}")
    for r in rep["runs_loaded"]:
        print(f"loaded run {r['run_id']}: {r['snapshots']} snapshots, {r['requests']} requests, "
              f"{r['quarantined']} quarantined")
    print(f"already loaded (skipped): {len(rep['runs_skipped'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
