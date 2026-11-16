-- Q2 Daily cohort coverage per subject, using the analytical snapshot (one row per work per day).
-- Shows whether each subject is still being followed; a gap here becomes missing growth, never zero.
SELECT d.obs_date, c.subject,
       count(*)                                         AS works_observed,
       (SELECT count(*) FROM cohort_works c2 WHERE c2.subject = c.subject) AS cohort_works,
       round(100.0 * count(*) / (SELECT count(*) FROM cohort_works c2 WHERE c2.subject = c.subject), 1)
                                                        AS coverage_pct
FROM daily_snapshots d
JOIN cohort_works c ON c.work_key = d.work_key
GROUP BY d.obs_date, c.subject
ORDER BY d.obs_date, c.subject;
