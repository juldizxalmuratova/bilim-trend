"""Pure-logic tests for bilimtrend.load (no database needed)."""
import json
import pytest

from bilimtrend.load import discover_runs, parse_int, request_rows, snapshot_row

OBS = {"run_id": "20261116T035534Z", "obs_date": "2026-11-16", "observed_utc": "2026-11-16T03:55:35.000+00:00",
       "work_key": "/works/OL1W", "subject": "science", "list_name": "TREND", "status": "valid", "reason": "",
       "want_to_read_count": "10", "currently_reading_count": "2", "already_read_count": "5",
       "edition_count": "7", "first_publish_year": "2001", "source_url": "https://x", "raw_file": "001_batch01_try1.body"}


def test_parse_int_keeps_blank_as_missing_and_zero_as_zero():
    assert parse_int("") is None and parse_int(None) is None and parse_int("  ") is None
    assert parse_int("0") == 0 and parse_int("42") == 42


def test_parse_int_rejects_garbage_instead_of_guessing():
    for bad in ("abc", "1.5", "12x", "None"):
        with pytest.raises(ValueError):
            parse_int(bad)


def test_missing_row_keeps_null_counts_not_zero():
    row = snapshot_row({**OBS, "status": "missing", "reason": "not returned by batch lookup",
                        "want_to_read_count": "", "currently_reading_count": "", "already_read_count": "",
                        "edition_count": "", "first_publish_year": ""})
    assert row[6:10] == (None, None, None, None)


def test_quarantined_row_stores_no_counts_so_invalid_values_cannot_enter_the_table():
    row = snapshot_row({**OBS, "status": "quarantine", "reason": "negative count", "want_to_read_count": "-5"})
    assert row[6:10] == (None, None, None, None)


def test_valid_row_parses_counts_and_timestamp():
    row = snapshot_row(OBS)
    assert row[3] == "valid" and row[6] == 10 and row[9] == 7 and row[5].year == 2026


def test_unknown_status_is_rejected():
    with pytest.raises(ValueError):
        snapshot_row({**OBS, "status": "ok"})


def test_discover_runs_finds_only_complete_runs_oldest_first(tmp_path):
    for day, run in (("2026-11-17", "20261117T031700Z"), ("2026-11-16", "20261116T035534Z")):
        d = tmp_path / day / run
        d.mkdir(parents=True)
        (d / "run_summary.json").write_text("{}")
    (tmp_path / "2026-11-16" / "20261116T000000Z").mkdir()          # no summary: ignored
    assert [p.name for p in discover_runs(tmp_path)] == ["20261116T035534Z", "20261117T031700Z"]


def test_request_rows_hash_the_saved_body_and_tolerate_a_missing_body(tmp_path):
    meta = {"label": "batch01_try1", "request_url": "https://openlibrary.org/search.json?q=x",
            "utc_timestamp": "2026-11-16T03:55:34.981+00:00", "http_status": 200, "elapsed_s": 0.4,
            "error": None, "json_ok": True}
    (tmp_path / "001_batch01_try1.meta.json").write_text(json.dumps(meta))
    (tmp_path / "001_batch01_try1.body").write_bytes(b'{"docs": []}')
    (tmp_path / "002_batch02_try1.meta.json").write_text(json.dumps({**meta, "label": "batch02_try1"}))
    rows = request_rows(tmp_path, "20261116T035534Z")
    assert rows[0][1] == 1 and rows[0][10] == 12 and len(rows[0][11]) == 64
    assert rows[1][1] == 2 and rows[1][10] is None and rows[1][11] is None
