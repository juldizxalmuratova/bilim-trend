"""Value-level validation shared by the feasibility check and the collector.

Core rule (Module Leader, 4 Nov): a valid zero is NOT the same as missing.
  * absent key or None  -> status "missing"  (value None, never converted to 0)
  * wrong type/negative -> status "invalid"
  * int >= 0            -> status "ok"       (0 is a genuine count)
"""
import re
from dataclasses import dataclass
from datetime import date
from typing import Any, Iterable, Optional

WORK_ID_RE = re.compile(r"^OL[0-9]+W$")
MIN_PLAUSIBLE_YEAR = 1400  # documented range; first-publication years below this are suspect
COUNT_FIELDS = ("want_to_read_count", "currently_reading_count",
                "already_read_count", "edition_count")


def max_plausible_year() -> int:
    return date.today().year + 1


@dataclass(frozen=True)
class FieldResult:
    status: str            # "ok" | "missing" | "invalid"
    value: Optional[int]
    reason: str = ""


def normalise_work_id(key: Any) -> Optional[str]:
    """'/works/OL123W' -> 'OL123W'; returns None if not a string."""
    if not isinstance(key, str):
        return None
    return key.rsplit("/", 1)[-1]


def is_valid_work_id(work_id: Any) -> bool:
    return isinstance(work_id, str) and bool(WORK_ID_RE.match(work_id))


def validate_count(value: Any) -> FieldResult:
    if value is None:
        return FieldResult("missing", None, "null or absent")
    if isinstance(value, bool) or not isinstance(value, int):
        return FieldResult("invalid", None, f"not an integer: {value!r}")
    if value < 0:
        return FieldResult("invalid", None, f"negative: {value}")
    return FieldResult("ok", value)


def validate_year(value: Any) -> FieldResult:
    if value is None:
        return FieldResult("missing", None, "null or absent")
    if isinstance(value, bool) or not isinstance(value, int):
        return FieldResult("invalid", None, f"not an integer: {value!r}")
    if not (MIN_PLAUSIBLE_YEAR <= value <= max_plausible_year()):
        return FieldResult("invalid", None, f"outside plausible range: {value}")
    return FieldResult("ok", value)


def validate_title(value: Any) -> FieldResult:
    if value is None:
        return FieldResult("missing", None, "null or absent")
    if not isinstance(value, str) or not value.strip():
        return FieldResult("invalid", None, "empty or non-string title")
    return FieldResult("ok", None)


def validate_work_doc(doc: dict) -> dict:
    """Validate one search.json doc.

    Returns a dict with: work_id, title, first_publish_year, the count fields,
    `missing` (fields that were absent/null), `issues` (invalid values) and
    `status` ("valid" | "quarantine"). A record is quarantined if the work ID is
    invalid, the title is missing/invalid, or ANY supplied value is invalid.
    Missing optional metadata stays None and is reported, never zero-filled.
    """
    issues, missing = [], []
    work_id = normalise_work_id(doc.get("key"))
    if not is_valid_work_id(work_id):
        issues.append(f"work_id: invalid {doc.get('key')!r}")

    title_res = validate_title(doc.get("title"))
    if title_res.status != "ok":
        issues.append(f"title: {title_res.reason}")

    out = {"work_id": work_id, "title": doc.get("title")}

    year_res = validate_year(doc.get("first_publish_year"))
    out["first_publish_year"] = year_res.value
    if year_res.status == "missing":
        missing.append("first_publish_year")
    elif year_res.status == "invalid":
        issues.append(f"first_publish_year: {year_res.reason}")

    for field in COUNT_FIELDS:
        res = validate_count(doc.get(field))
        out[field] = res.value
        if res.status == "missing":
            missing.append(field)
        elif res.status == "invalid":
            issues.append(f"{field}: {res.reason}")

    out["missing"] = missing
    out["issues"] = issues
    out["status"] = "quarantine" if issues else "valid"
    return out


def reconcile_ids(requested: Iterable[str], returned: Iterable[str]) -> dict:
    """R3 audit: compare requested vs returned work IDs."""
    requested, returned = list(requested), list(returned)
    req_set, ret_set = set(requested), set(returned)
    seen, dups = set(), set()
    for r in returned:
        (dups if r in seen else seen).add(r)
    missing = sorted(req_set - ret_set)
    unexpected = sorted(ret_set - req_set)
    return {
        "requested": len(requested), "returned": len(returned),
        "missing": missing, "unexpected": unexpected, "duplicates": sorted(dups),
        "ok": not (missing or unexpected or dups),
    }


def check_descending(values: Iterable[Any], validator) -> dict:
    """Order diagnostic. Needs >= 2 valid values, else INCONCLUSIVE (never 'descending').

    Missing (null/absent) and invalid (implausible/malformed) values are counted
    separately. `raw_order` tests the order of the raw integers regardless of
    plausibility, so an implausible-but-ordered list is visible as such.
    """
    values = list(values)
    results = [validator(v) for v in values]
    valid = [r.value for r in results if r.status == "ok"]
    n_missing = sum(1 for r in results if r.status == "missing")
    n_invalid = sum(1 for r in results if r.status == "invalid")
    raw = [v for v in values if isinstance(v, int) and not isinstance(v, bool)]
    if len(valid) < 2:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "DESCENDING" if all(a >= b for a, b in zip(valid, valid[1:])) else "NOT_DESCENDING"
    if len(raw) < 2:
        raw_order = "INCONCLUSIVE"
    else:
        raw_order = "DESCENDING" if all(a >= b for a, b in zip(raw, raw[1:])) else "NOT_DESCENDING"
    return {"verdict": verdict, "n_valid": len(valid), "n_missing": n_missing,
            "n_invalid": n_invalid, "n_missing_or_invalid": n_missing + n_invalid,
            "raw_order": raw_order}
