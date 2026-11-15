from bilimtrend.cohort import (cohort_fingerprint, is_recent, is_valid_doc,
                               select_subject_cohort, valid_count)


def sci(n, want=10, year=2000, **kw):
    """Synthetic science work (TEST FIXTURE ONLY, never used for findings)."""
    d = {"key": f"/works/OL{n}W", "title": f"Work {n}", "ddc": ["530"],
         "want_to_read_count": want, "first_publish_year": year}
    d.update(kw)
    return d


def test_valid_count_distinguishes_zero_from_missing_and_bad_values():
    assert valid_count(0) is True and valid_count(7) is True
    assert not valid_count(None) and not valid_count(-1) and not valid_count(2.0)
    assert not valid_count("5") and not valid_count(True)


def test_invalid_ids_and_empty_titles_are_rejected():
    assert is_valid_doc(sci(1))
    assert not is_valid_doc(sci(1, key="/books/OL1M"))
    assert not is_valid_doc(sci(1, title="   "))
    assert not is_valid_doc({"title": "no key"})


def test_cohort_is_ordered_by_want_to_read_with_key_tiebreak():
    docs = [sci(3, want=5), sci(2, want=9), sci(1, want=9)]
    got = select_subject_cohort(docs, [], "science", n_trend=3)
    assert [k for k, _ in got] == ["/works/OL1W", "/works/OL2W", "/works/OL3W"]


def test_missing_count_sorts_last_and_is_not_treated_as_zero():
    docs = [sci(1, want=None), sci(2, want=0), sci(3, want=4)]
    got = select_subject_cohort(docs, [], "science", n_trend=3)
    assert [k for k, _ in got] == ["/works/OL3W", "/works/OL2W", "/works/OL1W"]


def test_duplicates_and_other_subjects_are_removed():
    lit = {"key": "/works/OL9W", "title": "A novel", "ddc": ["823"], "want_to_read_count": 99}
    docs = [sci(1), sci(1), lit]
    got = select_subject_cohort(docs, [], "science")
    assert got == [("/works/OL1W", "TREND")]


def test_recent_list_only_adds_recent_works_not_already_selected():
    trend = [sci(1, year=2021, want=50), sci(2, year=1990, want=40)]
    recent = [sci(1, year=2021, want=50), sci(3, year=2022, want=30), sci(4, year=2005, want=99),
              sci(5, year=None, want=20)]
    got = select_subject_cohort(trend, recent, "science", n_trend=2, n_recent=5)
    assert got == [("/works/OL1W", "TREND"), ("/works/OL2W", "TREND"), ("/works/OL3W", "RECENTWANT")]
    assert is_recent(sci(9, year=2020)) and not is_recent(sci(9, year=2019))
    assert not is_recent(sci(9, year=2027)) and not is_recent(sci(9, year=None))


def test_caps_are_respected():
    trend = [sci(i, want=1000 - i) for i in range(1, 30)]
    recent = [sci(100 + i, year=2023, want=500 - i) for i in range(1, 30)]
    got = select_subject_cohort(trend, recent, "science", n_trend=10, n_recent=4)
    assert sum(1 for _, lst in got if lst == "TREND") == 10
    assert sum(1 for _, lst in got if lst == "RECENTWANT") == 4


def test_fingerprint_is_order_independent_and_changes_with_membership():
    a = [("science", "/works/OL1W", "TREND"), ("history", "/works/OL2W", "RECENTWANT")]
    assert cohort_fingerprint(a) == cohort_fingerprint(list(reversed(a)))
    assert cohort_fingerprint(a) != cohort_fingerprint(a[:1])


def test_cross_subject_duplicate_is_dropped_deterministically_and_reported():
    from bilimtrend.cohort import drop_cross_subject_duplicates
    members = [("history", "/works/OL1W", "TREND"), ("science", "/works/OL1W", "TREND"),
               ("science", "/works/OL2W", "RECENTWANT")]
    kept, dropped = drop_cross_subject_duplicates(members, ("science", "technology", "history", "literature"))
    assert ("science", "/works/OL1W", "TREND") in kept and len(kept) == 2
    assert dropped == [("history", "/works/OL1W", "TREND")]
    k2, d2 = drop_cross_subject_duplicates(list(reversed(members)), ("science", "technology", "history", "literature"))
    assert sorted(k2) == sorted(kept) and d2 == dropped      # input order does not matter
