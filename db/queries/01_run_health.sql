-- Q1 Collection-run health: one row per run with coverage, request failures and retries.
-- Stakeholder use: decide quickly whether a day's data can be trusted or needs a manual re-run.
SELECT r.run_id, r.obs_date, r.trigger,
       r.valid_count, r.missing_count, r.quarantine_count,
       round(100 * r.coverage, 1)                                   AS coverage_pct,
       count(q.seq)                                                 AS requests,
       count(q.seq) FILTER (WHERE q.http_status IS DISTINCT FROM 200 OR q.error IS NOT NULL) AS failed_requests,
       count(q.seq) FILTER (WHERE q.label LIKE '%\_try%' AND q.label NOT LIKE '%\_try1') AS retries,
       r.ok
FROM collection_runs r
LEFT JOIN api_requests q ON q.run_id = r.run_id
GROUP BY r.run_id
ORDER BY r.obs_date, r.run_id;
