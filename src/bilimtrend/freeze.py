"""Freeze the assessed cohort (analysis plan section 3.6).

Two modes:
  1. python -m bilimtrend.freeze --extract-queries feasibility/runs/<round-3 run> --write data/cohort/discovery_queries.json
     Reads the request URLs RECORDED in the round-3 probe run and saves the exact discovery queries,
     so the freeze replays the queries that were tested (no re-typing, no drift).
  2. python -m bilimtrend.freeze [--dry-run]
     Replays those queries against the live API, applies the frozen selection rule
     (bilimtrend.cohort.select_subject_cohort), and writes
       data/cohort/cohort_frozen.csv, cohort_frozen.sha256, cohort_freeze_report.json
     plus every raw response under data/cohort/freeze_runs/<UTC stamp>/.
     --dry-run does everything EXCEPT writing the frozen files (output goes to feasibility/runs/).

Safety: a real freeze refuses to run before the collection window (2026-11-16 UTC), refuses to
overwrite an existing frozen cohort, and aborts without writing anything if discovery fails or a
subject is below the approved minimum (125 per subject, 500 total).
"""
import argparse
import csv
import hashlib
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from bilimtrend.cohort import (cohort_fingerprint, drop_cross_subject_duplicates,
                               select_subject_cohort)
from bilimtrend.collect import _git_commit
from bilimtrend.openlibrary import RunRecorder, utc_now_iso
from bilimtrend.subjects import SUBJECTS

WINDOW_START = "2026-11-16"
STRATEGIES = ("ddc_range", "ddc_or_lcc", "recent_ddc", "recent_ddc_lcc")
GENERAL, RECENT = ("ddc_range", "ddc_or_lcc"), ("recent_ddc", "recent_ddc_lcc")
PAGE_SIZE, PAGES, MAX_PAGES = 100, 3, 5
TARGET_PER_SUBJECT, MIN_PER_SUBJECT, MIN_TOTAL = 150, 125, 500
MAX_ATTEMPTS, BACKOFF_SECONDS = 3, (5, 15)
LABEL_RE = re.compile(r"^(science|technology|history|literature)_"
                      r"(ddc_range|ddc_or_lcc|recent_ddc_lcc|recent_ddc)_p(\d+)$")
CSV_COLUMNS = ["subject", "work_key", "list_name", "title", "first_publish_year",
               "want_to_read_at_discovery"]


def extract_queries(run_dir):
    """Read the discovery queries from a probe run's recorded request URLs."""
    found = {}
    for f in sorted(Path(run_dir).glob("*.meta.json")):
        meta = json.loads(f.read_text())
        m = LABEL_RE.match(meta.get("label", ""))
        if not m:
            continue
        subject, strategy = m.group(1), m.group(2)
        params = parse_qs(urlparse(meta["request_url"]).query)
        spec = {k: params[k][0] for k in ("q", "sort", "fields")}
        if found.setdefault(subject, {}).setdefault(strategy, spec) != spec:
            raise ValueError(f"{meta['label']}: query differs between pages of the same strategy")
    missing = [(s, st) for s in SUBJECTS for st in STRATEGIES if st not in found.get(s, {})]
    if missing:
        raise ValueError(f"probe run lacks strategies: {missing}")
    for s in SUBJECTS:
        for st in STRATEGIES:
            if "want_to_read_count" not in found[s][st]["fields"].split(","):
                raise ValueError(f"{s}/{st}: fields do not include want_to_read_count")
    return {"source_run": Path(run_dir).name, "page_size": PAGE_SIZE, "queries": found}


def _get_ok(rec, label, params, sleep):
    for attempt in range(1, MAX_ATTEMPTS + 1):
        res = rec.get(label if attempt == 1 else f"{label}_retry{attempt - 1}", params)
        if res["ok"] and isinstance(res["parsed"], dict):
            return res["parsed"]
        if attempt < MAX_ATTEMPTS:
            sleep(BACKOFF_SECONDS[attempt - 1])
    raise RuntimeError(f"discovery request failed after {MAX_ATTEMPTS} attempts: {label}")


def _fetch(rec, queries, subject, strategies, first_page, last_page, sleep):
    docs = []
    for st in strategies:
        q = queries[subject][st]
        for page in range(first_page, last_page):
            parsed = _get_ok(rec, f"{subject}_{st}_p{page + 1}",
                             {"q": q["q"], "sort": q["sort"], "fields": q["fields"],
                              "limit": PAGE_SIZE, "offset": page * PAGE_SIZE}, sleep)
            docs += [d for d in parsed.get("docs", []) if isinstance(d, dict)]
    return docs


def build_cohort(spec, rec, sleep=time.sleep):
    """Return (kept, dropped, meta_by_key, pages_used). Extra pages are fetched only if a subject is short."""
    queries = spec["queries"]
    members, meta, pages_used = [], {}, {}
    for subject in SUBJECTS:
        pages = PAGES
        general = _fetch(rec, queries, subject, GENERAL, 0, pages, sleep)
        recent = _fetch(rec, queries, subject, RECENT, 0, pages, sleep)
        chosen = select_subject_cohort(general, recent, subject)
        while len(chosen) < TARGET_PER_SUBJECT and pages < MAX_PAGES:   # fallback ladder step 1
            general += _fetch(rec, queries, subject, GENERAL, pages, pages + 1, sleep)
            recent += _fetch(rec, queries, subject, RECENT, pages, pages + 1, sleep)
            pages += 1
            chosen = select_subject_cohort(general, recent, subject)
        pages_used[subject] = pages
        by_key = {d["key"]: d for d in general + recent}
        for key, lst in chosen:
            members.append((subject, key, lst))
            meta[key] = by_key[key]
    kept, dropped = drop_cross_subject_duplicates(members, SUBJECTS)
    return kept, dropped, meta, pages_used


def counts_by_subject(kept):
    c = Counter((s, lst) for s, _, lst in kept)
    return {s: {"TREND": c[(s, "TREND")], "RECENTWANT": c[(s, "RECENTWANT")],
                "total": c[(s, "TREND")] + c[(s, "RECENTWANT")]} for s in SUBJECTS}


def check_minimums(kept):
    """Problems against the approved minimum; an empty list means GO."""
    per, problems = counts_by_subject(kept), []
    for s in SUBJECTS:
        if per[s]["total"] < MIN_PER_SUBJECT:
            problems.append(f"{s}: {per[s]['total']} < minimum {MIN_PER_SUBJECT}")
    if len(kept) < MIN_TOTAL:
        problems.append(f"total {len(kept)} < minimum {MIN_TOTAL}")
    return problems


def write_cohort_files(directory, prefix, kept, meta):
    """Write <prefix>.csv and <prefix>.sha256 (the collector reads exactly this pair)."""
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    rows = sorted(kept, key=lambda m: (SUBJECTS.index(m[0]), 0 if m[2] == "TREND" else 1, m[1]))
    with open(directory / f"{prefix}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLUMNS)
        for subject, key, lst in rows:
            d = meta[key]
            w.writerow([subject, key, lst, d.get("title", ""), d.get("first_publish_year", ""),
                        d.get("want_to_read_count", "")])
    fp = cohort_fingerprint(kept)
    (directory / f"{prefix}.sha256").write_text(fp + "\n")
    return fp


def main(argv=None, today=None, recorder_factory=RunRecorder, sleep=time.sleep):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--extract-queries", metavar="RUN_DIR")
    ap.add_argument("--write", metavar="JSON_PATH")
    ap.add_argument("--queries", default="data/cohort/discovery_queries.json")
    ap.add_argument("--out", default="data/cohort")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    if args.extract_queries:
        spec = extract_queries(args.extract_queries)
        target = Path(args.write or args.queries)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(spec, indent=2, sort_keys=True) + "\n")
        print(f"saved {sum(len(v) for v in spec['queries'].values())} discovery queries from "
              f"{spec['source_run']} to {target}")
        return 0

    today = today or datetime.now(timezone.utc).strftime("%Y-%m-%d")
    out = Path(args.out)
    if not args.dry_run:
        if today < WINDOW_START:
            print(f"refusing to freeze: {today} is before the collection window ({WINDOW_START} UTC)")
            return 4
        if (out / "cohort_frozen.csv").exists():
            print("refusing to freeze: data/cohort/cohort_frozen.csv already exists (membership never changes)")
            return 3
    queries_path = Path(args.queries)
    spec = json.loads(queries_path.read_text())
    rec = recorder_factory(Path("feasibility/runs") if args.dry_run else out / "freeze_runs")
    started = utc_now_iso()
    kept, dropped, meta, pages_used = build_cohort(spec, rec, sleep)

    per, problems = counts_by_subject(kept), check_minimums(kept)
    for s in SUBJECTS:
        print(f"{s:<11} TREND {per[s]['TREND']:>3}  RECENTWANT {per[s]['RECENTWANT']:>3}  "
              f"total {per[s]['total']:>3}  pages {pages_used[s]}")
    print(f"total {len(kept)}; cross-subject duplicates dropped: {len(dropped)}")
    if problems:
        print("NO-GO, nothing frozen: " + "; ".join(problems) +
              ". Plan section 3.5: contact the Module Leader before collecting.")
        return 2

    report = {"dry_run": args.dry_run, "started_utc": started, "finished_utc": utc_now_iso(),
              "git_commit": _git_commit(), "freeze_run": Path(rec.run_dir).name,
              "queries_file": str(queries_path), "source_probe_run": spec.get("source_run"),
              "queries_file_sha256": hashlib.sha256(queries_path.read_bytes()).hexdigest(),
              "pages_used": pages_used, "counts": per, "total": len(kept),
              "dropped_cross_subject_duplicates": [list(d) for d in dropped]}
    if args.dry_run:
        report["fingerprint"] = write_cohort_files(rec.run_dir, "preview_cohort", kept, meta)
        (Path(rec.run_dir) / "freeze_report.json").write_text(json.dumps(report, indent=2))
        print(f"DRY RUN ok: preview written to {rec.run_dir} (nothing frozen)")
    else:
        report["fingerprint"] = write_cohort_files(out, "cohort_frozen", kept, meta)
        (out / "cohort_freeze_report.json").write_text(json.dumps(report, indent=2))
        print(f"FROZEN {len(kept)} works. Fingerprint {report['fingerprint']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
