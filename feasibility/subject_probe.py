"""Issue #1 probe: which discovery strategy finds works that really belong to a subject?

Run:  python feasibility/subject_probe.py     (needs OPENLIBRARY_CONTACT_EMAIL)

For each subject and strategy it fetches the top PAGES x PAGE_SIZE works (sorted by
want-to-read count, so strategies are compared on the same footing) and scores each work
with assign_subject(). Raw responses are saved per request in feasibility/runs/<UTC>/.
PRELIMINARY evidence, not assessed data. Strategy syntax (wildcards, ranges) is UNVERIFIED:
num_found == 0 or an HTTP error means the API did not support that query form.
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bilimtrend.openlibrary import RunRecorder  # noqa: E402
from bilimtrend.subjects import SUBJECTS, assign_subject, score_assignments  # noqa: E402

PAGES, PAGE_SIZE = 2, 100
FIELDS = "key,title,first_publish_year,subject,ddc,lcc"
SORT = "want_to_read"

LCC_PREFIXES = {"science": ["Q"], "technology": ["T", "QA76"], "history": ["D", "E", "F"],
                "literature": ["PN", "PQ", "PR", "PS", "PT", "PZ"]}
DDC_RANGES = {"science": [(500, 599)], "technology": [(4, 6), (620, 629), (660, 699)],
              "history": [(900, 999)], "literature": [(800, 899)]}


def strategies(subject):
    lcc = " OR ".join(f"lcc:{p}*" for p in LCC_PREFIXES[subject])
    ddc_pre = " OR ".join(dict.fromkeys(f"ddc:{a // 100}*" for a, _ in DDC_RANGES[subject] if a >= 100))
    ddc_rng = " OR ".join(f"ddc:[{a:03d} TO {b:03d}.99]" for a, b in DDC_RANGES[subject])
    out = {"tag": f"subject:{subject}", "lcc_prefix": lcc, "ddc_range": ddc_rng}
    if ddc_pre:
        out["ddc_prefix"] = ddc_pre
    return out


def main():
    rec = RunRecorder(ROOT / "feasibility" / "runs")
    lines = [f"Subject discovery probe (PRELIMINARY) run {rec.run_dir.name}",
             f"sort={SORT}  pages={PAGES} x {PAGE_SIZE}\n",
             f"{'subject':<11}{'strategy':<11}{'ok':<4}{'found':>9}{'got':>5}{'agree':>6}{'other':>6}"
             f"{'nocode':>7}{'unclass':>8}{'confl':>6}{'fict':>5}{'agree%':>8}"]
    for subject in SUBJECTS:
        for name, q in strategies(subject).items():
            docs, found, ok_all = [], None, True
            for page in range(PAGES):
                r = rec.get(f"{subject}_{name}_p{page + 1}",
                            {"q": q, "sort": SORT, "fields": FIELDS,
                             "limit": PAGE_SIZE, "offset": page * PAGE_SIZE})
                ok_all &= r["ok"]
                if r["ok"]:
                    found = r["parsed"].get("numFound", r["parsed"].get("num_found"))
                    docs += r["parsed"].get("docs", [])
            c = score_assignments(docs, subject)
            pct = 100 * c["agree"] / len(docs) if docs else 0
            lines.append(f"{subject:<11}{name:<11}{'Y' if ok_all else 'N':<4}{str(found):>9}{len(docs):>5}"
                         f"{c['agree']:>6}{c['other_subject']:>6}{c['no_codes']:>7}{c['unclassified']:>8}"
                         f"{c['conflict']:>6}{c['fiction_tag']:>5}{pct:>7.0f}%")
            distinct = {d["key"] for d in docs if assign_subject(d)[0] == subject}
            lines.append(f"{'':<11}{'':<11}  distinct works passing the rule for '{subject}': {len(distinct)}")
    lines.append("\nagree% = share of returned works the rule assigns to the queried subject.")
    lines.append("Acceptance (Issue #1): chosen strategy gives >=150 distinct passing works per subject.")
    report = "\n".join(lines)
    (rec.run_dir / "subject_probe_report.txt").write_text(report)
    print(report)
    print(f"\nEvidence saved in {rec.run_dir}")


if __name__ == "__main__":
    main()
