import glob, json, sys, statistics
sys.path.insert(0, "src")
from bilimtrend.cohort import select_subject_cohort
from bilimtrend.subjects import SUBJECTS

RUN = sys.argv[1]
def load(subject, name):
    docs = []
    for f in sorted(glob.glob(f"{RUN}/*_{subject}_{name}_p*.body")):
        docs += json.load(open(f))["docs"]
    return docs
for s in SUBJECTS:
    general = load(s, "ddc_range") + load(s, "ddc_or_lcc")
    recent = load(s, "recent_ddc") + load(s, "recent_ddc_lcc")
    by = {d["key"]: d for d in general + recent}
    for lst in ("TREND", "RECENTWANT"):
        c = [by[k].get("want_to_read_count") for k, l in select_subject_cohort(general, recent, s) if l == lst]
        c = [x for x in c if isinstance(x, int)]
        print(f"{s:<11}{lst:<11} n={len(c):>3} min={min(c):>5} median={statistics.median(c):>7} max={max(c):>6}  share<=5: {sum(x<=5 for x in c)/len(c):.0%}")
