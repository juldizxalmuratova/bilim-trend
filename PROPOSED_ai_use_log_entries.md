# PROPOSED entries for docs/ai_use_log.md (delete this file after copying; edit anything that is not exactly true)

Fill the "Commit" column from `git log`. Hashes below are the ones that appeared in your terminal output.

| Date (UTC) | Tool | Purpose | Prompt summary | Output used / changed / rejected | How verified | Commit |
|---|---|---|---|---|---|---|
| 2026-11-15 | Claude | Code review of `subjects.py`; fix of the fiction veto and class ranges | Review the veto fix and probe for defects | Found two defects: LCC classes TR/TT/TX labelled technology; pattern `lcc:QA76*` cannot match stored `QA-0076...`. Fix and tests used | Adversarial cases run; tests 16 -> 27 -> 38 pass; probe run on live API | 90c5e2e |
| 2026-11-15 | Claude | `cohort.py` (deterministic cohort selection) and probe round 3 | Make the approval's cohort rule deterministic and testable | Used; probe report checked by me against raw bodies (`check_counts.py`) | 38 tests; run 20261115T084420Z: 150 works per subject | 90c5e2e, 55fc354 |
| 2026-11-15 | Claude | Draft of `docs/analysis_plan.md` | Write the pre-collection plan from the approval email and brief | Draft used and edited by me (Amendments 1 and 2 are mine). AI suggestion to make RELATIVE growth the primary outcome was accepted after the probe showed counts differ about 10x between subjects | Read line by line; frozen before first snapshot | 5ecab93 |
| 2026-11-16 | Claude | PostgreSQL schema, loader, six queries, database tests | Persist and query collected records | Used. One AI error corrected: Query 4 used an absolute net-change threshold that Amendment 1 had superseded (fixed 2026-12-01) | 79 tests with database; real day-1 run loaded as 600 snapshots, 12 requests; reload skipped it | 1dca8d2 |
| 2026-11-26 | Claude | `panel.py`, `forecast.py` and tests | One-day-ahead forecasting pipeline with leakage guards | Used. A faulty synthetic fixture in my first test run (negative missing count) was found and corrected before use | 86 tests; development check on real data; I explained zero-wins-on-MAE | 927922e, f028d52 |
| 2026-12-01 | Claude | Repository audit; `protocol.py` (freeze, archive, evaluate); features-only mode; README rewrite | Audit the public repository and prepare the 3 Dec freeze | Used after review | 114 tests pass; full rehearsal on real data run; real-mode freeze refused on 1 Dec as designed | (fill in) |

Also record, with the real tool name for each, who/what produced `collect.py`, `freeze.py`, `validation.py`,
`openlibrary.py` and `.github/workflows/collect.yml`, and any other tool you used. Missing disclosure is an integrity
risk and a viva criterion; an honest line is always better than a gap.
