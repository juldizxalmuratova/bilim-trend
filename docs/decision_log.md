# Decision log

Record each material decision when it happens: date, decision, alternatives, reason, and linked issue. Dates reflect when decisions or changes occurred, not when they were later documented.

| Date | Decision | Alternatives | Reason | Issue |
|---|---|---|---|---|
| 2026-11-13 | Validate counts so absent/null = missing, 0 = genuine zero | Treat absent as 0 | Module Leader requirement (approval email, items 1 and 3) | #6 |
| 2026-11-13 | Subject label = classification-code SHARE (LCC/DDC, >=60%); tags only veto fiction for Science/Technology; ambiguous works excluded | Trust `subject` tags / `subject_key` | Real record OL362427W (Romeo and Juliet) carries tags Science, History and Literature because work-level tags are unioned over editions; `subject_key` has the same exact "science" slug | #1 |
| 2026-11-15 | Technology = DDC 004-006, 620-629, 660-699 and LCC T plus QA 71-76; medicine, agriculture and business not mapped | Dewey 600s as a block | Dewey 658 (management) and QA76 (computing) were misclassified in feasibility data | #1 |

## Pre-freeze decisions (15 November 2026)

These decisions were made before the first assessed snapshot.

- **TREND group:** highest want-to-read counts among classification-matched candidates, not Open Library's trending sort. The report uses the term "most-wanted".
- **Persistent grower:** growth > 0 on at least 60% of valid day-pairs AND net relative change >= 2%. This replaced the superseded absolute net-change threshold of 5 because absolute change is strongly affected by subject size.
- **Statistical comparison:** Games-Howell was selected without an additional Holm adjustment.
- **Collection schedule at initial setup:** 03:17 UTC daily. Day 1 (16 November) was a manual run after the cohort freeze.
- **Preview workflow verification:** GitHub Actions was tested with the preview cohort (`feasibility/actions_test`): 600/600 valid, with all 12 batch ID audits clean. This was preview data, not assessed collection data.
- **Workflow defect:** the first Actions run failed because the cohort path was left at its default. The path was corrected, and the commit step was changed to skip when no output folder exists.
- **Historical correction:** an earlier version of this log, associated with commit `4d7f937`, incorrectly stated that the Module Leader had been informed by email on 15 November. That statement was not true at the time and is superseded by the approval record below.

## Module Leader approval

On 16 November 2026, the Module Leader was informed by email about the TREND wording and the relative persistent-grower rule. A reply received on 17 November 2026 approved these changes. The approval email is retained privately for inclusion in the report appendix.

## Collection schedule update

On 2 December 2026, the workflow configuration contained four scheduled attempts per UTC day:

- 03:17 UTC — primary attempt (08:17 Tashkent time).
- 11:17 UTC — backup attempt.
- 15:17 UTC — backup attempt.
- 19:47 UTC — backup attempt.

Backup attempts do nothing if that day's collection has already succeeded (`--skip-if-collected`). Scheduled workflows run from the repository's default branch, so the updated schedule takes effect there only after the workflow change is merged into `main`.

## Audit notes (2 December 2026)

- Query 4 (`db/queries/04_persistent_growers.sql`) initially used the superseded absolute net-change threshold. The query was corrected on 1 December 2026 after a repository audit. The correction was verified by the persistent-grower SQL test.
- Observed snapshot gaps ranged from 12.9 to 34.6 hours because GitHub Actions scheduled runs could be delayed.
- A fourth daily backup attempt was added to the collection workflow. This improves the opportunity to collect a snapshot but does not guarantee a snapshot at a fixed 24-hour interval.
- The 20–28-hour elapsed-time robustness check is documented in the analysis plan but was not implemented in the inspected forecasting code as of 2 December 2026. It must not be reported as a completed analysis unless implemented and tested.

- 2026-12-02: Issue #22 (model freeze, prediction archive, one-time test evaluation) was opened without first checking that #17 already tracked the same work. #17 was closed as a duplicate with a comment pointing to #22. Implementation: PR feat/freeze-protocol. Reason recorded here so the issue history is not misread.

- 2026-12-02: src/bilimtrend/stats.py implements section 6 as written. Choices the plan does not fix: omega-squared CI by stratified bootstrap (2000 resamples, seed 50000363); Dunn's test uses Holm adjustment; Games-Howell has no extra Holm step (Amendment 1); a work with a zero starting count cannot be a persistent grower (relative change undefined). An exploratory run on data to 2 Dec (coverage rule 13 pairs) is labelled EXPLORATORY and is not reported as a result; final results use all 22 days and the 17-pair rule after 7 Dec.

- 2026-12-03: Model freeze executed after the 3 Dec snapshot (valid 600/600). Commit 4054c54a945b5ca6356d3ae187bd357ed17546f2, tag model-freeze. Chosen on validation only: ridge alpha 1000; random forest max_depth 10, min_samples_leaf 10. Rows: train 6000, validation 2400, final fit 8400. Predictions for origin 2026-12-03 committed (713a173) before the 4 Dec snapshot. Library versions: docs/freeze_environment.txt. A clean install on a second computer showed that requirements.txt lacked pandas, scikit-learn and scipy; fixed here (tracked in #19).

- 2026-12-03: Dashboard design choices the brief does not fix. It reads data/raw and predictions/ files, not PostgreSQL, so it runs without Docker. Results are labelled EXPLORATORY until the full window and the 17-pair rule apply. Manual entries are stored separately (data/manual/entries.csv, source = manual) and are never read by the statistics or the forecast. Manual validation: work_key like /works/OL<digits>W and in the frozen cohort, subject one of the four, date not in the future, count a whole number from 0 to 10,000,000; a missing count is rejected, never stored as zero.

- 2026-12-04: Snapshot timing. In the first 19 runs (16 Nov to 4 Dec) started_utc ranged from 00:08 to 11:33 UTC, often before the 03:17 cron. The workflow file history does not explain this (last change 2 Dec 10:28 UTC). Inferred, not recorded in the run files: GitHub delays scheduled runs, so a delayed evening run (19:47 UTC) can start after 00:00 UTC and take the next UTC date as obs_date, and the later runs of that day are skipped by --skip-if-collected. Consequences: gaps between snapshots are irregular (12.9 to 34.6 hours), handled by the 20 to 28 hour robustness check (Amendment 4); the next day's snapshot can arrive from 00:00 UTC (05:00 Tashkent), so each day's predictions are committed on the day the snapshot arrives.

- 2026-12-07: Protocol deviation. Predictions for origins 2026-12-05 and 2026-12-06 were not archived before their outcome snapshots, because I did not run the daily routine on 5 and 6 Dec. The outcome snapshots were already in the repository (7c2597c, 6 Dec 01:15:50 UTC; 93cbb76, 7 Dec 01:30:08 UTC). Origins 3 and 4 Dec were archived in time (713a173 before the 4 Dec snapshot; 3362033 on 4 Dec 04:30 UTC, before the 5 Dec snapshot 961d822 at 02:06 UTC on 5 Dec). Decision: the frozen model (tag model-freeze, 4054c54, SHA-256 in freeze_manifest.json) is unchanged. Predictions for origins 5 and 6 Dec are computed from the frozen model and data up to each origin and archived in separate commits labelled RETROSPECTIVE. The test evaluation reports all four origins as the pre-registered comparison, flagged as a deviation, and the two prospectively archived origins separately as the clean subset. No commit was backdated or rewritten. The evaluation has not been run yet; this entry is written before it. The deviation will be stated in the report (Sections 3 and 5).
- 2026-12-07 (correction to the entry above): The protocol refused to archive predictions for origins 2026-12-05 and 2026-12-06 ("a prediction made now could not be archived honestly") and I did not bypass the guard. The plan above to archive them as RETROSPECTIVE and report four origins is withdrawn. The test evaluation covers only the two prospectively archived origins, 2026-12-03 and 2026-12-04 (1,200 predictions), run once as: evaluate --origins 2026-12-03 2026-12-04. Origins 5 and 6 Dec are reported as missed. Any later computation for them is post-hoc, not archived, labelled as such and excluded from the primary result. The test has not been evaluated yet; this entry is written before it. Consequence: the test has half the planned size (1,200 of 2,400 rows) and wider uncertainty; this is stated as a limitation in the report (Sections 3 and 5).
- 2026-12-07: Checkpoint 3 remapped. On 2 December the evidence register mapped checkpoint 3 to commit f028d52 (26 November), where the forecast pipeline existed but the statistical tests were still pending. The brief describes checkpoint 3 as an analysis component with a testable hypothesis, so I mapped it on 7 December to commit 7c25e29, where the full statistical component, figures and the one-time test evaluation exist. No checkpoint form or deadline exists for the four checkpoints, no commit was moved or rewritten, and both commits remain in the history.

## 2026-12-07: checkpoint 1 remapped; mapping rule

Decision: use one rule for all checkpoints, namely the first commit at which the stage requirements of the brief were met in full. Under this rule checkpoint 1 moves from af79541 (files only) to 2195118 (adds PostgreSQL persistence and queries). Checkpoint 3 had already been remapped on 7 December. The READMEs at the checkpoint commits are out of date, so docs/checkpoints.md lists the commands that work at each commit; they were run on 7 December 2026 (suites of 79, 83 and 156 passed; a live collection at checkpoint 1 gave valid 600/600). Alternatives rejected: keeping af79541 (no database persistence at checkpoint 1); rewriting history (not allowed).
