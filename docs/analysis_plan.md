# BilimTrend analysis plan (pre-collection freeze)

> **DRAFT for the student to review and own.** Every threshold below is a default chosen
> before seeing any assessed data. You must be able to justify each one in the viva.
> Commit this file **before the first assessed snapshot**, then record its commit hash in
> the evidence register. After that, any change needs written Module Leader approval and
> a dated entry in `docs/decision_log.md`.
>
> Source of requirements: Module Leader approval email, 10 Nov 2026 (items 1-6).

## 1. Scope and measures

| Item | Decision |
|---|---|
| Unit of analysis | one Open Library **work** (key `/works/OL<digits>W`) |
| Observation | one validated work-level snapshot on one collection day |
| **Primary reader-count field** | `want_to_read_count` |
| Descriptive-only fields | `currently_reading_count`, `already_read_count`, `edition_count` |
| Missing vs zero | A valid integer `0` is a real zero. `null`, absent, malformed, negative or failed-request values are **missing** and are never converted to zero. Records failing value checks go to quarantine with a reason. |
| Claims | Conclusions concern **this Open Library cohort only**. Counts are platform signals, not sales, loans or demand. No causal claims. |

## 2. Collection calendar

* Window: **16 Nov to 7 Dec 2026 inclusive = 22 collection days** (21 day-to-day changes). Report deadline 14 Dec.
* A *collection day* is the **UTC date**. Scheduled run: **03:00 UTC** (08:00 Tashkent), leaving about 21 hours for retries before the day ends.
* One analytical snapshot per work per day. Preference order: scheduled run first, then earliest valid observation. All attempts, retries and failures are kept as raw evidence.
* Follow-up uses the R3 batch lookup (at most 50 IDs per request) for the **frozen** cohort, including works that have left the ranked lists.
* Source rules: identifying `User-Agent` with contact email, batch requests, response caching, a pause between requests, no bulk harvesting.
* The window is **not extended automatically**. If a run is missed, record it and continue.

## 3. Cohort rule (frozen)

1. **Subject label comes from classification codes, not from the query** (`bilimtrend.subjects.assign_subject`, rule v2): LCC and DDC are read as shares of parseable codes with `MIN_SHARE = 0.6`. Disagreement between LCC and DDC means **conflict, excluded**. Fiction-like tags veto science/technology only; "nonfiction" variants never veto.
2. **Works in several subjects:** a work has exactly one label by construction. If a collision ever occurs, `drop_cross_subject_duplicates` keeps the first subject in the order science, technology, history, literature and **reports** the drop.
3. **Selection per subject:** up to **100** from the trend list, then up to **50** recent works (first publication year 2020-2026) not already chosen. Ordering is `want_to_read_count` descending, ties broken by work key; missing counts sort last.
4. **Targets:** 150 per subject (600 total). **Minimum:** 125 per subject and 500 total.
5. **Fallback ladder if a subject is short** (stop at the first step that fixes it):
   1. fetch more pages (up to 500 works per query);
   2. fill from the trend list when the recent pool is short, and report the real composition;
   3. accept the approved minimum (125 / 500);
   4. below the minimum: **contact the Module Leader before collecting**.
6. **Freeze:** write `data/cohort/cohort_frozen.csv`, compute `cohort_fingerprint`, put the fingerprint and commit hash in the first collection log. Membership never changes afterwards.
7. **Report three numbers separately:** unique works, collection coverage (valid snapshots / works x days), usable forecast examples.

## 4. Growth and persistence definitions

* Daily growth `g(w,t) = c(w,t) - c(w,t-1)` for consecutive UTC days, **only if both snapshots are valid**; otherwise `g` is missing. Negative growth is kept (users can remove items).
* **Relative daily growth** `r(w,t) = log(1 + c(w,t)) - log(1 + c(w,t-1))` (valid pairs only). Needed because the probe (15 Nov) showed counts differ by roughly 10x between subjects (median want-to-read about 1,300 for literature vs about 100 for technology), so absolute change mostly measures popularity, not trend.
* Work-level means: `gbar(w)` = mean of valid `g` (absolute); `rbar(w)` = mean of valid `r` (relative).
* **Eligible work** for work-level tests: at least **17 of 21** valid day-pairs (80% coverage).
* **Persistent grower:** `g > 0` on at least **60%** of its valid day-pairs **and** net change `c(last) - c(first) >= 5`. Sensitivity at 50% and 70% (section 7).

## 5. Forecast design (primary task: one day ahead)

* **Target** at origin `t`: `y = c(w,t+1) - c(w,t)`.
* **Maximum feature lookback: 3 days.** Features at origin `t`: `g(t)`, `g(t-1)`, `g(t-2)`, `log1p(c(t))`, `edition_count`, recent-work flag, subject indicator. Nothing after `t` is used.
* Origins run 19 Nov to 6 Dec (18 per work). Counts below are before missing-data exclusions:

| Split | Origins | Outcomes land |
|---|---|---|
| Train | 19 Nov to 28 Nov (10) | 20 Nov to 29 Nov |
| Validation | 29 Nov to 2 Dec (4) | 30 Nov to 3 Dec |
| **Test** | 3 Dec to 6 Dec (4) | 4 Dec to 7 Dec |

* **Model-selection freeze:** after the 3 Dec snapshot. Choose hyperparameters on validation (fit on train only), refit **once** on train+validation (outcomes all received by 3 Dec), commit tag `model-freeze` with its hash. No later refit.
* **Prediction archive:** each day, write predictions for that day's origin to `predictions/` and commit **before** the next snapshot. Test outcomes are never used for selection.
* **Models:** Ridge, Random Forest. **Baselines:** zero growth; previous growth (`g(t)`).
* Scaling and any clipping thresholds are fitted on training data only. Forecasts are compared on the **identical eligible origins** (all four models have a prediction and the outcome is valid).
* **Metrics:** MAE and RMSE (primary: MAE). Secondary: MAE restricted to works with non-zero actual change. Uncertainty: 95% CI by **cluster bootstrap over works** (repeated origins per work are not independent), on the paired MAE difference versus each baseline.
* **Seven-day target** `c(t+7) - c(t)` is supplementary: origins 19-30 Nov only. Reported as a descriptive pilot unless enough mature outcomes exist.
* If the zero-growth baseline wins, report that as the finding. Model improvement is not required.

## 6. Statistical hypotheses (significance level alpha = 0.05, two-sided)

**Primary hypothesis H1.** Mean **relative** daily growth of `want_to_read_count` per work differs among the four subjects.
* Data: one value per eligible work, `rbar(w)` (absolute `gbar(w)` is reported as a sensitivity analysis, not the primary). **Using one value per work is how repeated observations are handled.**
* Test: Welch ANOVA. Effect size: omega-squared with a bootstrap CI. Post-hoc: Games-Howell with Holm adjustment.
* Assumption checks: group sizes, variance ratio, skewness. Sensitivity: Kruskal-Wallis with Dunn, and absolute growth `gbar(w)`.

**Secondary questions** (Holm correction across this family, alpha = 0.05):
* RQ1 recent (2020+) vs older works: Welch t-test, Cohen's d (or Hedges' g) with CI, Mann-Whitney as sensitivity.
* RQ3 edition count vs growth: Spearman as primary (counts are skewed), Pearson on log scale as supplementary.
* RQ4 subject vs persistent-grower status: chi-square; exact or Monte Carlo if any expected cell count is below 5; Cramer's V.

## 7. Pre-specified robustness checks (at least three)

1. **Growth definition:** relative (primary) vs absolute change.
2. **Coverage rule:** eligibility at 17 pairs vs 12 pairs vs all works with at least 1 pair.
3. **Extreme values:** with vs without the top 1% of works by starting count (or winsorised at 99%).
4. **Persistence threshold:** 50% / 60% / 70%.

Report whether each conclusion (direction, significance, effect size) is stable.

## 8. Known risks (state them honestly in the report)

* Recent works have low counts (probe 15 Nov: pooled recent median want-to-read about 2 for science, 5 for technology, 6 for history, 120 for literature). Many will show **no change** day to day, which limits power and favours the zero-growth baseline. Check the counts of the 50 selected recent works per subject before freezing.
* Most works may show **zero** one-day change, so the zero-growth baseline can be hard to beat. Not a failure; report it.
* Recent works often lack classification codes; the recent pool may be thin. Handled by the fallback ladder.
* 18 origins per work come from 22 days; origins of the same work are correlated.
* Open Library counts can have reporting lag or be edited by users; treat day-to-day changes as noisy indicators.
* GitHub Actions scheduled runs can be delayed or skipped; keep the manual recovery procedure.

## 9. Change control

After the freeze commit, a change needs: (a) written Module Leader approval for material changes, (b) a linked GitHub issue, (c) a dated `docs/decision_log.md` entry, (d) mention in the report.

## 10. Pre-freeze check (15 Nov 2026, probe run 20261115T084420Z)
Selected cohort want-to-read counts: recent works median 23-29 (science, technology, history; minimum 17) and about 615 (literature); trend works median about 190-290 (literature about 3,465). No selected work had a count of 5 or below. Evidence: `feasibility/runs/20261115T084420Z/cohort_counts_check.txt`.

## 11. Amendment 1 (15 Nov 2026, before any assessed snapshot)
- Status: this plan is FROZEN. The "DRAFT" banner at the top is superseded. Freeze commit: 5ecab933ce37ab9fa73bbe1d2a584a6030313404.
- Section 3.3: the TREND group means the highest want-to-read counts among code-matched candidates. It is not Open Library's trending sort. The report calls it "most-wanted".
- Section 4: persistent grower = g > 0 on at least 60% of valid day-pairs AND net relative change (c_last - c_first) / c_first >= 2%. This replaces the absolute net change of 5, which mostly measures subject scale.
- Section 6: Games-Howell p-values are used as they are. No additional Holm step.
- Section 2: scheduled run is 03:17 UTC. Day 1 (16 Nov) is a manual run directly after the cohort freeze. The first scheduled run is 17 Nov.

## 12. Amendment 2 (16 Nov 2026, during collection)
- Section 2: collection attempts run at 03:17, 11:17 and 19:47 UTC. A later attempt does nothing if that UTC day already has a successful run (coverage >= 95%). The 03:17 run remains the main run. All three are labelled "scheduled", and the one-snapshot-per-day rule (scheduled first, then earliest valid observation) is unchanged.
- Section 2: scheduled runs stop after 2026-12-07 UTC (approval item 2). No manual run is made into data/raw after that day.
- Reason: GitHub scheduled runs can start late or be skipped, and a lost day costs forecast origins.

## Amendment 4 (2 Dec 2026, before the model freeze; no test outcome exists yet)

1. Added robustness check: restrict growth pairs to consecutive snapshots whose actual elapsed time (from run_summary started_utc) is 20 to 28 hours. Reason: GitHub started some scheduled runs late (observed gaps 12.9 to 34.6 h; 13 of the first 15 pairs fall inside 20 to 28 h).
2. The primary metric is unchanged (MAE). RMSE and MAE on non-zero changes are supporting metrics only.
3. Procedure: `python -m bilimtrend.protocol select-freeze` after the 3 Dec snapshot; each test origin's predictions are committed as predictions/pred_<origin>.csv before the next snapshot is collected; `evaluate` runs once after the 7 Dec snapshot.
4. Any analysis added after the freeze is labelled post-hoc/exploratory and does not replace the pre-registered results.
