-- BilimTrend relational schema (PostgreSQL 14+). Idempotent: safe to run repeatedly.
-- Raw files under data/raw remain the source of truth; this database is rebuilt from them
-- by `python -m bilimtrend.load`. Rule enforced here: a MISSING count is NULL, never 0.

CREATE TABLE IF NOT EXISTS cohort_works (
    work_key                  text PRIMARY KEY CHECK (work_key ~ '^/works/OL[0-9]+W$'),
    subject                   text NOT NULL CHECK (subject IN ('science','technology','history','literature')),
    list_name                 text NOT NULL CHECK (list_name IN ('TREND','RECENTWANT')),
    title                     text NOT NULL CHECK (btrim(title) <> ''),
    first_publish_year        integer,
    want_to_read_at_discovery integer CHECK (want_to_read_at_discovery >= 0),
    cohort_fingerprint        text NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_cohort_subject ON cohort_works (subject);

CREATE TABLE IF NOT EXISTS collection_runs (
    run_id             text PRIMARY KEY CHECK (run_id ~ '^[0-9]{8}T[0-9]{6}Z$'),
    obs_date           date NOT NULL,
    trigger            text NOT NULL CHECK (trigger IN ('scheduled','manual')),
    started_utc        timestamptz NOT NULL,
    finished_utc       timestamptz NOT NULL,
    git_commit         text,
    python_version     text,
    cohort_fingerprint text NOT NULL,
    cohort_size        integer NOT NULL CHECK (cohort_size > 0),
    batch_size         integer NOT NULL CHECK (batch_size > 0),
    max_attempts       integer NOT NULL CHECK (max_attempts > 0),
    valid_count        integer NOT NULL CHECK (valid_count >= 0),
    missing_count      integer NOT NULL CHECK (missing_count >= 0),
    quarantine_count   integer NOT NULL CHECK (quarantine_count >= 0),
    coverage           numeric(5,4) NOT NULL CHECK (coverage BETWEEN 0 AND 1),
    ok                 boolean NOT NULL,
    source_dir         text NOT NULL,
    UNIQUE (run_id, obs_date),
    CHECK (valid_count + missing_count + quarantine_count = cohort_size)
);
CREATE INDEX IF NOT EXISTS ix_runs_date ON collection_runs (obs_date);

-- One row per request attempt (retries included) with the hash of the saved raw body.
CREATE TABLE IF NOT EXISTS api_requests (
    run_id        text NOT NULL REFERENCES collection_runs(run_id) ON DELETE CASCADE,
    seq           integer NOT NULL CHECK (seq > 0),
    label         text NOT NULL,
    request_url   text NOT NULL,
    requested_utc timestamptz NOT NULL,
    http_status   integer,
    elapsed_s     numeric,
    error         text,
    json_ok       boolean NOT NULL,
    body_file     text NOT NULL,
    body_bytes    integer,
    body_sha256   text,
    PRIMARY KEY (run_id, seq)
);

CREATE TABLE IF NOT EXISTS snapshots (
    run_id                  text NOT NULL,
    obs_date                date NOT NULL,
    work_key                text NOT NULL REFERENCES cohort_works(work_key),
    status                  text NOT NULL CHECK (status IN ('valid','missing','quarantine')),
    reason                  text,
    observed_utc            timestamptz,
    want_to_read_count      integer CHECK (want_to_read_count >= 0),
    currently_reading_count integer CHECK (currently_reading_count >= 0),
    already_read_count      integer CHECK (already_read_count >= 0),
    edition_count           integer CHECK (edition_count >= 0),
    first_publish_year      integer,
    source_url              text,
    raw_file                text,
    PRIMARY KEY (run_id, work_key),
    FOREIGN KEY (run_id, obs_date) REFERENCES collection_runs (run_id, obs_date) ON DELETE CASCADE,
    -- the core rule: valid rows have a primary count, missing rows never carry one (no fake zeros)
    CHECK (status <> 'valid'   OR want_to_read_count IS NOT NULL),
    CHECK (status <> 'missing' OR want_to_read_count IS NULL)
);
CREATE INDEX IF NOT EXISTS ix_snap_work_date ON snapshots (work_key, obs_date);
CREATE INDEX IF NOT EXISTS ix_snap_date ON snapshots (obs_date);

CREATE TABLE IF NOT EXISTS quarantine_records (
    id        bigserial PRIMARY KEY,
    run_id    text NOT NULL REFERENCES collection_runs(run_id) ON DELETE CASCADE,
    work_key  text NOT NULL REFERENCES cohort_works(work_key),
    reasons   jsonb NOT NULL,
    document  jsonb NOT NULL
);

-- Analytical snapshot: at most ONE valid row per work per UTC day (analysis plan section 2):
-- scheduled run preferred, then the earliest valid observation.
CREATE OR REPLACE VIEW daily_snapshots AS
SELECT DISTINCT ON (s.work_key, s.obs_date)
       s.work_key, s.obs_date, s.run_id, r.trigger, s.observed_utc,
       s.want_to_read_count, s.currently_reading_count, s.already_read_count,
       s.edition_count, s.first_publish_year
FROM snapshots s
JOIN collection_runs r ON r.run_id = s.run_id
WHERE s.status = 'valid'
ORDER BY s.work_key, s.obs_date,
         CASE WHEN r.trigger = 'scheduled' THEN 0 ELSE 1 END,
         s.observed_utc, s.run_id;

-- One-day growth, ONLY between two consecutive calendar days that both have a valid snapshot.
-- A gap day gives no growth row (it is never filled with zero).
CREATE OR REPLACE VIEW daily_growth AS
SELECT d1.work_key, d1.obs_date,
       d0.want_to_read_count AS previous_count,
       d1.want_to_read_count AS count,
       d1.want_to_read_count - d0.want_to_read_count AS growth,
       ln(1 + d1.want_to_read_count) - ln(1 + d0.want_to_read_count) AS rel_growth
FROM daily_snapshots d1
JOIN daily_snapshots d0 ON d0.work_key = d1.work_key AND d0.obs_date = d1.obs_date - 1;
