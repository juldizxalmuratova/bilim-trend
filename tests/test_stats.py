"""Tests for bilimtrend.stats on synthetic data (no network, no database)."""
import json
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest
from scipy import stats as sps

from bilimtrend import stats as S
from bilimtrend.panel import SUBJECTS

FIRST = date(2026, 11, 16)


def synth_panel(n_per=40, days=22, seed=1, rates=(0.2, 0.5, 1.0, 3.0), drop=()):
    """Long panel like panel.load_panel: one row per (work, day). drop = [(work_key, day_offset)]."""
    rng = np.random.default_rng(seed)
    rows = []
    for si, s in enumerate(SUBJECTS):
        for i in range(n_per):
            key = f"/works/OL{si}{i:03d}W"
            c = int(rng.integers(20, 400))
            for d in range(days):
                if (key, d) not in drop:
                    rows.append({"day": FIRST + timedelta(d), "work_key": key, "subject": s,
                                 "list_name": "TREND" if i < n_per * 2 // 3 else "RECENTWANT",
                                 "count": c, "edition_count": float(rng.integers(1, 80)),
                                 "first_publish_year": float(2021 if i % 3 == 0 else 1990)})
                c += int(rng.poisson(rates[si]))
    return pd.DataFrame(rows)


def test_pairs_missing_is_never_zero():
    key = "/works/OL0005W"
    p = synth_panel(drop=[(key, 10)])
    pairs = S.daily_pairs(p)
    mine = pairs[pairs["work_key"] == key]
    assert len(mine) == 21 - 2                       # the gap removes the pair into and out of day 10
    assert FIRST + timedelta(10) not in set(mine["day"])
    assert FIRST + timedelta(11) not in set(mine["day"])


def test_relative_growth_is_log1p_difference():
    p = pd.DataFrame({"day": [FIRST, FIRST + timedelta(1)], "work_key": ["/works/OL1W"] * 2,
                      "subject": ["science"] * 2, "list_name": ["TREND"] * 2, "count": [9.0, 99.0],
                      "edition_count": [1.0, 1.0], "first_publish_year": [2000.0, 2000.0]})
    pairs = S.daily_pairs(p)
    assert pairs.loc[0, "g"] == 90
    assert pairs.loc[0, "r"] == pytest.approx(np.log(100) - np.log(10))


def test_zero_is_a_real_zero_and_negative_is_kept():
    p = pd.DataFrame({"day": [FIRST + timedelta(i) for i in range(3)], "work_key": ["/works/OL1W"] * 3,
                      "subject": ["science"] * 3, "list_name": ["TREND"] * 3, "count": [10.0, 10.0, 8.0],
                      "edition_count": [1.0] * 3, "first_publish_year": [2000.0] * 3})
    pairs = S.daily_pairs(p).sort_values("day")
    assert list(pairs["g"]) == [0.0, -2.0]


def test_eligibility_uses_pair_count():
    p = synth_panel(n_per=6, drop=[("/works/OL0001W", d) for d in (3, 7, 11, 15)])
    wt = S.work_table(p, min_pairs=17).set_index("work_key")
    assert not wt.loc["/works/OL0001W", "eligible"]   # 21 - 8 pairs = 13
    assert wt.loc["/works/OL0002W", "eligible"]
    assert wt.loc["/works/OL0001W", "n_pairs"] == 13


def _one_work(counts):
    return pd.DataFrame({"day": [FIRST + timedelta(i) for i in range(len(counts))],
                         "work_key": ["/works/OL9W"] * len(counts), "subject": ["science"] * len(counts),
                         "list_name": ["TREND"] * len(counts), "count": [float(c) for c in counts],
                         "edition_count": [1.0] * len(counts), "first_publish_year": [2000.0] * len(counts)})


def test_persistent_grower_needs_share_and_relative_net_change():
    up = S.work_table(_one_work(range(100, 117)), min_pairs=1)
    assert bool(up.loc[0, "persistent"])                       # +1 every day, net +16%
    flat = S.work_table(_one_work([100] * 17), min_pairs=1)
    assert not bool(flat.loc[0, "persistent"])
    tiny = S.work_table(_one_work(range(1000, 1017)), min_pairs=1)
    assert tiny.loc[0, "share_pos"] == 1.0 and not bool(tiny.loc[0, "persistent"])   # net +1.6% < 2%
    assert bool(S.work_table(_one_work(range(1000, 1017)), min_pairs=1, rel_change=0.01).loc[0, "persistent"])


def test_zero_start_count_is_never_persistent():
    wt = S.work_table(_one_work([0, 1, 2, 3, 4]), min_pairs=1)
    assert np.isnan(wt.loc[0, "net_rel_change"]) and not bool(wt.loc[0, "persistent"])


def test_holm_known_values():
    assert S.holm([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])
    assert S.holm([0.5]) == pytest.approx([0.5])


def test_welch_anova_two_groups_is_t_squared():
    rng = np.random.default_rng(3)
    a, b = rng.normal(0, 1, 40), rng.normal(0.5, 3, 25)
    t = sps.ttest_ind(a, b, equal_var=False)
    w = S.welch_anova([a, b])
    assert w["F"] == pytest.approx(t.statistic ** 2)
    assert w["p"] == pytest.approx(t.pvalue)


def test_welch_anova_power_and_type_one_error():
    rng = np.random.default_rng(4)
    diff = S.welch_anova([rng.normal(m, 1, 60) for m in (0, 0, 0, 1.5)])
    assert diff["p"] < 0.001
    # under the null (unequal variances, unequal n) about 5% of runs reject
    rej = [S.welch_anova([rng.normal(0, sd, n) for sd, n in ((1, 30), (2, 60), (3, 45), (1.5, 80))])["p"] < 0.05
           for _ in range(600)]
    assert 0.025 < np.mean(rej) < 0.085


def test_games_howell_two_groups_equals_welch_t():
    rng = np.random.default_rng(5)
    a, b = rng.normal(0, 1, 30), rng.normal(1, 2, 45)
    gh = S.games_howell({"a": a, "b": b})
    assert gh.loc[0, "p"] == pytest.approx(sps.ttest_ind(a, b, equal_var=False).pvalue, rel=1e-4)


def test_dunn_two_groups_equals_kruskal_with_ties():
    a = np.array([0, 0, 0, 1, 2, 0, 0, 3, 0, 0], float)
    b = np.array([0, 1, 1, 2, 5, 0, 4, 3, 1, 2], float)
    d = S.dunn({"a": a, "b": b})
    assert d.loc[0, "p"] == pytest.approx(sps.kruskal(a, b).pvalue, rel=1e-6)


def test_omega_squared_sanity_and_ci():
    rng = np.random.default_rng(6)
    same = [rng.normal(0, 1, 100) for _ in range(4)]
    strong = [rng.normal(m, 1, 100) for m in (0, 0, 0, 3)]
    assert abs(S.omega_squared(same)) < 0.03
    assert S.omega_squared(strong) > 0.3
    lo, hi = S.omega_squared_ci(strong, n_boot=300)
    assert lo < S.omega_squared(strong) < hi


def test_h1_runs_and_finds_planted_subject_effect():
    wt = S.work_table(synth_panel(n_per=60))
    summ, tab, gh, dn = S.h1_test(wt, "r_bar", n_boot=200)
    assert summ["significant"] and summ["p"] < 0.001
    assert summ["ordering"][0] == "literature"          # highest planted rate
    assert len(tab) == 4 and len(gh) == 6 and len(dn) == 6
    assert summ["n_eligible"] == 240


def test_secondary_family_has_holm():
    wt = S.work_table(synth_panel(n_per=60))
    df, tab = S.secondary_family(wt)
    assert list(df["question"].str[:3]) == ["RQ1", "RQ3", "RQ4"]
    assert (df["p_holm"] >= df["p"] - 1e-12).all()


def test_rq4_small_expected_cells_uses_permutation():
    wt = pd.DataFrame({"eligible": True, "subject": ["a"] * 6 + ["b"] * 6,
                       "persistent": [True, True, False, False, False, False] + [False] * 5 + [True]})
    r, _ = S.rq4_subject_vs_persistence(wt, n_perm=500)
    assert "Monte Carlo" in r["method"] and 0 < r["p"] <= 1


def test_rq4_single_outcome_is_undefined_not_an_error():
    wt = pd.DataFrame({"eligible": True, "subject": ["a", "a", "b", "b"], "persistent": [False] * 4})
    r, _ = S.rq4_subject_vs_persistence(wt)
    assert r["method"] == "undefined" and np.isnan(r["p"])


def test_elapsed_filter_drops_irregular_pairs():
    p = synth_panel(n_per=3, days=6)
    pairs = S.daily_pairs(p)
    t0 = pd.Timestamp("2026-11-16 03:20", tz="UTC")
    times = {FIRST + timedelta(i): t0 + pd.Timedelta(days=i) for i in range(6)}
    times[FIRST + timedelta(3)] += pd.Timedelta(hours=9)          # day 3 late: gaps 33 h and 15 h
    kept = S.filter_pairs_by_elapsed(pairs, times)
    assert FIRST + timedelta(3) not in set(kept["day"])
    assert FIRST + timedelta(4) not in set(kept["day"])
    assert FIRST + timedelta(2) in set(kept["day"]) and FIRST + timedelta(5) in set(kept["day"])


def test_robustness_table_has_every_scenario_and_primary_is_stable_with_itself():
    p = synth_panel(n_per=40)
    t0 = pd.Timestamp("2026-11-16 03:20", tz="UTC")
    times = {FIRST + timedelta(i): t0 + pd.Timedelta(days=i) for i in range(22)}
    rob = S.robustness_h1(p, times, n_boot=100)
    names = " | ".join(rob["scenario"])
    for needle in ("primary", "absolute", "12 pairs", "1 pairs", "top 1%", "20-28 h"):
        assert needle in names
    assert bool(rob.loc[0, "stable_vs_primary"])
    rp = S.robustness_persistence(p)
    assert list(rp["threshold"]) == [0.5, 0.6, 0.7]


def test_snapshot_times_prefers_scheduled_then_earliest(tmp_path):
    def make(run, trigger, started):
        d = tmp_path / "2026-11-17" / run
        d.mkdir(parents=True)
        (d / "run_summary.json").write_text(json.dumps({"trigger": trigger, "started_utc": started, "run_id": run}))
        (d / "observations.csv").write_text("obs_date,work_key\n2026-11-17,/works/OL1W\n")
    make("r1", "manual", "2026-11-17T01:00:00Z")
    make("r2", "scheduled", "2026-11-17T03:20:00Z")
    make("r3", "scheduled", "2026-11-17T11:20:00Z")
    t = S.snapshot_times(tmp_path)
    assert t[date(2026, 11, 17)] == pd.Timestamp("2026-11-17T03:20:00Z")


def test_run_all_labels_partial_window_exploratory(tmp_path, monkeypatch):
    p = synth_panel(n_per=30, days=10)
    monkeypatch.setattr(S, "load_panel", lambda raw: p)
    monkeypatch.setattr(S, "snapshot_times", lambda raw: {})
    out = S.run_all("unused", tmp_path / "res", min_pairs=5, n_boot=50)
    assert out["status"].startswith("EXPLORATORY")
    assert (tmp_path / "res" / "report.txt").read_text(encoding="utf-8").startswith("STATUS: EXPLORATORY")
    for name in ("summary.json", "h1_games_howell.csv", "secondary.csv", "robustness_h1.csv", "work_level.csv"):
        assert (tmp_path / "res" / name).exists()
