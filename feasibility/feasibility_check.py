"""Pre-collection feasibility check (NOT assessed data).

Run:  python feasibility/feasibility_check.py
Needs OPENLIBRARY_CONTACT_EMAIL in the environment (or .env loaded by your shell).

Checks (Module Leader feedback, 4 Nov):
  1 value-level validation, zero vs missing distinguished
  2 R3 batch lookup: requested vs returned IDs (missing / unexpected / duplicate)
  3 failure + provenance evidence preserved for every request (unique run dir)
  4 sort=new diagnostic: needs >=2 valid years; missing years reported separately
  5 conclusion limited to access + field usability on a small sample

Everything is written to feasibility/runs/<UTC timestamp>/ - never overwritten,
and kept separate from assessed data.
"""
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bilimtrend.openlibrary import RunRecorder  # noqa: E402
from bilimtrend.subjects import assign_subject  # noqa: E402
from bilimtrend.validation import (  # noqa: E402
    COUNT_FIELDS, check_descending, reconcile_ids, validate_count,
    validate_work_doc, validate_year)

SUBJECTS = ["science", "technology", "history", "literature"]
SAMPLE_PER_SUBJECT = 5
FIELDS = "key,title,first_publish_year,want_to_read_count,currently_reading_count,already_read_count,edition_count,subject,ddc,lcc"
# TO VERIFY against the live API/docs during this run. The report shows whether
# each sort value is accepted and whether results really are ordered by it.
R1_SORT = "trending"
R2_SORT = "want_to_read"
R2_YEAR_FILTER = "first_publish_year:[2020 TO 2026]"


def docs_of(result):
    return (result["parsed"] or {}).get("docs", []) if result["ok"] else []


def main():
    rec = RunRecorder(ROOT / "feasibility" / "runs")
    lines, results = [], {}
    log = lines.append
    log("BilimTrend feasibility report (PRELIMINARY - not assessed data)")
    log(f"Run directory: {rec.run_dir.name}\n")

    # ---- R1 / R2 per subject -------------------------------------------------
    sample_docs = []
    for subj in SUBJECTS:
        r1 = rec.get(f"R1_{subj}", {"q": f"subject:{subj}", "sort": R1_SORT,
                                    "fields": FIELDS, "limit": SAMPLE_PER_SUBJECT})
        r2 = rec.get(f"R2_{subj}", {"q": f"subject:{subj} AND {R2_YEAR_FILTER}",
                                    "sort": R2_SORT, "fields": FIELDS,
                                    "limit": SAMPLE_PER_SUBJECT})
        results[subj] = (r1, r2)
        for tag, r in (("R1", r1), ("R2", r2)):
            for d in docs_of(r):
                sample_docs.append((subj, tag, d))

    # ---- Check 1: value-level validation ------------------------------------
    log("== Check 1: value-level validation ==")
    status_counts, present, zero_counts, absent_counts = Counter(), Counter(), Counter(), Counter()
    for subj, tag, d in sample_docs:
        v = validate_work_doc(d)
        status_counts[v["status"]] += 1
        for f in COUNT_FIELDS:
            if f in d and d[f] is not None:
                present[f] += 1
                if validate_count(d[f]).value == 0:
                    zero_counts[f] += 1
            else:
                absent_counts[f] += 1
        if v["status"] == "quarantine":
            log(f"  QUARANTINE {v['work_id']}: {v['issues']}")
    log(f"  records sampled: {len(sample_docs)}  {dict(status_counts)}")
    for f in COUNT_FIELDS:
        log(f"  {f}: present={present[f]} genuine_zero={zero_counts[f]} absent_or_null={absent_counts[f]}")
    log("  NOTE: if counts are ABSENT (not 0) for unpopular works, the analysis plan must\n"
        "        state the rule; absent is recorded as missing, never silently as 0.\n")

    # ---- Check 1b: subject assignment (tags are noisy; see subjects.py) -------
    log("== Check 1b: subject assignment by classification share ==")
    outcome = Counter()
    for subj, tag, d in sample_docs:
        got, reason = assign_subject(d)
        outcome[(subj, "agrees" if got == subj else (reason if got is None else f"reassigned:{got}"))] += 1
        if got != subj:
            log(f"  {d.get('key')} '{d.get('title')}': queried={subj} -> {got or reason}")
    for k, n in sorted(outcome.items()):
        log(f"  {k[0]:<10} {k[1]:<22} {n}")
    log("")

    # ---- Check 2: R3 batch lookup audit -------------------------------------
    log("== Check 2: R3 batch lookup audit ==")
    ids = []
    for _, tag, d in sample_docs:
        wid = (d.get("key") or "").rsplit("/", 1)[-1]
        if wid and wid not in ids:
            ids.append(wid)
    ids = ids[:50]
    if ids:
        q = "key:(" + " OR ".join(f"/works/{i}" for i in ids) + ")"
        r3 = rec.get("R3_batch", {"q": q, "fields": FIELDS, "limit": len(ids)})
        returned = [(d.get("key") or "").rsplit("/", 1)[-1] for d in docs_of(r3)]
        audit = reconcile_ids(ids, returned)
        log(f"  request ok={r3['ok']} requested={audit['requested']} returned={audit['returned']}")
        log(f"  missing={audit['missing']}  unexpected={audit['unexpected']}  duplicates={audit['duplicates']}")
        log(f"  R3 AUDIT: {'PASS' if audit['ok'] and r3['ok'] else 'FAIL (mismatch reported, not accepted)'}\n")
    else:
        log("  no IDs available (R1/R2 failed) -> R3 audit NOT RUN\n")

    new = rec.get("SORT_new", {"q": "subject:science", "sort": "new",
                               "fields": FIELDS, "limit": 20})
    d_new = docs_of(new)

    # ---- Check 3: failure / provenance evidence -----------------------------
    log("== Check 3: request evidence ==")
    n_meta = len(list(rec.run_dir.glob("*.meta.json")))
    log(f"  requests attempted: {rec.counter}; request files in run directory: {n_meta}; "
        f"{'COUNTS MATCH' if rec.counter == n_meta else 'COUNT MISMATCH'}")
    for f in sorted(rec.run_dir.glob("*.meta.json")):
        import json
        m = json.loads(f.read_text())
        flag = "OK " if m["http_status"] == 200 and m["json_ok"] else "ERR"
        log(f"  {flag} {m['label']}: status={m['http_status']} error={m['error']}")
    log("")

    # ---- Check 4: sorting diagnostics ---------------------------------------
    log("== Check 4: sort diagnostics ==")
    res = check_descending([d.get("first_publish_year") for d in d_new], validate_year)
    log(f"  sort=new (documented: descending first publication year): {res}")
    log(f"  missing years: {res['n_missing']}; invalid (implausible) years: {res['n_invalid']}; "
        f"order of raw integer years: {res['raw_order']}")
    log(f"  raw years returned: {[d.get('first_publish_year') for d in d_new]}")
    for subj in SUBJECTS:
        r1, r2 = results[subj]
        for name, r in (("R1", r1), ("R2", r2)):
            vals = [d.get("want_to_read_count") for d in docs_of(r)]
            log(f"  {name}_{subj} want_to_read_count order: {check_descending(vals, validate_count)}"
                f" (sample of {len(vals)}; only meaningful if sort is want_to_read)")
    log("")

    # ---- Check 5: limited conclusion ----------------------------------------
    log("== Check 5: conclusion (limited scope) ==")
    log("  This run demonstrates ONLY API access, response structure and usability of the\n"
        "  selected fields for a small one-moment sample across four subjects. It does NOT\n"
        "  show that ten-plus days give enough variation, that forecasting is reliable,\n"
        "  or that the final cohort will reach target coverage.")

    report = "\n".join(lines)
    (rec.run_dir / "feasibility_report.txt").write_text(report)
    print(report)
    print(f"\nEvidence saved in {rec.run_dir}")


if __name__ == "__main__":
    main()
