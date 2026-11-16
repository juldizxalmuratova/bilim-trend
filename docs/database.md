# BilimTrend database

PostgreSQL 16 (local, via Docker). **Raw files in `data/raw` stay the source of truth**; the database is a
queryable copy that can always be rebuilt from them. No cloud service or private account is needed.

## Setup (from a clean checkout)
```bash
pip install -r requirements-db.txt
docker compose up -d db                     # local PostgreSQL on port 5432
python -m bilimtrend.load                   # creates the schema, loads cohort + every run (safe to repeat)
python -m bilimtrend.query db/queries/01_run_health.sql
python -m pytest -q                         # DB tests run if PostgreSQL is up, otherwise they skip
```
Set `DATABASE_URL` to use another local database (default: `postgresql://bilimtrend:bilimtrend@localhost:5432/bilimtrend`).

## Entities
```mermaid
erDiagram
    collection_runs ||--o{ api_requests : "one row per request attempt"
    collection_runs ||--o{ snapshots : "one row per cohort work per run"
    cohort_works    ||--o{ snapshots : "frozen membership"
    collection_runs ||--o{ quarantine_records : "rejected documents"
    cohort_works    ||--o{ quarantine_records : ""
```
| Table / view | Purpose | Key constraints |
|---|---|---|
| `cohort_works` | the frozen 600 works, subject, list, discovery count | PK work_key; key format check; subject/list enums |
| `collection_runs` | one row per collector run, with code commit and cohort fingerprint | PK run_id; `valid+missing+quarantine = cohort_size`; coverage 0..1 |
| `api_requests` | every request attempt, status, error, SHA-256 of the saved raw body | PK (run_id, seq) |
| `snapshots` | per run and work: valid / missing / quarantine and the counts | PK (run_id, work_key); counts >= 0; **valid needs a primary count; missing must have NULL** |
| `quarantine_records` | rejected documents with reasons (jsonb) | FK to run and work |
| `daily_snapshots` (view) | at most one valid row per work per day: scheduled run first, then earliest | analysis plan section 2 |
| `daily_growth` (view) | one-day change, only between two consecutive observed days | gaps give no row, never zero |

## Rules enforced in the database
* Missing is `NULL`, never `0`: `CHECK (status <> 'missing' OR want_to_read_count IS NULL)`.
* A snapshot's date must equal its run's date: composite foreign key `(run_id, obs_date)`.
* The loader refuses a run whose cohort fingerprint differs from the frozen one, verifies each run against its own
  `run_summary.json`, loads each run in one transaction (all or nothing) and skips runs already loaded.

## Queries (`db/queries`)
1. `01_run_health` run coverage, failed requests, retries
2. `02_daily_coverage` per-day, per-subject coverage
3. `03_work_change_shortlist` net change and a subject-balanced top 5 (human-review aid)
4. `04_persistent_growers` persistent-growth rule (thresholds must match the plan amendment)
5. `05_subject_comparison` mean relative growth per subject (primary outcome) + absolute growth
6. `06_provenance_failure_audit` every failed request / unobserved work, with its raw evidence file
