-- Q3 Work-level change and a subject-balanced human-review shortlist (top 5 per subject).
-- Change = latest minus earliest valid snapshot of each work (needs >= 2 observed days).
-- Review aid only: it does not recommend buying or licensing anything.
WITH span AS (
    SELECT work_key,
           min(obs_date) AS first_day, max(obs_date) AS last_day,
           (array_agg(want_to_read_count ORDER BY obs_date ASC))[1]  AS first_count,
           (array_agg(want_to_read_count ORDER BY obs_date DESC))[1] AS last_count
    FROM daily_snapshots
    GROUP BY work_key
    HAVING count(*) >= 2
), ranked AS (
    SELECT c.subject, c.work_key, c.title, c.list_name,
           s.first_day, s.last_day, s.first_count, s.last_count,
           s.last_count - s.first_count AS net_change,
           round(100.0 * (s.last_count - s.first_count) / NULLIF(s.first_count, 0), 2) AS net_change_pct,
           row_number() OVER (PARTITION BY c.subject
                              ORDER BY s.last_count - s.first_count DESC, c.work_key) AS rank_in_subject
    FROM span s JOIN cohort_works c ON c.work_key = s.work_key
)
SELECT subject, rank_in_subject, work_key, title, list_name, first_day, last_day,
       first_count, last_count, net_change, net_change_pct
FROM ranked
WHERE rank_in_subject <= 5
ORDER BY subject, rank_in_subject;
