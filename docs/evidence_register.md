# Checkpoint evidence register
| Checkpoint | Deadline and full commit hash | Operational component and substantive change | Tests and verifiable results |
|---|---|---|---|
| 1 | No LMS deadline recorded; state mapped on 2 Dec 2026. Commit: af79541c4b8230ac01fc23feb58b0887d09a30a1 | Collector for the frozen cohort: validated batch lookup, provenance, retries, requested-versus-returned ID audit. First snapshot 16 Nov (600/600 valid) | tests/test_collect.py; run 20261116T035534Z |
| 2 | Mapped on 2 Dec 2026. Commit: 4dbd50654a40beb96e62d6a3f39e4add7e4dce6f | PostgreSQL schema, idempotent loader, six queries, backup schedule, collection-window guard | tests/test_db.py, tests/test_load.py; database rebuilt from the raw files on 16 Nov |
| 3 | No LMS deadline recorded. Mapped on 2 Dec 2026 to f028d528c75b3db65ec3405410d60594f2c1049d (forecast pipeline, statistical tests still pending); remapped on 7 Dec 2026 to the commit with the complete statistical component. Commit: 7c25e294b79527d38e11f5c1e9c105450a31660a | Statistics on the complete 22-day window (Welch ANOVA, Kruskal-Wallis with Dunn, secondary tests with Holm, six H1 robustness scenarios), six figures, and the forecast pipeline with a frozen model, write-once prediction archive and one-time test evaluation (commit cb26a4c3967dab4ac1862f8ab49a7ca1549f14f6) | reports/results and reports/figures; clean clone on Windows, Python 3.13.17, no PostgreSQL: 142 passed, 14 skipped (7 Dec 2026) |
| 4 | Pending | End-to-end release candidate: dashboard (PR #28, merge commit fa6a18900f41f145687d963a38ed679d8c8a9e3a) with collection, database, statistics and forecast. To be set to the final submission commit after the clean-checkout test | Pending: clean-checkout test of the final commit and a new-record demonstration |

## Key hashes (collection window)
| Item | Time (UTC) | Full hash |
|---|---|---|
| Analysis plan frozen | 2026-11-15 | 5ecab933ce37ab9fa73bbe1d2a584a6030313404 |
| Plan amendment 1 | 2026-11-15 | 34b08b60395c616e23c3128e297bb77ea706a6e0 |
| Cohort frozen, tag cohort-freeze, fingerprint daceed2266d8e78d8ceb4d0eb0baf7ee55a13f69c89b0c5c24a41aea88fa5ddf | 2026-11-16 03:52 | b2dd184bed7e247ee31cbd9dedd9816f9fbb5bdf |
| First snapshot, run 20261116T035534Z (600/600 valid, 12/12 audits passed) | 2026-11-16 03:55 | 5e0e1ce8c0fe7b14a0108341876bc967fa566033 |

## Later hashes (after the collection window)
| Item | Commit time (git) | Full hash |
|---|---|---|
| Model frozen (tag model-freeze) | 2026-12-03 09:44:02 +0500 | 4054c54a945b5ca6356d3ae187bd357ed17546f2 |
| Prediction archive, origin 2026-12-03 | 2026-12-03 09:44:38 +0500 | 713a1739ceb3ea295876641bb129cb808a54a441 |
| Prediction archive, origin 2026-12-04 | 2026-12-04 09:30:28 +0500 | 3362033ddde22e7dd672b21be94c075cc9cfe3f1 |
| Dashboard merged (PR #28) | 2026-12-03 11:04:04 +0500 | fa6a18900f41f145687d963a38ed679d8c8a9e3a |
| Protocol deviation recorded (5 and 6 Dec archives missing) | 2026-12-07 10:22:09 +0500 | f49956c548cd6a8f8089866255d726cc3a23828b |
| Retrospective archiving withdrawn | 2026-12-07 10:27:20 +0500 | 02cc7621c34840292ed6d01c6d94ff0771b46917 |
| Test evaluation, origins 3 and 4 Dec, run once | 2026-12-07 10:35:13 +0500 | cb26a4c3967dab4ac1862f8ab49a7ca1549f14f6 |
| Final statistics and figures, complete 22-day window | 2026-12-07 10:39:17 +0500 | 7c25e294b79527d38e11f5c1e9c105450a31660a |

The four checkpoints have no separate LMS form or deadline, so each state is mapped to an existing commit and recorded here. Checkpoints 1 and 2 were mapped on 2 December 2026 and checkpoint 3 was remapped on 7 December 2026 (see docs/decision_log.md). No commit was created, moved or rewritten for this purpose.

## Update of 7 December 2026 (second remapping): checkpoint 1

Checkpoint 1 is remapped from af79541c4b8230ac01fc23feb58b0887d09a30a1 to 2195118c0aeaadb3fc01a5d5942ad2285fc43ae7 (PR #11 merge, 16 November 2026), the first commit that stores records in PostgreSQL and retrieves them with SQL queries, as the brief requires at checkpoint 1. The earlier mapping stays visible. Rule, per-checkpoint value statements, test specifications and the results of running each commit on 7 December 2026 are in docs/checkpoints.md. This entry was written on 7 December 2026, not at the time of the commits.
