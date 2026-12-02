"""Integration tests against a LOCAL PostgreSQL (docker compose up -d db).

Every test runs in its own throw-away schema that is dropped afterwards, so these tests can never touch
real project data. Skipped automatically when no local database is reachable. All data here is a
SYNTHETIC TEST FIXTURE and is never used for findings.
"""
import csv
import json
import os
import uuid
from pathlib import Path

import psycopg
import pytest

from bilimtrend.cohort import cohort_fingerprint
from bilimtrend.collect import OBS_COLUMNS
from bilimtrend.load import DEFAULT_URL, LoadError, load_all
from bilimtrend.query import run_file

QUERIES = sorted((Path(__file__).resolve().parents[1] / "db" / "queries").glob("*.sql"))
WORKS = [("science", "/works/OL1W"), ("science", "/works/OL2W"), ("history", "/works/OL3W")]


@pytest.fixture
def conn():
    try:
        c = psycopg.connect(os.environ.get("DATABASE_URL", DEFAULT_URL), connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("no local PostgreSQL (start it with: docker compose up -d db)")
    schema = f"t_{uuid.uuid4().hex[:8]}"
    c.execute(f"CREATE SCHEMA {schema}")
    c.execute(f"SET search_path TO {schema}")
    c.commit()
    yield c
    c.rollback()
    c.execute(f"DROP SCHEMA {schema} CASCADE")
    c.commit()
    c.close()


def make_cohort(tmp_path):
    members = [(s, k, "TREND") for s, k in WORKS]
    path = tmp_path / "cohort_frozen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["subject", "work_key", "list_name", "title", "first_publish_year", "want_to_read_at_discovery"])
        for s, k, lst in members:
            w.writerow([s, k, lst, f"Title {k}", 2001, 10])
    fp = cohort_fingerprint(members)
    path.with_suffix(".sha256").write_text(fp + "\n")
    return path, fp


def make_run(raw, fp, day, run_id, trigger, values, fail_summary=False):
    """values: {work_key: want_to_read_count | None (missing)}; writes the files the collector writes."""
    d = Path(raw) / day / run_id
    d.mkdir(parents=True)
    subj = dict((k, s) for s, k in WORKS)
    rows = []
    for k, v in values.items():
        rows.append({c: "" for c in OBS_COLUMNS} | {
            "run_id": run_id, "obs_date": day, "observed_utc": f"{day}T03:20:00.000+00:00", "work_key": k,
            "subject": subj[k], "list_name": "TREND", "status": "missing" if v is None else "valid",
            "reason": "not returned by batch lookup" if v is None else "",
            "want_to_read_count": "" if v is None else v, "source_url": "https://x", "raw_file": "001_batch01_try1.body"})
    with open(d / "observations.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=OBS_COLUMNS)
        w.writeheader()
        w.writerows(rows)
    valid = sum(v is not None for v in values.values())
    counts = {"valid": valid, "missing": len(values) - valid, "quarantine": 0}
    if fail_summary:                    # summary claims one valid work was missing: sums fit, rows disagree
        counts = {"valid": valid - 1, "missing": len(values) - valid + 1, "quarantine": 0}
    (d / "run_summary.json").write_text(json.dumps({
        "run_id": run_id, "obs_date": day, "trigger": trigger, "started_utc": f"{day}T03:20:00.000+00:00",
        "finished_utc": f"{day}T03:20:30.000+00:00", "git_commit": "abc", "python": "3.12.0",
        "cohort_size": len(values), "cohort_fingerprint": fp, "batch_size": 50, "max_attempts": 3,
        "counts": counts, "coverage": round(valid / len(values), 4), "ok": valid > 0}))
    (d / "001_batch01_try1.meta.json").write_text(json.dumps({
        "label": "batch01_try1", "request_url": "https://openlibrary.org/search.json?q=x",
        "utc_timestamp": f"{day}T03:20:01.000+00:00", "http_status": 200, "elapsed_s": 0.3, "error": None, "json_ok": True}))
    (d / "001_batch01_try1.body").write_bytes(b'{"docs": []}')


def count(conn, table):
    return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]


def test_load_is_idempotent_and_verifies_counts(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    make_run(raw, fp, "2026-11-16", "20261116T032000Z", "scheduled", {k: 10 for _, k in WORKS})
    first = load_all(conn, cohort, raw)
    second = load_all(conn, cohort, raw)
    assert len(first["runs_loaded"]) == 1 and len(second["runs_loaded"]) == 0 and len(second["runs_skipped"]) == 1
    assert (count(conn, "collection_runs"), count(conn, "snapshots"), count(conn, "api_requests")) == (1, 3, 1)


def test_missing_is_stored_as_null_never_zero(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    make_run(raw, fp, "2026-11-16", "20261116T032000Z", "scheduled", {"/works/OL1W": 0, "/works/OL2W": None, "/works/OL3W": 4})
    load_all(conn, cohort, raw)
    got = dict(conn.execute("SELECT work_key, want_to_read_count FROM snapshots").fetchall())
    assert got["/works/OL1W"] == 0            # a genuine zero stays zero
    assert got["/works/OL2W"] is None         # missing stays NULL


def test_database_rejects_fake_zero_and_negative_values(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    make_run(tmp_path / "raw", fp, "2026-11-16", "20261116T032000Z", "scheduled", {k: 1 for _, k in WORKS})
    load_all(conn, cohort, tmp_path / "raw")
    base = ("INSERT INTO snapshots (run_id, obs_date, work_key, status, want_to_read_count) "
            "VALUES ('20261116T032000Z','2026-11-16','/works/OL1W',%s,%s)")
    for status, value in (("missing", 0), ("valid", None), ("valid", -1)):
        with pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(base, (status, value))
        conn.rollback()


def test_daily_snapshot_prefers_scheduled_over_an_earlier_manual_run(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    make_run(raw, fp, "2026-11-16", "20261116T010000Z", "manual", {k: 100 for _, k in WORKS})
    make_run(raw, fp, "2026-11-16", "20261116T032000Z", "scheduled", {k: 111 for _, k in WORKS})
    load_all(conn, cohort, raw)
    rows = conn.execute("SELECT trigger, want_to_read_count FROM daily_snapshots WHERE work_key='/works/OL1W'").fetchall()
    assert rows == [("scheduled", 111)]


def test_growth_exists_only_between_consecutive_days(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    for i, (day, v) in enumerate((("2026-11-16", 10), ("2026-11-17", 13), ("2026-11-19", 20))):   # 18th is a gap
        make_run(raw, fp, day, f"2026111{6 + i if i < 2 else 9}T032000Z", "scheduled", {k: v for _, k in WORKS})
    load_all(conn, cohort, raw)
    got = conn.execute("SELECT obs_date::text, growth FROM daily_growth WHERE work_key='/works/OL1W' ORDER BY 1").fetchall()
    assert got == [("2026-11-17", 3)]          # nothing is invented for 18 or 19 Nov


def test_run_with_wrong_cohort_fingerprint_is_rejected_and_nothing_is_stored(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    make_run(tmp_path / "raw", "0" * 64, "2026-11-16", "20261116T032000Z", "scheduled", {k: 1 for _, k in WORKS})
    with pytest.raises(LoadError):
        load_all(conn, cohort, tmp_path / "raw")
    conn.rollback()
    assert count(conn, "collection_runs") == 0 and count(conn, "snapshots") == 0


def test_run_whose_summary_disagrees_with_its_rows_is_rolled_back(conn, tmp_path):
    cohort, fp = make_cohort(tmp_path)
    make_run(tmp_path / "raw", fp, "2026-11-16", "20261116T032000Z", "scheduled", {k: 1 for _, k in WORKS}, fail_summary=True)
    with pytest.raises(LoadError):
        load_all(conn, cohort, tmp_path / "raw")
    conn.rollback()
    assert count(conn, "collection_runs") == 0 and count(conn, "snapshots") == 0


@pytest.mark.parametrize("sql_file", QUERIES, ids=lambda p: p.name)
def test_every_project_query_runs_on_loaded_data(conn, tmp_path, sql_file):
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    for i, (day, v) in enumerate((("2026-11-16", 10), ("2026-11-17", 14), ("2026-11-18", 20))):
        make_run(raw, fp, day, f"2026111{6 + i}T032000Z", "scheduled",
                 {"/works/OL1W": v, "/works/OL2W": None if i == 1 else v, "/works/OL3W": v + i})
    load_all(conn, cohort, raw)
    cols, rows = run_file(conn, sql_file)
    assert cols and isinstance(rows, list)
    if sql_file.name.startswith("04"):          # OL1W grew +4 then +6 = persistent
        persistent = {r[1] for r in rows if r[cols.index("persistent_grower")]}
        assert "/works/OL1W" in persistent
    if sql_file.name.startswith("06"):          # the missing OL2W observation appears in the audit
        assert any(r[2] == "/works/OL2W" for r in rows)


def test_persistent_grower_query_follows_amendment_1_relative_rule(conn, tmp_path):
    """+4,+6 on 10 (100% net) qualifies; +1,+1 on 1000 (0.2% net) and a flat work do not."""
    cohort, fp = make_cohort(tmp_path)
    raw = tmp_path / "raw"
    series = {"/works/OL1W": [10, 14, 20], "/works/OL2W": [1000, 1001, 1002], "/works/OL3W": [50, 50, 50]}
    for i, day in enumerate(("2026-11-16", "2026-11-17", "2026-11-18")):
        make_run(raw, fp, day, f"2026111{6 + i}T032000Z", "scheduled", {k: v[i] for k, v in series.items()})
    load_all(conn, cohort, raw)
    sql = next(p for p in QUERIES if p.name.startswith("04"))
    cols, rows = run_file(conn, sql)
    flag = {r[1]: r[cols.index("persistent_grower")] for r in rows}
    assert flag == {"/works/OL1W": True, "/works/OL2W": False, "/works/OL3W": False}
