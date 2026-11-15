"""Tests for the cohort freeze. A fake recorder replaces the network (no live API calls)."""
import json
from urllib.parse import urlencode

import pytest

from bilimtrend import collect as col
from bilimtrend import freeze as fz
from bilimtrend.cohort import cohort_fingerprint

SUBJECTS = list(fz.SUBJECTS)
CODES = {"science": (["QC-1.0"], ["530"]), "technology": (["TK-1.0"], ["621"]),
         "history": (["D-1.0"], ["909"]), "literature": (["PR-1.0"], ["823"])}
SPEC = {"source_run": "fake_run", "page_size": 100,
        "queries": {s: {st: {"q": f"{s}-{st}", "sort": "want_to_read",
                             "fields": "key,title,first_publish_year,subject,ddc,lcc,want_to_read_count"}
                        for st in fz.STRATEGIES} for s in SUBJECTS}}


class FakeRecorder:
    def __init__(self, base, responder):
        base.mkdir(parents=True, exist_ok=True)
        self.run_dir = base / "20261116T010000Z"
        self.run_dir.mkdir()
        self.responder, self.calls, self.counter = responder, [], 0

    def get(self, label, params, url=None):
        self.counter += 1
        self.calls.append(label)
        status, payload = self.responder(label, params)
        meta = {"label": label, "http_status": status, "json_ok": payload is not None}
        (self.run_dir / f"{self.counter:03d}_{label}.meta.json").write_text(json.dumps(meta))
        return {"meta": meta, "parsed": payload, "ok": status == 200 and payload is not None}


def make_responder(per_page=None):
    per_page = per_page or {}

    def responder(label, params):
        m = fz.LABEL_RE.match(label.split("_retry")[0])
        subject, strategy, page = m.group(1), m.group(2), int(m.group(3)) - 1
        recent = strategy.startswith("recent")
        n = per_page.get(subject, 100)
        lcc, ddc = CODES[subject]
        base = SUBJECTS.index(subject) * 1_000_000 + (500_000 if recent else 0) + page * 100
        docs = [{"key": f"/works/OL{base + i + 1}W", "title": f"T{base + i + 1}",
                 "first_publish_year": 2022 if recent else 2001, "want_to_read_count": 9000 - page * 100 - i,
                 "lcc": lcc, "ddc": ddc, "subject": ["Nonfiction"]} for i in range(n)]
        return 200, {"numFound": 999, "docs": docs}      # same keys for ddc_range and ddc_or_lcc on purpose
    return responder


def factory(responder, holder=None):
    def make(base):
        rec = FakeRecorder(base, responder)
        if holder is not None:
            holder.append(rec)
        return rec
    return make


def test_full_cohort_is_100_trend_plus_50_recent_per_subject(tmp_path):
    rec = FakeRecorder(tmp_path, make_responder())
    kept, dropped, meta, pages = fz.build_cohort(SPEC, rec, sleep=lambda s: None)
    per = fz.counts_by_subject(kept)
    assert all(per[s] == {"TREND": 100, "RECENTWANT": 50, "total": 150} for s in SUBJECTS)
    assert len(kept) == 600 and len({k for _, k, _ in kept}) == 600 and dropped == []
    assert set(pages.values()) == {3} and fz.check_minimums(kept) == []


def test_short_subject_triggers_extra_pages_up_to_five(tmp_path):
    rec = FakeRecorder(tmp_path, make_responder({"history": 20}))
    kept, _, _, pages = fz.build_cohort(SPEC, rec, sleep=lambda s: None)
    assert pages["history"] == 5 and pages["science"] == 3
    assert fz.counts_by_subject(kept)["history"]["total"] == 150
    assert any(c.startswith("history_ddc_range_p5") for c in rec.calls)


def test_below_minimum_is_no_go_and_writes_nothing(tmp_path):
    holder = []
    code = fz.main(["--queries", str(_spec_file(tmp_path)), "--out", str(tmp_path / "cohort")],
                   today="2026-11-16", recorder_factory=factory(make_responder({"history": 5}), holder),
                   sleep=lambda s: None)
    assert code == 2 and not (tmp_path / "cohort" / "cohort_frozen.csv").exists()


def _spec_file(tmp_path):
    p = tmp_path / "queries.json"
    p.write_text(json.dumps(SPEC))
    return p


def test_freeze_writes_files_the_collector_accepts(tmp_path):
    out = tmp_path / "cohort"
    code = fz.main(["--queries", str(_spec_file(tmp_path)), "--out", str(out)], today="2026-11-16",
                   recorder_factory=factory(make_responder()), sleep=lambda s: None)
    assert code == 0
    rows = col.load_cohort(out / "cohort_frozen.csv")
    fp = col.check_fingerprint(rows, out / "cohort_frozen.sha256")
    report = json.loads((out / "cohort_freeze_report.json").read_text())
    assert len(rows) == 600 and fp == report["fingerprint"] == cohort_fingerprint(col.cohort_members(rows))
    assert report["total"] == 600 and report["dry_run"] is False and (out / "freeze_runs").exists()


def test_freeze_is_refused_before_window_and_when_already_frozen(tmp_path, capsys):
    out = tmp_path / "cohort"
    args = ["--queries", str(_spec_file(tmp_path)), "--out", str(out)]
    assert fz.main(args, today="2026-11-15", recorder_factory=factory(make_responder())) == 4
    out.mkdir()
    (out / "cohort_frozen.csv").write_text("subject,work_key,list_name\n")
    assert fz.main(args, today="2026-11-16", recorder_factory=factory(make_responder())) == 3


def test_dry_run_writes_only_a_preview_and_ignores_the_date_guard(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "queries.json").write_text(json.dumps(SPEC))
    holder = []
    code = fz.main(["--queries", "queries.json", "--out", "cohort", "--dry-run"], today="2026-11-10",
                   recorder_factory=factory(make_responder(), holder), sleep=lambda s: None)
    run_dir = holder[0].run_dir
    assert code == 0 and (run_dir / "preview_cohort.csv").exists() and (run_dir / "preview_cohort.sha256").exists()
    assert not (tmp_path / "cohort" / "cohort_frozen.csv").exists()
    rows = col.load_cohort(run_dir / "preview_cohort.csv")
    col.check_fingerprint(rows, run_dir / "preview_cohort.sha256")


def test_discovery_request_is_retried_then_aborts_without_files(tmp_path):
    sleeps = []
    with pytest.raises(RuntimeError, match="failed after 3 attempts"):
        fz.build_cohort(SPEC, FakeRecorder(tmp_path, lambda label, params: (503, None)), sleep=sleeps.append)
    assert sleeps == [5, 15]


def _fake_probe_run(tmp_path, drop=None, change_page2=False):
    run = tmp_path / "probe"
    run.mkdir(parents=True)
    i = 0
    for s in SUBJECTS:
        for st in fz.STRATEGIES:
            if (s, st) == drop:
                continue
            for page in (1, 2):
                i += 1
                q = "DIFFERENT" if (change_page2 and page == 2 and (s, st) == ("science", "ddc_range")) else f"{s}-{st}"
                url = "https://openlibrary.org/search.json?" + urlencode(
                    {"q": q, "sort": "want_to_read", "fields": "key,title,want_to_read_count", "limit": 100})
                (run / f"{i:03d}_{s}_{st}_p{page}.meta.json").write_text(
                    json.dumps({"label": f"{s}_{st}_p{page}", "request_url": url}))
    (run / "999_feasibility_report.meta.json").write_text(json.dumps({"label": "SORT_new", "request_url": "x"}))
    return run


def test_extract_queries_reads_the_recorded_urls(tmp_path):
    spec = fz.extract_queries(_fake_probe_run(tmp_path))
    assert spec["source_run"] == "probe" and spec["queries"]["history"]["recent_ddc_lcc"]["q"] == "history-recent_ddc_lcc"
    assert spec["queries"]["science"]["ddc_range"]["sort"] == "want_to_read"


def test_extract_queries_rejects_missing_strategy_and_inconsistent_pages(tmp_path):
    with pytest.raises(ValueError, match="lacks strategies"):
        fz.extract_queries(_fake_probe_run(tmp_path / "a", drop=("technology", "ddc_or_lcc")))
    with pytest.raises(ValueError, match="differs between pages"):
        fz.extract_queries(_fake_probe_run(tmp_path / "b", change_page2=True))
