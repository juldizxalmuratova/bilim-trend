# Checkpoints: value statements, test specifications and verified results

Written on 7 December 2026, after the collection window, not at the time of each commit. This file does not claim to be contemporaneous evidence. It records how each checkpoint commit can be checked out and run, and what happened when it was run on 7 December 2026.

## Mapping rule

A checkpoint is an exact commit. Because no per-checkpoint deadline applied in this module (Module Leader, 7 December 2026), each checkpoint is the **first commit at which the stage requirements of the assignment brief were met in full**. Two earlier mappings were changed on 7 December 2026 for this reason and are kept visible in `docs/evidence_register.md`:

| Checkpoint | Earlier mapping | Current mapping | Reason for the change |
|---|---|---|---|
| 1 | af79541c4b8230ac01fc23feb58b0887d09a30a1 | 2195118c0aeaadb3fc01a5d5942ad2285fc43ae7 | The earlier commit stores records in files only. The brief asks for database persistence and retrieval at checkpoint 1, which was added in PR #11. |
| 3 | f028d528c75b3db65ec3405410d60594f2c1049d | 7c25e294b79527d38e11f5c1e9c105450a31660a | The earlier commit has the forecast pipeline but not the statistical analysis and figures. |

| Checkpoint | Commit | Date | Pull request | Suite result on 7 Dec 2026 |
|---|---|---|---|---|
| 1 | 2195118c0aeaadb3fc01a5d5942ad2285fc43ae7 | 16 Nov 2026 | #11 (merge) | 79 passed |
| 2 | 4dbd50654a40beb96e62d6a3f39e4add7e4dce6f | 16 Nov 2026 | #13 (merge) | 83 passed |
| 3 | 7c25e294b79527d38e11f5c1e9c105450a31660a | 07 Dec 2026 | Refs #15, #16 (commit message) | 156 passed |
| 4 | the final submission commit, recorded in `docs/evidence_register.md` and on the report cover page | | | see below |

**Honest notes on the checks.**
- Each commit was checked out into its own folder with `git worktree` and its test suite was run once with the same Python 3.13.17 virtual environment and a local PostgreSQL 16.16 running (so the database tests ran). It was not a separate fresh environment for each commit.
- The README of checkpoints 1 to 3 is out of date (it still says "Phase 0, pre-collection") and gives only the test command. The commands below are the ones that work at those commits, and are used here instead.
- Checkpoint 1 and 2 are only a few commits apart. The code was built early and most of the remaining time was spent collecting data. The difference between them is the backup schedule and the window-end guard.

## Common set-up for every checkpoint (Windows PowerShell)

```
git clone https://github.com/juldizxalmuratova/bilim-trend.git
cd bilim-trend
git checkout <commit>
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
$env:PYTHONPATH = "src"
$env:OPENLIBRARY_CONTACT_EMAIL = "<your own e-mail address>"
```

`OPENLIBRARY_CONTACT_EMAIL` is needed only by the collector. Open Library asks clients to identify themselves, and the collector refuses to run without it. It is not a secret and nothing is stored.

The database tests and the loader use PostgreSQL 16 at `postgresql://bilimtrend:bilimtrend@localhost:5432/bilimtrend` (throw-away local credentials). Without PostgreSQL the database tests are skipped.

---

## Checkpoint 1: data-collection MVP (LO1, LO2)

**Commit:** 2195118c0aeaadb3fc01a5d5942ad2285fc43ae7 (16 November 2026)

**Value statement.** This component enables the content-acquisition analyst (the approved stakeholder persona) to see how reader interest in a fixed set of 600 works changes from day to day, by running a validated collector over a frozen cohort and storing every observation with its source, time and status in PostgreSQL, resulting in a daily record whose completeness and failures can be read with six SQL queries.

**Test specification.**
- Purpose: collect new records from the live Open Library API, validate them, save them with provenance, and retrieve them.
- Inputs: `data/cohort/cohort_frozen.csv` (600 works, 150 per subject) with its `.sha256` fingerprint.
- Start commands:
  ```
  python -m bilimtrend.collect --cohort data/cohort/cohort_frozen.csv --out data/raw --trigger manual
  python -m bilimtrend.load --raw data/raw
  python -m bilimtrend.query db/queries/01_run_health.sql
  ```
- Test command: `python -m pytest -q`
- Expected output: the collector prints a one-line summary with the valid, missing and quarantined counts; the loader reports the snapshots loaded; query 1 returns one row per run.
- Acceptance criteria: a new run is written under `data/raw/<date>/<run id>/` with `observations.csv` and `run_summary.json`; each valid record has an observation time, source URL and status; invalid records are quarantined, not stored as zero; the loader is repeatable without duplicates; the suite passes.
- Actual result (7 December 2026): the suite gave 79 passed. A live demonstration in a separate output folder and a separate database collected run `20261207T101038Z`: valid 600/600 (100.0%), missing 0, quarantine 0, batches ok 12/12. The loader loaded 600 snapshots and 12 requests. Query 1 returned one row (trigger manual, valid_count 600, coverage 100.0, ok True).
- Known limitation: no backup schedule or window-end guard yet (added at checkpoint 2); the statistics, forecast and dashboard modules did not exist.

---

## Checkpoint 2: reliable collection and data quality (LO2)

**Commit:** 4dbd50654a40beb96e62d6a3f39e4add7e4dce6f (16 November 2026)

**Value statement.** This component enables the analyst to rely on one complete observation per work per day without manual supervision, by running the collector on a primary and a backup GitHub Actions schedule with a guard that skips an already collected day and a guard that stops after the collection window, resulting in daily coverage and failures that queries 1, 2 and 6 report directly.

**Test specification.**
- Purpose: show reliable and repeatable collection, duplicate handling and data-quality monitoring.
- Inputs: the same frozen cohort; the collected `data/raw` files.
- Start commands: the collector as at checkpoint 1, with the options `--skip-if-collected` and `--window-end YYYY-MM-DD`; then
  ```
  python -m bilimtrend.load --raw data/raw
  python -m bilimtrend.query db/queries/02_daily_coverage.sql
  python -m bilimtrend.query db/queries/06_provenance_failure_audit.sql
  ```
- Test command: `python -m pytest -q`
- Expected output: coverage per subject and day; the failure audit is empty when nothing failed.
- Acceptance criteria: loading the same data twice adds nothing; invalid and duplicate input is rejected or quarantined and recorded; at least five cumulative tests cover invalid, duplicate and edge cases; the suite passes.
- Actual result (7 December 2026): the suite gave 83 passed.
- Known limitation: at this commit the collection window had only begun (16 November), and the statistics, forecast and dashboard modules did not exist.

---

## Checkpoint 3: statistical analysis and decision support (LO5)

**Commit:** 7c25e294b79527d38e11f5c1e9c105450a31660a (07 Dec 2026)

**Value statement.** This component enables the analyst to decide which subjects and works to investigate next, by testing on the 22-day primary data whether relative growth differs by subject (Welch ANOVA with effect size, post-hoc comparisons and six robustness scenarios) and by comparing a zero-change baseline with Ridge and Random Forest on a frozen forecasting protocol, resulting in an honest finding that subjects do not differ on average in relative growth and that the zero baseline is not beaten.

**Test specification.**
- Purpose: reproduce the statistical results, figures and forecast evaluation from the collected data only.
- Inputs: `data/raw` (22 days), `predictions/` (archived before their outcomes).
- Start commands:
  ```
  python -m bilimtrend.stats --raw data/raw --out reports/results
  python scripts/make_charts.py --raw data/raw --results reports/results --out reports/figures
  ```
- Test command: `python -m pytest -q`
- Expected output: results tables in `reports/results` (including `robustness_h1.csv`), six figures in `reports/figures`.
- Acceptance criteria: only system-collected data is used; leakage guards refuse to predict or evaluate when the outcome is already in the data or a prediction file is missing; known-value tests pass; the suite passes.
- Actual result (7 December 2026): the suite gave 156 passed with PostgreSQL running. The committed outputs report H1 as Welch F(3, 314) = 0.716, p = 0.543, omega squared = -0.001, and the forecast test (two origins) as zero baseline MAE 0.488, Random Forest 1.247, Ridge 1.480.
- Known limitation: the forecast test uses two origins (3 and 4 December) and only 30 of 1,200 outcomes are non-zero.

---

## Checkpoint 4: integrated data-producing system (LO1, LO2, LO5)

**Commit:** the final submission commit. Its full 40-character hash is on the report cover page and in `docs/evidence_register.md`. A file cannot contain the hash of the commit that contains it.

**Value statement.** This component enables the analyst to review data health, subject growth, individual works and the archived forecasts, and to add a validated manual record that is kept apart from the analysis, by running one Streamlit dashboard over the collected files and predictions, resulting in one place where a new daily collection, the statistics and the forecast comparison can be read and checked.

**Test specification.**
- Purpose: show the working end-to-end system from collection to the dashboard.
- Start commands:
  ```
  python -m bilimtrend.collect --cohort data/cohort/cohort_frozen.csv --out data/raw --trigger manual
  python -m bilimtrend.load --raw data/raw
  streamlit run app/streamlit_app.py
  ```
  (press Enter at the e-mail prompt of Streamlit). A manual collector run on the final commit is tested in the clean checkout and recorded in Report Section 4.
- Test command: `python -m pytest -q`
- Expected output: the dashboard opens with five views; the manual-entry view saves a valid record with `source = manual` and lists it under "Entries so far", and rejects a malformed `work_key` and a negative count with explicit messages.
- Acceptance criteria: at least eight cumulative automated tests including collection, integration and failure cases; the whole workflow runs from a clean checkout with no private credential.
- Actual result: the dashboard was run on 7 December 2026 and the manual-entry demonstration gave the results described above. The suite gave 156 passed. The result of the clean checkout of the final commit is recorded in Report Section 4.
