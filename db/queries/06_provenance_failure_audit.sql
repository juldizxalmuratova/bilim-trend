-- Q6 Provenance and failure audit: every request that was not a clean 200 + valid JSON, plus
-- every work that was not observed as valid. Each row points to the raw file that proves it.
SELECT 'request' AS kind, q.run_id, q.label AS item, q.http_status::text AS detail,
       coalesce(q.error, 'non-200 or invalid JSON') AS reason, q.body_file AS evidence_file
FROM api_requests q
WHERE q.http_status IS DISTINCT FROM 200 OR q.json_ok IS NOT TRUE OR q.error IS NOT NULL
UNION ALL
SELECT 'work', s.run_id, s.work_key, s.status, coalesce(s.reason, ''), coalesce(s.raw_file, '')
FROM snapshots s
WHERE s.status <> 'valid'
ORDER BY 1, 2, 3;
