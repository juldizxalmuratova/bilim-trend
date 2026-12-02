# BilimTrend

Tracking and analysing short-term changes in Open Library reader-interest counts.
UDE5014CM Data Science for Developers, CW2. Student: Juldiz Xalmuratova (50000363).

A fixed cohort of 600 Open Library works (150 per subject: science, technology, history, literature) is followed
every UTC day from 16 Nov to 7 Dec 2026. Counts are platform signals, not sales or loans; conclusions concern this
cohort only. The scope, rules and thresholds are frozen in `docs/analysis_plan.md` (with dated amendments).

## Quick start
Python 3.12+. From a clean clone:
```bash
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell: .\.venv\Scripts\Activate.ps1   |  macOS/Linux: source .venv/bin/activate
pip install -r requirements-db.txt -r requirements-analysis.txt
export PYTHONPATH=src             # Windows PowerShell: $env:PYTHONPATH = "src"   (needed for `python -m bilimtrend...`)
python -m pytest -q               # database tests run if PostgreSQL is up (see below), otherwise they skip
```
No account, API key or cloud service is needed to inspect or rebuild this project. The collector needs only a contact
e-mail for the Open Library User-Agent: copy `.env.example` and set `OPENLIBRARY_CONTACT_EMAIL`.

## The collected data
`data/cohort/` holds the frozen cohort (`cohort_frozen.csv`, its SHA-256, the freeze report, the discovery queries).
`data/raw/<UTC date>/<run id>/` holds one run per day: every request attempt (`NNN_<label>.body` raw response and
`.meta.json` with URL, UTC time, status), `observations.csv` (one row per work: valid / missing / quarantine),
`quarantine.jsonl` and `run_summary.json`. A missing value is blank, never 0. The raw files are the source of truth.

## Database (PostgreSQL 16, local)
```bash
docker compose up -d db                              # local throw-away database on port 5432
python -m bilimtrend.load                            # schema + cohort + every run; safe to repeat (skips loaded runs)
python -m bilimtrend.query db/queries/01_run_health.sql
```
Schema: `db/schema.sql` (explained in `docs/database.md`). Queries: `db/queries/01..06_*.sql`.

## Try the collector without touching the assessed data
```bash
python -m bilimtrend.collect --cohort data/cohort/cohort_frozen.csv --out demo_run --trigger manual
# to load the demo into a SEPARATE database (never the main one):
docker compose exec db createdb -U bilimtrend demo
python -m bilimtrend.load --raw demo_run --database-url postgresql://bilimtrend:bilimtrend@localhost:5432/demo
```
Daily collection normally runs from GitHub Actions (`.github/workflows/collect.yml`) and commits to `data/raw`.

## Forecasting and statistics
```bash
python -m bilimtrend.forecast dev --raw data/raw     # development check only; never used to choose anything
python -m bilimtrend.protocol select-freeze          # after the 3 Dec snapshot: validation-only selection + freeze
python -m bilimtrend.protocol predict --origin 2026-12-03   # archive predictions BEFORE the outcome exists
python -m bilimtrend.protocol evaluate               # after the 7 Dec snapshot: evaluate the test once
python -m bilimtrend.protocol select-freeze --rehearsal --train-last 2026-11-25 --val-first 2026-11-26 --val-last 2026-11-28
```
Each protocol command refuses to overwrite its output and enforces the guards described in `src/bilimtrend/protocol.py`.
Rehearsal output goes to `rehearsal/` and must not be committed.

## Layout
- `src/bilimtrend/` collector, freeze, validation, subject rules, cohort selection, database loader/queries, panel, forecasting, protocol
- `db/` schema and SQL queries; `docker-compose.yml` local PostgreSQL
- `tests/` automated tests (synthetic fixtures are used only here and are labelled)
- `feasibility/` pre-collection checks and their raw evidence (kept apart from assessed data)
- `docs/` analysis plan and amendments, decision log, evidence register, AI-use log, approval record

## Status
See `docs/evidence_register.md` for hashes and progress. Planned: statistical tests, charts and the Streamlit dashboard (not yet in the repository).
