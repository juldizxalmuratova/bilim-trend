"""Deterministic cohort selection (rule frozen in docs/analysis_plan.md, section 3).

Inputs are search-result docs from the discovery lists (R1 = trend list, R2 = recent list).
The SUBJECT LABEL COMES FROM CLASSIFICATION CODES (bilimtrend.subjects), never from which
query returned the work, so one work can only ever carry one subject and the
"appears in several subjects" problem is resolved by construction: a work whose codes
disagree is excluded as a 'conflict' rather than assigned arbitrarily.

Selection per subject: up to N_TREND works from the trend list, then up to N_RECENT works
from the recent list that are not already selected. Ordering is by want-to-read count
descending with the work key as tie-break, so the same input always gives the same cohort.
A missing want-to-read count sorts LAST and is never treated as zero.
"""
import hashlib
import re

from bilimtrend.subjects import assign_subject

N_TREND, N_RECENT = 100, 50
RECENT_FROM, RECENT_TO = 2020, 2026
WORK_KEY_RE = re.compile(r"^/works/OL\d+W$")


def valid_count(value):
    """True only for a real non-negative integer (bool is not a count)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def is_valid_doc(doc):
    """Value-level checks from the approval: work id format and a non-empty title."""
    key, title = doc.get("key"), doc.get("title")
    return (isinstance(key, str) and bool(WORK_KEY_RE.match(key))
            and isinstance(title, str) and bool(title.strip()))


def is_recent(doc):
    year = doc.get("first_publish_year")
    return (isinstance(year, int) and not isinstance(year, bool)
            and RECENT_FROM <= year <= RECENT_TO)


def _order(doc):
    w = doc.get("want_to_read_count")
    return (0, -w, doc["key"]) if valid_count(w) else (1, 0, doc["key"])


def _eligible(docs, subject):
    seen, out = set(), []
    for d in sorted((d for d in docs if is_valid_doc(d)), key=_order):
        if d["key"] in seen:
            continue
        seen.add(d["key"])
        if assign_subject(d)[0] == subject:
            out.append(d)
    return out


def select_subject_cohort(trend_docs, recent_docs, subject,
                          n_trend=N_TREND, n_recent=N_RECENT):
    """Return [(work_key, list_name)] for one subject; list_name is TREND or RECENTWANT."""
    chosen, taken = [], set()
    for d in _eligible(trend_docs, subject)[:n_trend]:
        chosen.append((d["key"], "TREND"))
        taken.add(d["key"])
    added = 0
    for d in _eligible([d for d in recent_docs if is_recent(d)], subject):
        if added >= n_recent:
            break
        if d["key"] not in taken:
            chosen.append((d["key"], "RECENTWANT"))
            taken.add(d["key"])
            added += 1
    return chosen


def cohort_fingerprint(members):
    """SHA-256 of the sorted membership, recorded when the cohort is frozen."""
    body = "\n".join(f"{subject}|{key}|{lst}" for subject, key, lst in sorted(members))
    return hashlib.sha256(body.encode("utf-8")).hexdigest()


def drop_cross_subject_duplicates(members, subject_order):
    """Enforce one subject per work across the whole cohort (approval requirement 3).

    Safety net: assign_subject() is deterministic per work, so collisions should not occur;
    if one ever does (e.g. the same key returned with different fields) the subject that
    comes first in `subject_order` keeps the work, and the drop is reported, never silent.
    Returns (kept, dropped) where each item is (subject, key, list_name).
    """
    rank = {s: i for i, s in enumerate(subject_order)}
    kept, dropped, seen = [], [], set()
    for m in sorted(members, key=lambda m: (rank[m[0]], 0 if m[2] == "TREND" else 1, m[1])):
        (dropped if m[1] in seen else kept).append(m)
        seen.add(m[1])
    return kept, dropped
