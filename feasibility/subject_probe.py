"""Issue #1 probe, round 3: can the FROZEN rules build the planned cohort?

Run:  python feasibility/subject_probe.py     (needs OPENLIBRARY_CONTACT_EMAIL)

Round 1 chose Dewey ranges. Round 2 added Dewey+LCC and a recent-works filter. This round:
  * fixes the technology LCC prefix: Open Library stores LCC as 'QA-0076.73...', so the old
    pattern 'lcc:QA76*' could never match (verified against real strings in the tests);
  * requests want_to_read_count / edition_count so recent works can be judged on whether
    they have usable (non-missing, non-zero) counts, not only on classification;
  * checks that the first_publish_year filter really returns 2020-2026 works;
  * builds the cohort with bilimtrend.cohort (the same code the collector will use) and
    reports the size per subject against the 150 target / 125 minimum.

Raw responses are saved per request in feasibility/runs/<UTC>/ by RunRecorder.
PRELIMINARY evidence, kept separate from the assessed dataset.
"""
import json
import statistics
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bilimtrend.cohort import (N_RECENT, N_TREND, RECENT_FROM, RECENT_TO,  # noqa: E402
                               cohort_fingerprint, drop_cross_subject_duplicates, is_recent,
                               select_subject_cohort, valid_count)
from bilimtrend.openlibrary import RunRecorder  # noqa: E402
from bilimtrend.subjects import SUBJECTS, assign_subject, score_assignments  # noqa: E402

PAGES, PAGE_SIZE = 3, 100
PAUSE_SECONDS = 1.0            # polite gap between requests (published rate limits)
FIELDS = "key,title,first_publish_year,subject,ddc,lcc,want_to_read_count,edition_count"
SORT = "want_to_read"
TARGET, MINIMUM = 150, 125

# LCC is stored as letters padded with '-' to 3 characters and a zero-padded number: QA-0076.73
LCC_PREFIXES = {
    "science": ["Q"],
    "technology": ["T"] + [f"QA-{n:04d}" for n in range(71, 77)],   # QA 71-76.9 = computing
    "history": ["D", "E", "F"],
    "literature": ["PN", "PQ", "PR", "PS", "PT", "PZ"],
}
DDC_RANGES = {"science": [(500, 599)], "technology": [(4, 6), (620, 629), (660, 699)],
              "history": [(900, 999)], "literature": [(800, 899)]}


def strategies(subject):
    lcc = " OR ".join(f"lcc:{p}*" for p in LCC_PREFIXES[subject])
    ddc = " OR ".join(f"ddc:[{a:03d} TO {b:03d}.99]" for a, b in DDC_RANGES[subject])
    recent = f"first_publish_year:[{RECENT_FROM} TO {RECENT_TO}]"
    return {"ddc_range": f"({ddc})",
            "ddc_or_lcc": f"({ddc} OR {lcc})",
            "recent_ddc": f"({ddc}) AND {recent}",
            "recent_ddc_lcc": f"({ddc} OR {lcc}) AND {recent}"}


def fetch(rec, subject, name, q):
    docs, found, ok_all = [], None, True
    for page in range(PAGES):
        r = rec.get(f"{subject}_{name}_p{page + 1}",
                    {"q": q, "sort": SORT, "fields": FIELDS,
                     "limit": PAGE_SIZE, "offset": page * PAGE_SIZE})
        time.sleep(PAUSE_SECONDS)
        ok_all &= r["ok"]
        if r["ok"]:
            found = r["parsed"].get("numFound", r["parsed"].get("num_found"))
            docs += r["parsed"].get("docs", [])
    return docs, found, ok_all


def union(*doc_lists):
    """Union by work key, keeping first occurrence (lists are already want-to-read ordered)."""
    seen, out = set(), []
    for docs in doc_lists:
        for d in docs:
            if d.get("key") and d["key"] not in seen:
                seen.add(d["key"])
                out.append(d)
    return out


def count_profile(docs):
    """Missing is reported separately from zero; neither is turned into the other."""
    vals = [d.get("want_to_read_count") for d in docs]
    good = [v for v in vals if valid_count(v)]
    return {"n": len(docs), "missing": sum(1 for v in vals if v is None),
            "invalid": sum(1 for v in vals if v is not None and not valid_count(v)),
            "zero": sum(1 for v in good if v == 0),
            "median": statistics.median(good) if good else None,
            "p25": statistics.quantiles(good, n=4)[0] if len(good) >= 4 else None}


def main():
    rec = RunRecorder(ROOT / "feasibility" / "runs")
    lines = [f"Subject discovery probe, round 3 (PRELIMINARY) run {rec.run_dir.name}",
             f"sort={SORT}  pages={PAGES} x {PAGE_SIZE}  fields={FIELDS}\n",
             f"{'subject':<11}{'strategy':<15}{'ok':<4}{'found':>9}{'got':>5}{'agree':>6}{'other':>6}"
             f"{'nocode':>7}{'unclass':>8}{'confl':>6}{'fict':>5}{'agree%':>8}"]
    pools, summary = {}, {"run": rec.run_dir.name, "subjects": {}}
    for subject in SUBJECTS:
        pools[subject] = {}
        for name, q in strategies(subject).items():
            docs, found, ok_all = fetch(rec, subject, name, q)
            pools[subject][name] = docs
            c = score_assignments(docs, subject)
            pct = 100 * c["agree"] / len(docs) if docs else 0
            lines.append(f"{subject:<11}{name:<15}{'Y' if ok_all else 'N':<4}{str(found):>9}{len(docs):>5}"
                         f"{c['agree']:>6}{c['other_subject']:>6}{c['no_codes']:>7}{c['unclassified']:>8}"
                         f"{c['conflict']:>6}{c['fiction_tag']:>5}{pct:>7.0f}%")

    lines.append("\nRECENT FILTER CHECK (does first_publish_year:[2020 TO 2026] really return 2020-2026?)")
    for subject in SUBJECTS:
        for name in ("recent_ddc", "recent_ddc_lcc"):
            docs = pools[subject][name]
            inside = sum(1 for d in docs if is_recent(d))
            nodate = sum(1 for d in docs if d.get("first_publish_year") is None)
            lines.append(f"  {subject:<11}{name:<15} in-range {inside}/{len(docs)}  no-year {nodate}")

    lines.append("\nCOUNT USABILITY of works that pass the rule (want_to_read_count; missing != zero)")
    lines.append(f"  {'subject':<11}{'pool':<8}{'passing':>8}{'missing':>8}{'zero':>6}{'p25':>7}{'median':>8}")
    cohort_rows, members = [], []
    for subject in SUBJECTS:
        general = union(pools[subject]["ddc_range"], pools[subject]["ddc_or_lcc"])
        recent = union(pools[subject]["recent_ddc"], pools[subject]["recent_ddc_lcc"])
        for label, docs in (("general", general), ("recent", recent)):
            passing = [d for d in docs if assign_subject(d)[0] == subject]
            p = count_profile(passing)
            lines.append(f"  {subject:<11}{label:<8}{p['n']:>8}{p['missing']:>8}{p['zero']:>6}"
                         f"{str(p['p25']):>7}{str(p['median']):>8}")
            summary["subjects"].setdefault(subject, {})[label] = p
        members += [(subject, k, lst) for k, lst in select_subject_cohort(general, recent, subject)]

    members, dropped = drop_cross_subject_duplicates(members, SUBJECTS)
    for subject in SUBJECTS:
        n_tr = sum(1 for s_, _, lst in members if s_ == subject and lst == "TREND")
        n_re = sum(1 for s_, _, lst in members if s_ == subject and lst == "RECENTWANT")
        cohort_rows.append((subject, n_tr, n_re, n_tr + n_re))
        summary["subjects"][subject]["cohort"] = {"trend": n_tr, "recent": n_re, "total": n_tr + n_re}

    keys = [k for _, k, _ in members]
    total = len(keys)
    lines.append(f"\nCOHORT THE FROZEN RULE WOULD BUILD (trend<= {N_TREND}, recent<= {N_RECENT}; "
                 f"target {TARGET}/subject, minimum {MINIMUM})")
    lines.append(f"  {'subject':<11}{'trend':>6}{'recent':>7}{'total':>7}  status")
    for subject, n_tr, n_re, n in cohort_rows:
        status = "OK" if n >= TARGET else ("BELOW TARGET, above minimum" if n >= MINIMUM else "BELOW MINIMUM")
        lines.append(f"  {subject:<11}{n_tr:>6}{n_re:>7}{n:>7}  {status}")
    lines.append(f"  TOTAL unique works: {total}  (cross-subject duplicates dropped by the rule: {len(dropped)})")
    lines.append(f"  cohort fingerprint (sha256): {cohort_fingerprint(members)}")
    lines.append("\nagree% = share of returned works the rule assigns to the queried subject.")
    lines.append("GO/NO-GO: every subject >= 125 and total >= 500, else escalate (docs/analysis_plan.md s3).")

    summary["total_unique"] = total
    summary["fingerprint"] = cohort_fingerprint(members)
    report = "\n".join(lines)
    (rec.run_dir / "subject_probe_report.txt").write_text(report)
    (rec.run_dir / "subject_probe_summary.json").write_text(json.dumps(summary, indent=2, default=str))
    print(report)
    print(f"\nEvidence saved in {rec.run_dir}")


if __name__ == "__main__":
    main()
