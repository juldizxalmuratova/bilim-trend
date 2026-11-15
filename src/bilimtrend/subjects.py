"""Subject assignment for cohort building (rule v2, to be frozen in docs/analysis_plan.md).

Why: on Open Library, work-level `subject`, `ddc` and `lcc` are the UNION over all
editions of a work, so popular works accumulate stray tags (Romeo and Juliet carries
"Science", "History" and "Literature" at once). Tags are therefore NOT trusted as the
label. Classification codes are used by SHARE of codes, not "any code matches".

Class ranges (DECISIONS to review; recorded in docs/decision_log.md):
  science    DDC 500-599            LCC Q (except QA 71-76.9 = computing)
  technology DDC 004-006 computing, 620-629 engineering, 660-699 manufacturing/building
             LCC T, and QA 71-76.9 (computer science sits inside Q in LCC)
  history    DDC 900-999            LCC D, E, F
  literature DDC 800-899            LCC PN, PQ, PR, PS, PT, PZ
  NOT mapped: medicine 610, agriculture 630, home 640, business/management 650 (LCC H, R, S)
  LCC class T is technology EXCEPT TR photography, TT handicrafts, TX home economics/cooking
  (found in review 2026-11-15: cookbooks were labelled technology because DDC 641 is unmapped
  and an unmapped DDC does not conflict with a mapped LCC). Record in docs/decision_log.md.
"""
import re
from collections import Counter

SUBJECTS = ("science", "technology", "history", "literature")

LCC_MAP = {"Q": "science", "T": "technology", "D": "history", "E": "history",
           "F": "history", "PN": "literature", "PQ": "literature",
           "PR": "literature", "PS": "literature", "PT": "literature",
           "PZ": "literature"}

# LCC subclasses carved out of a mapped class (matches the DDC exclusions above).
LCC_EXCLUDE = {"TR", "TT", "TX"}

# Fiction-like tags veto Science/Technology (e.g. "Science fiction"). "Nonfiction",
# "non-fiction", "non fiction" and "nyt:...-nonfiction=2018-04-08" must NOT veto
# (found in probe run 20261115T081752Z: real science books were wrongly vetoed).
_NONFICTION_RE = re.compile(r"non[\s-]?fiction")
_FICTION_RE = re.compile(r"\b(fiction|drama|poetry|plays?)\b")


def _fiction_like(tag):
    return bool(_FICTION_RE.search(_NONFICTION_RE.sub(" ", tag.lower())))


MIN_SHARE = 0.6

# Real data has "Q--0175.5" (padded single letter) and "PR-2831".
_LCC_RE = re.compile(r"^([A-Za-z]{1,3})[-\s]*(\d+(?:\.\d+)?)")
# Real data has juvenile "j811.3" and non-numeric "[Fic]" (ignored).
_DDC_RE = re.compile(r"^[jJ]?(\d{3})(?:\.\d+)?")


def lcc_subject(code):
    """Return (subject or None, parsed_ok)."""
    m = _LCC_RE.match(code.strip()) if isinstance(code, str) else None
    if not m:
        return None, False
    letters, number = m.group(1).upper(), float(m.group(2))
    if letters == "QA" and 71 <= number < 77:   # computer science
        return "technology", True
    if letters[:2] in LCC_EXCLUDE:              # photography, handicrafts, home economics
        return None, True
    for n in (2, 1):  # longest prefix first: QC -> Q, PR -> PR, PE -> none
        if letters[:n] in LCC_MAP:
            return LCC_MAP[letters[:n]], True
    return None, True


def ddc_subject(code):
    """Return (subject or None, parsed_ok)."""
    m = _DDC_RE.match(code.strip()) if isinstance(code, str) else None
    if not m:
        return None, False
    n = int(m.group(1))
    if 4 <= n <= 6 or 620 <= n < 630 or 660 <= n < 700:
        return "technology", True
    if 500 <= n < 600:
        return "science", True
    if 800 <= n < 900:
        return "literature", True
    if 900 <= n < 1000:
        return "history", True
    return None, True


def _shares(codes, mapper):
    """Share of PARSEABLE codes mapping to each subject (other classes dilute)."""
    counts, parsed = Counter(), 0
    for c in codes or []:
        subj, ok = mapper(c)
        if ok:
            parsed += 1
            if subj:
                counts[subj] += 1
    return {s: n / parsed for s, n in counts.items()} if parsed else {}


def _confident(shares):
    if not shares:
        return None
    subj, share = max(shares.items(), key=lambda kv: kv[1])
    return subj if share >= MIN_SHARE else None


def assign_subject(doc):
    """Return (subject or None, reason). Reasons: assigned | unclassified | conflict | fiction_tag."""
    lcc = _confident(_shares(doc.get("lcc"), lcc_subject))
    ddc = _confident(_shares(doc.get("ddc"), ddc_subject))
    if lcc and ddc and lcc != ddc:
        return None, "conflict"
    subject = lcc or ddc
    if subject is None:
        return None, "unclassified"
    tags = [t for t in doc.get("subject", []) if isinstance(t, str)]
    if subject in ("science", "technology") and any(_fiction_like(t) for t in tags):
        return None, "fiction_tag"
    return subject, "assigned"


def score_assignments(docs, queried):
    """Tally how a discovery strategy performed for one queried subject."""
    c = Counter()
    for d in docs:
        got, reason = assign_subject(d)
        if got == queried:
            c["agree"] += 1
        elif got:
            c["other_subject"] += 1
        elif reason == "unclassified" and not (d.get("ddc") or d.get("lcc")):
            c["no_codes"] += 1
        else:
            c[reason] += 1
    return c
