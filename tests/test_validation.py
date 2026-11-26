from bilimtrend.validation import (
    check_descending, normalise_work_id, reconcile_ids, validate_count,
    validate_work_doc, validate_year)

GOOD = {"key": "/works/OL45804W", "title": "Fantastic Mr Fox", "first_publish_year": 1970,
        "want_to_read_count": 120, "currently_reading_count": 3,
        "already_read_count": 40, "edition_count": 55}


def test_valid_record_passes():
    v = validate_work_doc(GOOD)
    assert v["status"] == "valid" and v["work_id"] == "OL45804W" and not v["missing"]


def test_zero_is_valid_and_not_missing():
    r = validate_count(0)
    assert r.status == "ok" and r.value == 0


def test_null_and_absent_are_missing_not_zero():
    assert validate_count(None).status == "missing"
    doc = {k: v for k, v in GOOD.items() if k != "want_to_read_count"}
    v = validate_work_doc(doc)
    assert v["want_to_read_count"] is None and "want_to_read_count" in v["missing"]
    assert v["status"] == "valid"


def test_negative_string_float_bool_counts_invalid():
    for bad in (-1, "12", 3.5, True):
        assert validate_count(bad).status == "invalid"


def test_invalid_id_and_empty_title_quarantined():
    assert validate_work_doc({**GOOD, "key": "/works/XYZ"})["status"] == "quarantine"
    assert validate_work_doc({**GOOD, "title": "   "})["status"] == "quarantine"


def test_year_range_boundaries():
    assert validate_year(1399).status == "invalid"
    assert validate_year(1400).status == "ok"
    assert validate_year(3000).status == "invalid"


def test_normalise_work_id():
    assert normalise_work_id("/works/OL1W") == "OL1W"
    assert normalise_work_id(None) is None


def test_r3_audit_detects_five_replaced_by_one_unrelated():
    # The exact failure the Module Leader described on 4 Nov.
    requested = ["OL1W", "OL2W", "OL3W", "OL4W", "OL5W"]
    audit = reconcile_ids(requested, ["OL999W"])
    assert not audit["ok"]
    assert audit["missing"] == requested and audit["unexpected"] == ["OL999W"]


def test_r3_audit_detects_duplicates_and_passes_exact_match():
    assert reconcile_ids(["OL1W", "OL2W"], ["OL1W", "OL1W", "OL2W"])["duplicates"] == ["OL1W"]
    assert reconcile_ids(["OL1W", "OL2W"], ["OL2W", "OL1W"])["ok"]


def test_sort_diagnostic_needs_two_valid_values():
    assert check_descending([], validate_year)["verdict"] == "INCONCLUSIVE"
    assert check_descending([2020], validate_year)["verdict"] == "INCONCLUSIVE"
    assert check_descending([2020, None], validate_year)["verdict"] == "INCONCLUSIVE"


def test_sort_diagnostic_verdicts_and_missing_reported_separately():
    r = check_descending([2024, None, 2022, 2020], validate_year)
    assert r["verdict"] == "DESCENDING" and r["n_missing_or_invalid"] == 1
    assert check_descending([2020, 2024], validate_year)["verdict"] == "NOT_DESCENDING"


def test_check_descending_separates_missing_and_invalid_and_reports_raw_order():
    # real case from run 20261115T072103Z: far-future years returned by sort=new
    years = [2542, 2037, 2036, 2036, 2035, None, 2034]
    r = check_descending(years, validate_year)
    assert r["verdict"] == "INCONCLUSIVE"
    assert r["n_valid"] == 0
    assert r["n_missing"] == 1
    assert r["n_invalid"] == 6
    assert r["raw_order"] == "DESCENDING"


def test_raw_order_detects_unsorted_valid_years():
    r = check_descending([2020, 2024, 2022], validate_year)
    assert r["verdict"] == "NOT_DESCENDING"
    assert r["raw_order"] == "NOT_DESCENDING"
    assert r["n_missing"] == 0 and r["n_invalid"] == 0
