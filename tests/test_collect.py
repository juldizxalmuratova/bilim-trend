"""Tests for the daily collector. A fake recorder replaces the network (no live API calls)."""
import csv
import json
import re

import pytest

from bilimtrend import collect as col
from bilimtrend.cohort import cohort_fingerprint

SUBJECTS = ["science", "technology", "history", "literature"]


def make_rows(n):
    return [{"subject": SUBJECTS[i % 4], "work_key": f"/works/OL{i + 1}W",
             "list_name": "TREND" if i % 3 else "RECENTWANT"} for i in range(n)]


def good_doc(key, wtr=10):
    return {"key": key, "title": f"Title {key}", "first_publish_year": 2021,
            "want_to_read_count": wtr, "currently_reading_count": 1,
            "already_read_count": 2, "edition_count": 3}


def keys_in(params):
    return re.findall(r"/works/OL\d+W", params["q"])


class FakeRecorder:
    """Mimics RunRecorder: saves a .body and .meta.json per attempt and never raises."""
    def __init__(self, tmp_path, responder):
        self.run_dir = tmp_path / "20261116T030000Z"
        self.run_dir.mkdir()
        self.counter, self.calls, self.responder = 0, [], responder

    def get(self, label, params, url=None):
        self.counter += 1
        self.calls.append((label, params))
        status, payload = self.responder(label, params)
        stem = f"{self.counter:03d}_{label}"
        meta = {"label": label, "request_url": f"https://fake.test/search.json?label={label}",
                "utc_timestamp": "2026-11-16T03:00:00.000+00:00", "http_status": status,
                "error": None if payload is not None else "ConnectionError: boom",
                "json_ok": payload is not None}
        (self.run_dir / f"{stem}.body").write_bytes(json.dumps(payload).encode() if payload is not None else b"")
        (self.run_dir / f"{stem}.meta.json").write_text(json.dumps(meta))
        return {"meta": meta, "parsed": payload, "ok": status == 200 and payload is not None}


def ok_responder(label, params):
    return 200, {"numFound": 0, "docs": [good_doc(k) for k in keys_in(params)]}


def read_obs(rec):
    with open(rec.run_dir / "observations.csv", newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def run(tmp_path, rows, responder, sleeps=None):
    rec = FakeRecorder(tmp_path, responder)
    s = col.collect(rows, rec, "manual", fingerprint="fp", sleep=(sleeps.append if sleeps is not None else (lambda s: None)))
    return rec, s


def test_120_works_are_requested_in_batches_of_50_50_20(tmp_path):
    rec, s = run(tmp_path, make_rows(120), ok_responder)
    assert [len(keys_in(p)) for _, p in rec.calls] == [50, 50, 20]
    assert s["counts"]["valid"] == 120 and s["coverage"] == 1.0 and s["ok"] is True


def test_genuine_zero_is_kept_as_zero_not_blank(tmp_path):
    rows = make_rows(3)
    def responder(label, params):
        return 200, {"docs": [good_doc(k, wtr=0 if k.endswith("OL2W") else 5) for k in keys_in(params)]}
    rec, _ = run(tmp_path, rows, responder)
    obs = {o["work_key"]: o for o in read_obs(rec)}
    assert obs["/works/OL2W"]["status"] == "valid" and obs["/works/OL2W"]["want_to_read_count"] == "0"


def test_work_not_returned_is_missing_and_blank_never_zero(tmp_path):
    def responder(label, params):
        return 200, {"docs": [good_doc(k) for k in keys_in(params) if not k.endswith("OL2W")]}
    rec, s = run(tmp_path, make_rows(3), responder)
    o = {x["work_key"]: x for x in read_obs(rec)}["/works/OL2W"]
    assert o["status"] == "missing" and o["want_to_read_count"] == ""
    assert s["batches"][0]["audit"]["missing"] == ["/works/OL2W"]


def test_absent_primary_count_is_missing_not_zero(tmp_path):
    def responder(label, params):
        docs = [good_doc(k) for k in keys_in(params)]
        del docs[0]["want_to_read_count"]
        return 200, {"docs": docs}
    rec, s = run(tmp_path, make_rows(2), responder)
    first = read_obs(rec)[0]
    assert first["status"] == "missing" and first["want_to_read_count"] == ""
    assert s["counts"] == {"valid": 1, "missing": 1, "quarantine": 0}


def test_negative_count_is_quarantined_with_reason(tmp_path):
    def responder(label, params):
        docs = [good_doc(k) for k in keys_in(params)]
        docs[0]["want_to_read_count"] = -4
        return 200, {"docs": docs}
    rec, s = run(tmp_path, make_rows(2), responder)
    first = read_obs(rec)[0]
    assert first["status"] == "quarantine" and "negative" in first["reason"] and first["want_to_read_count"] == ""
    lines = (rec.run_dir / "quarantine.jsonl").read_text().strip().splitlines()
    assert len(lines) == 1 and json.loads(lines[0])["work_key"] == "/works/OL1W"


def test_unexpected_and_duplicate_returned_ids_are_reported(tmp_path):
    def responder(label, params):
        keys = keys_in(params)
        return 200, {"docs": [good_doc(k) for k in keys] + [good_doc(keys[0]), good_doc("/works/OL999W")]}
    _, s = run(tmp_path, make_rows(2), responder)
    audit = s["batches"][0]["audit"]
    assert audit["ok"] is False and audit["unexpected"] == ["/works/OL999W"] and audit["duplicates"] == ["/works/OL1W"]
    assert s["counts"]["valid"] == 2          # extra and duplicate docs never create or change rows


def test_failed_attempt_is_retried_and_every_attempt_is_kept(tmp_path):
    state = {"n": 0}
    def responder(label, params):
        state["n"] += 1
        return (200, {"docs": [good_doc(k) for k in keys_in(params)]}) if state["n"] > 1 else (None, None)
    sleeps = []
    rec, s = run(tmp_path, make_rows(2), responder, sleeps)
    assert s["batches"][0]["attempts"] == 2 and s["counts"]["valid"] == 2 and sleeps == [5]
    assert len(list(rec.run_dir.glob("*_batch01_try*.body"))) == 2


def test_batch_failing_every_attempt_still_writes_all_outputs(tmp_path):
    sleeps = []
    rec, s = run(tmp_path, make_rows(2), lambda label, params: (503, None), sleeps)
    assert s["ok"] is False and s["counts"] == {"valid": 0, "missing": 2, "quarantine": 0}
    assert sleeps == [5, 15] and len(rec.calls) == col.MAX_ATTEMPTS
    assert (rec.run_dir / "run_summary.json").exists() and (rec.run_dir / "observations.csv").exists()
    assert {o["want_to_read_count"] for o in read_obs(rec)} == {""}


def _write_cohort(tmp_path, rows):
    path = tmp_path / "cohort_frozen.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["subject", "work_key", "list_name"])
        w.writeheader()
        w.writerows(rows)
    path.with_suffix(".sha256").write_text(cohort_fingerprint(col.cohort_members(rows)) + "\n")
    return path


def test_cohort_fingerprint_must_match_the_frozen_value(tmp_path):
    rows = make_rows(4)
    path = _write_cohort(tmp_path, rows)
    assert col.check_fingerprint(col.load_cohort(path), path.with_suffix(".sha256")) == cohort_fingerprint(col.cohort_members(rows))
    tampered = rows[:-1] + [{"subject": "science", "work_key": "/works/OL777W", "list_name": "TREND"}]
    with pytest.raises(ValueError, match="fingerprint mismatch"):
        col.check_fingerprint(tampered, path.with_suffix(".sha256"))


def test_cohort_file_with_duplicate_keys_or_bad_header_is_rejected(tmp_path):
    dup = make_rows(2) + [dict(make_rows(1)[0])]
    with pytest.raises(ValueError, match="duplicate"):
        col.load_cohort(_write_cohort(tmp_path, dup))
    bad = tmp_path / "bad.csv"
    bad.write_text("key,name\n/works/OL1W,x\n")
    with pytest.raises(ValueError, match="columns"):
        col.load_cohort(bad)


def test_run_summary_records_identity_and_per_subject_coverage(tmp_path):
    rec, s = run(tmp_path, make_rows(8), ok_responder)
    on_disk = json.loads((rec.run_dir / "run_summary.json").read_text())
    assert on_disk["cohort_fingerprint"] == "fp" and on_disk["trigger"] == "manual"
    assert on_disk["valid_by_subject"] == {k: 2 for k in SUBJECTS} and on_disk["cohort_size"] == 8


# ---- backup schedule and approved collection window ----
def _write_summary(out, day, run_id, **fields):
    d = out / day / run_id
    d.mkdir(parents=True)
    (d / "run_summary.json").write_text(json.dumps({"ok": True, "coverage": 1.0, **fields}))


def test_already_collected_needs_an_ok_run_with_high_coverage_on_that_day(tmp_path):
    assert col.already_collected(tmp_path, "2026-11-17") is False
    _write_summary(tmp_path, "2026-11-17", "a", coverage=0.80)
    _write_summary(tmp_path, "2026-11-17", "b", ok=False)
    assert col.already_collected(tmp_path, "2026-11-17") is False
    _write_summary(tmp_path, "2026-11-17", "c", coverage=0.97)
    assert col.already_collected(tmp_path, "2026-11-17") is True
    assert col.already_collected(tmp_path, "2026-11-18") is False       # other days never count


def test_already_collected_ignores_a_corrupt_summary(tmp_path):
    d = tmp_path / "2026-11-17" / "broken"
    d.mkdir(parents=True)
    (d / "run_summary.json").write_text("{not json")
    assert col.already_collected(tmp_path, "2026-11-17") is False


def _cli(tmp_path, monkeypatch, extra, today):
    path = _write_cohort(tmp_path, make_rows(4))
    out = tmp_path / "raw"
    out.mkdir(exist_ok=True)
    def boom(*a, **k):
        raise AssertionError("collector must not start a run")
    monkeypatch.setattr(col, "RunRecorder", boom)
    return col.main(["--cohort", str(path), "--out", str(out), "--trigger", "scheduled", *extra], today=today), out


def test_backup_run_is_skipped_when_the_day_is_already_collected(tmp_path, monkeypatch, capsys):
    (tmp_path / "raw").mkdir()
    _write_summary(tmp_path / "raw", "2026-11-20", "first", coverage=1.0)
    code, out = _cli(tmp_path, monkeypatch, ["--skip-if-collected"], today="2026-11-20")
    assert code == 0 and "skip" in capsys.readouterr().out
    assert [p.name for p in (out / "2026-11-20").iterdir()] == ["first"]     # nothing new was created


def test_no_collection_after_the_approved_window_ends(tmp_path, monkeypatch, capsys):
    code, out = _cli(tmp_path, monkeypatch, ["--window-end", "2026-12-07"], today="2026-12-08")
    assert code == 0 and "outside the approved collection window" in capsys.readouterr().out
    assert list(out.iterdir()) == []
