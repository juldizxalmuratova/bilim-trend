from bilimtrend.subjects import assign_subject

# Excerpt of a REAL Open Library response (work OL362427W) for testing only.
ROMEO = {
    "key": "/works/OL362427W", "title": "Romeo and Juliet",
    "ddc": ["822.3", "741.5973", "822.3303", "792.95", "822.332", "823.338", "822.33", "823.33"],
    "lcc": ["PR-2831.00000000.A1 1994"] * 20 + ["PR-2831.00000000.A2 S5", "PE-1128.00000000.A2 R66 2008",
            "PQ-0035.00000000 P491 122", "PN-6728.00000000", "JX-0027.00000000.F7 No. 88"],
    "subject": ["Drama", "Fiction", "Literature", "History", "Science", "Shakespeare"],
}


def test_romeo_and_juliet_is_literature_despite_science_tag():
    assert assign_subject(ROMEO) == ("literature", "assigned")


def test_stray_tag_alone_does_not_assign_anything():
    assert assign_subject({"subject": ["Science"]}) == (None, "unclassified")


def test_science_fiction_vetoed_for_science():
    doc = {"lcc": ["Q-0175.0000"], "ddc": ["500"], "subject": ["Science fiction"]}
    assert assign_subject(doc) == (None, "fiction_tag")


def test_lcc_and_ddc_conflict_is_excluded():
    assert assign_subject({"lcc": ["QA-0076.0"], "ddc": ["940.5"]}) == (None, "conflict")


def test_valid_science_work_assigned():
    assert assign_subject({"lcc": ["QC-0021.0", "QC-0021.2"], "ddc": ["530"],
                           "subject": ["Physics"]}) == ("science", "assigned")


def test_language_class_is_not_literature_and_us_history_is_history():
    assert assign_subject({"lcc": ["PE-1128.0"]})[0] is None
    assert assign_subject({"lcc": ["E-0185.0"]})[0] == "history"


def test_one_stray_class_does_not_flip_a_work():
    assert assign_subject({"lcc": ["QC-1.0"] * 9 + ["D-1.0"]})[0] == "science"


# ---- strings copied from the real feasibility run 20261115T072103Z ----
def test_real_single_letter_lcc_with_double_hyphen_is_parsed():
    # "How the World Really Works": lcc Q-- (science), no ddc. Was wrongly unclassified.
    assert assign_subject({"lcc": ["Q--0175.50000000.S578 2022", "Q--0173.00000000"]}) == ("science", "assigned")
    assert assign_subject({"lcc": ["E--0906.00000000.O23 A3 2006", "E--0902.00000000"]})[0] == "history"
    assert assign_subject({"lcc": ["T--0014.50000000.C62 1996"]})[0] == "technology"


def test_juvenile_ddc_prefix_and_fic_marker():
    assert assign_subject({"ddc": ["811.3", "811.32", "j811.3"]})[0] == "literature"
    assert assign_subject({"ddc": ["[Fic]"]}) == (None, "unclassified")


def test_business_and_medicine_codes_are_not_technology():
    assert assign_subject({"lcc": ["HD-0069.0", "HD-0069.1"], "ddc": ["658.404"]})[0] is None


def test_score_assignments_separates_no_codes_from_other_reasons():
    from bilimtrend.subjects import score_assignments
    docs = [{"lcc": ["QC-1.0"]}, {"lcc": ["PR-1.0"]}, {}, {"lcc": ["HD-1.0"]}]
    c = score_assignments(docs, "science")
    assert (c["agree"], c["other_subject"], c["no_codes"], c["unclassified"]) == (1, 1, 1, 1)


def test_computing_is_technology_not_science():
    assert assign_subject({"lcc": ["QA-0076.73.P98 B7 2019"], "ddc": ["005.133"]}) == ("technology", "assigned")
    assert assign_subject({"lcc": ["QA-0076.0"]})[0] == "technology"
    assert assign_subject({"lcc": ["QA-0039.0"]})[0] == "science"   # maths stays science


def test_ddc_range_boundaries():
    from bilimtrend.subjects import ddc_subject
    assert ddc_subject("004")[0] == "technology" and ddc_subject("006.3")[0] == "technology"
    assert ddc_subject("610")[0] is None and ddc_subject("630")[0] is None
    assert ddc_subject("620.1")[0] == "technology" and ddc_subject("629.8")[0] == "technology"
    assert ddc_subject("599.9")[0] == "science" and ddc_subject("500")[0] == "science"


# ---- veto must not fire on non-fiction tags (real tags from probe run 20261115T081752Z) ----
def test_nonfiction_tags_do_not_veto_real_science_books():
    for tags, ddc in [(["nyt:audio-nonfiction=2018-04-08"], ["523.1", "530.11"]),   # A Brief History of Time
                      (["Nonfiction"], ["540.7", "540"]),                           # Chemistry
                      (["Children's non-fiction"], ["570", "574"]),                 # Biology
                      (["non fiction"], ["591.5", "576.5"]),                        # The Selfish Gene
                      (["Spanish: Adult Nonfiction"], ["574.87328", "574.191"])]:
        assert assign_subject({"ddc": ddc, "subject": tags}) == ("science", "assigned"), tags


def test_real_fiction_tags_still_veto():
    assert assign_subject({"ddc": ["581", "582"], "subject": ["Juvenile fiction", "Flowers, fiction"]}) == (None, "fiction_tag")
    assert assign_subject({"ddc": ["500"], "subject": ["Fiction, general", "Science Fiction"]}) == (None, "fiction_tag")


def test_veto_uses_whole_words_not_substrings():
    assert assign_subject({"ddc": ["530"], "subject": ["Displays", "Playstation"]}) == ("science", "assigned")


# ---- code-review finding 2026-11-15: LCC T subclasses that are not technology ----
def test_home_economics_photography_handicrafts_are_not_technology():
    assert assign_subject({"lcc": ["TX-0714.0"], "ddc": ["641.5"]}) == (None, "unclassified")   # cookbook
    assert assign_subject({"lcc": ["TR-0145.0"]})[0] is None                                   # photography
    assert assign_subject({"lcc": ["TT-0820.0"]})[0] is None                                   # handicrafts


def test_engineering_classes_inside_t_are_still_technology():
    for code in ("TA-0145.0", "TK-5105.0", "TJ-0211.0", "TP-0155.0", "T--0014.5"):
        assert assign_subject({"lcc": [code]})[0] == "technology", code
