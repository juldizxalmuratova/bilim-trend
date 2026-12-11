# Evidence chains (issue, commit or pull request, verification, closure)

This summary was written on 11 December 2026 from the closing comments of the issues. Some issues were created after the implementation or closed after the fact (see docs/evidence_register.md), so this is a map of linked evidence, not a contemporaneous record.

| Issue | Acceptance criteria | Commits and pull requests | Verification | Closed |
|---|---|---|---|---|
| #10 PostgreSQL schema, loader and queries | 5: NULL for missing, at least 5 queries, idempotent loader, rebuild from raw files, dependencies and tests | 1dca8d2, PR #11, fcf27bf (docs/evidence/postgres_run_2026-12-07.txt) | 14 database tests, 156 in total; 22 runs loaded and a second load skipped all 22; six queries | 7 Dec 2026 |
| #12 Backup schedule and collection-window end | 4: backup runs, no collection after the window, unit tests, first backup run observed | fb48360, 3549c93, 93cbb76 (last collection commit) | tests for skip, window end and corrupt summary; Actions runs 69 to 75 after the window added no data; no commit after 2026-12-07 23:59 UTC; tag collection-complete | 9 Dec 2026 |
| #15 Analysis pipeline, baselines and forecast models | 5: no leakage, chronological split, baselines and models on identical origins, metrics with bootstrap CI, at least 8 tests | PR #20, 4054c54, cb26a4c, 7c25e29, f49956c, 02cc762 | 20 tests in test_forecast.py and test_protocol.py; results/test_evaluation.json; test evaluated on origins 3 and 4 Dec only (deviation recorded) | 11 Dec 2026 |
| #16 Statistical tests and robustness checks | 4: H1 tests, secondary tests with Holm, four robustness checks, at least 5 charts | PR #25, PR #26, 7c25e29, c1d3bba | statistics re-run on dc5c5da reproduce the committed results; robustness_h1.csv; six figures | 9 Dec 2026 |
| #18 Streamlit dashboard with five views | 4: five views, observation window and missingness shown, labelled values, at least 3 app tests | PR #28, PR #29, a3e3621, 88c987b | 22 dashboard tests; views 1, 2 and 4 checked on screen; manual-entry demonstration | 7 Dec 2026 |

## Failure and correction sequence

1. Scheduled runs were delayed and snapshot gaps reached 34.6 hours: backup runs added (fb48360, 3549c93) and a 20 to 28 hour robustness check (Amendment 4).
2. A Technology search by Dewey range found far fewer works than a Dewey-or-LCC rule: classification corrected before the cohort was frozen (tag cohort-freeze).
3. A clean install on a second computer failed because requirements.txt lacked pandas, scikit-learn and scipy: fixed in PR #27 (519aecc).
4. Predictions for 5 and 6 December were not archived in time: the write-once guard refused a late archive, and the deviation was recorded (f49956c, 02cc762) and not repaired.
5. Checkpoint mapping written on 2 December was not contemporaneous: checkpoints 1 and 3 remapped on 7 December by one rule, with the earlier mappings kept visible (docs/checkpoints.md, docs/evidence_register.md).