"""Subject assignment for cohort building (rule v1, to be frozen in docs/analysis_plan.md).

Why: on Open Library, work-level `subject`, `ddc` and `lcc` are the UNION over all
editions of a work, so popular works accumulate stray tags (Romeo and Juliet carries
"Science", "History" and "Literature" at once). Tags are therefore NOT trusted as the
label. Classification codes are used by SHARE of codes, not "any code matches".
"""
import re
from collections import Counter

SUBJECTS = ("science", "technology", "history", "literature")

# LCC: letters before the number. History = D (world), E and F (Americas).
# Literature = PN-PZ only (PA-PM and bare P are language/philology, not literature).
LCC_MAP = {"Q": "science", "T": "technology", "D": "history", "E": "history",
           "F": "history", "PN": "literature", "PQ": "literature",
           "PR": "literature", "PS": "literature", "PT": "literature",
           "PZ": "literature"}
# DDC: first digit of the class number.
DDC_MAP = {"5": "science", "6": "technology", "9": "history", "8": "literature"}

# Fiction-like tags veto Science/Technology (e.g. "Science fiction").
VETO_SUBSTRINGS = ("fiction", "drama", "poetry", "plays")
MIN_SHARE = 0.6

_LCC_RE = re.compile(r"^([A-Za-z]{1,3})[-\s]?\d")
_DDC_RE = re.compile(r"^(\d)")


def lcc_subject(code):
    m = _LCC_RE.match(code.strip()) if isinstance(code, str) else None
    if not m:
        return None, False
    letters = m.group(1).upper()
    for n in (2, 1):  # longest prefix first: QC -> Q (science), PR -> PR (literature), PE -> none
        if letters[:n] in LCC_MAP:
            return LCC_MAP[letters[:n]], True
    return None, True


def ddc_subject(code):
    m = _DDC_RE.match(code.strip()) if isinstance(code, str) else None
    return DDC_MAP.get(m.group(1)) if m else None, bool(m)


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
    tags = " | ".join(t.lower() for t in doc.get("subject", []) if isinstance(t, str))
    if subject in ("science", "technology") and any(v in tags for v in VETO_SUBSTRINGS):
        return None, "fiction_tag"
    return subject, "assigned"
