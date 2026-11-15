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
