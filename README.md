# BilimTrend

Tracking and analysing short-term changes in Open Library reader-interest counts.
UDE5014CM Data Science for Developers, CW2. Student: Juldiz Xalmuratova (50000363).

A fixed cohort of 600 Open Library works (150 per subject: science, technology, history, literature) was followed
every UTC day from 16 Nov to 7 Dec 2026 (22 days, 13,200 valid snapshots, none missing, none quarantined). Counts are
platform signals, not sales or loans; conclusions concern this cohort only. The scope, rules and thresholds are frozen in
`docs/analysis_plan.md` (with dated amendments).

## Quick start
Python 3.12+ (tested with 3.13). From a clean clone:
```bash
python -m venv .venv
.venv\Scripts\activate            # Windows PowerShell: .\.venv\Scripts\Activate.ps1   |  macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
export PYTHONPATH=src             # Windows PowerShell: $env:PYTHONPATH = "src"   (needed for `python -m bilimtrend...`)
python -m pytest -q
```
On Windows PowerShell, if activation is blocked, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass -Force` first.
Tests that need PostgreSQL are skipped when it is not running; a default run without Docker reports `142 passed, 14 skipped` (`156 passed` with the database running)
(about 1 to 3 minutes). No account, API key or cloud service is needed to inspect, test or rebuild this project. Only the
collector needs a contact e-mail for the Open Library User-Agent: set the environment variable `OPENLIBRARY_CONTACT_EMAIL` to your own e-mail address (the program does not read `.env`; `.env.example` only shows the name). PowerShell: `$env:OPENLIBRARY_CONTACT_EMAIL = "you@example.com"`; bash: `export OPENLIBRARY_CONTACT_EMAIL=you@example.com`.

## The collected data
`data/cohort/` holds the frozen cohort (`cohort_frozen.csv`, its SHA-256, the freeze report, the discovery queries).
`data/raw/<UTC date>/<run id>/` holds one run per day: every request attempt (`NNN_<label>.body` raw response and
`.meta.json` with URL, UTC time, status), `observations.csv` (one row per work: valid / missing / quarantine),
`quarantine.jsonl` and `run_summary.json`. A missing value is blank, never 0. The raw files are the source of truth and are
the lawful snapshot of the primary data: they contain only work identifiers, titles, publication years and numeric counts
from the public Open Library API.

## Database (PostgreSQL 16, local, optional for the statistics and the dashboard)
```bash
docker compose up -d db                              # local throw-away database on port 5432
python -m bilimtrend.load                            # schema + cohort + every run; safe to repeat (skips loaded runs)
python -m bilimtrend.query db/queries/01_run_health.sql
```
Without Docker or administrator rights (this is how the database was run for the report): download the PostgreSQL 16 Windows binaries ZIP from EDB (no installer), extract it, and run in PowerShell (set `$pg` to the extracted `bin` folder):
```powershell
$pg = "C:\dev\pgsql\pgsql\bin"
& "$pg\initdb.exe" -D C:\dev\pgdata -U postgres -A trust -E UTF8
& "$pg\pg_ctl.exe" -D C:\dev\pgdata -l C:\dev\pg.log -o "-p 5432" start
& "$pg\psql.exe" -U postgres -c "CREATE USER bilimtrend WITH PASSWORD 'bilimtrend' CREATEDB;" -c "CREATE DATABASE bilimtrend OWNER bilimtrend;"
python -m bilimtrend.load
```
The default connection is `postgresql://bilimtrend:bilimtrend@localhost:5432/bilimtrend`; set `DATABASE_URL` to use another database. Stop the server with `& "$pg\pg_ctl.exe" -D C:\dev\pgdata stop`. These are local throw-away credentials (trust authentication); do not use them anywhere else.

Schema: `db/schema.sql` (explained in `docs/database.md`). Queries: `db/queries/01..06_*.sql`.

## Statistics and charts (reproduce the report results)
```bash
python -m bilimtrend.stats --raw data/raw --out reports/results          # H1, secondary tests, robustness, work table
python scripts/make_charts.py --raw data/raw --results reports/results --out reports/figures   # fig1..fig6
```
Both read only `data/raw`. Output is in `reports/results/` (CSV, `summary.json`, `report.txt`) and `reports/figures/`.
`git diff` after a re-run shows whether the committed results are reproduced.

## Dashboard (Streamlit)
```bash
streamlit run app/streamlit_app.py
```
Five views: data health, growth by subject, work explorer, forecast archive, manual entry. On first start Streamlit may ask for
an e-mail address: press Enter. The manual-entry view validates a new record and saves it to `data/manual/entries.csv` with
`source=manual`; manual records are never used by the statistics or the forecast. Set `BILIMTREND_ROOT` to point the app at
another project root.

## Forecasting protocol (already run; kept for audit)
```bash
python -m bilimtrend.forecast dev --raw data/raw     # development check only; never used to choose anything
python -m bilimtrend.protocol select-freeze          # after the 3 Dec snapshot: validation-only selection + freeze
python -m bilimtrend.protocol predict --origin 2026-12-03   # archive predictions BEFORE the outcome exists
python -m bilimtrend.protocol evaluate               # test evaluation, can be run once
python -m bilimtrend.protocol select-freeze --rehearsal --train-last 2026-11-25 --val-first 2026-11-26 --val-last 2026-11-28
```
The model was frozen on 3 Dec (tag `model-freeze`, files in `models/model_freeze/`). Predictions are archived in
`predictions/` before each outcome exists. Predictions were archived for origins 3 and 4 Dec only, so the one-time test
evaluation uses those two origins (`results/test_evaluation.json`, `results/test_metrics.csv`). The missed archives for 5 and
6 Dec and the decision not to backfill them are recorded in `docs/decision_log.md`. Each protocol command refuses to
overwrite its output and enforces the guards described in `src/bilimtrend/protocol.py`.
Rehearsal output goes to `rehearsal/` and must not be committed.

## Try the collector without touching the assessed data
```bash
python -m bilimtrend.collect --cohort data/cohort/cohort_frozen.csv --out demo_run --trigger manual
# to load the demo into a SEPARATE database (never the main one):
docker compose exec db createdb -U bilimtrend demo
python -m bilimtrend.load --raw demo_run --database-url postgresql://bilimtrend:bilimtrend@localhost:5432/demo
```
Daily collection ran from GitHub Actions (`.github/workflows/collect.yml`) and committed to `data/raw`. Scheduled runs stop
after 7 Dec 2026.

## Layout
- `src/bilimtrend/` collector, freeze, validation, subject rules, cohort selection, database loader/queries, panel, forecasting, protocol, statistics, dashboard data helpers
- `app/` Streamlit dashboard
- `db/` schema and SQL queries; `docker-compose.yml` local PostgreSQL
- `scripts/` chart generation
- `reports/` results (`results/`) and figures (`figures/`) used in the report
- `predictions/`, `results/`, `models/model_freeze/` archived forecasts, test evaluation and the frozen model
- `tests/` automated tests (synthetic fixtures are used only here and are labelled)
- `feasibility/` pre-collection checks and their raw evidence (kept apart from assessed data)
- `docs/` analysis plan and amendments, decision log, evidence register, AI-use log, approval record

## Status and checkpoints
Collection is complete (22 of 22 days). Statistics, charts, the forecast evaluation and the dashboard are in the repository.
`docs/evidence_register.md` maps each checkpoint to a commit hash and lists the key hashes; the AI-use record is
`docs/ai_use_log.md`.
Checkpoint value statements and test commands: `docs/checkpoints.md`. Issue-to-commit evidence chains: `docs/evidence_chains.md`.
