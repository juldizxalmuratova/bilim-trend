-- Q5 Subject comparison on the PRIMARY outcome (analysis plan section 6): mean relative daily
-- growth per work, then summarised per subject. Absolute growth is shown as the sensitivity measure.
-- Interim default min_pairs = 1; the final analysis restricts to eligible works (>= 17 pairs).
WITH params AS (SELECT 1 AS min_pairs),
per_work AS (
    SELECT g.work_key, count(*) AS pairs,
           avg(g.rel_growth) AS mean_rel_growth, avg(g.growth) AS mean_abs_growth
    FROM daily_growth g GROUP BY g.work_key
)
SELECT c.subject,
       count(*)                                            AS eligible_works,
       round(avg(p.mean_rel_growth)::numeric, 5)           AS mean_rel_growth,
       round(stddev_samp(p.mean_rel_growth)::numeric, 5)   AS sd_rel_growth,
       round(avg(p.mean_abs_growth)::numeric, 3)           AS mean_abs_growth,
       round((percentile_cont(0.5) WITHIN GROUP (ORDER BY p.mean_abs_growth))::numeric, 3) AS median_abs_growth,
       round(avg(p.pairs)::numeric, 1)                     AS mean_pairs
FROM per_work p
JOIN cohort_works c ON c.work_key = p.work_key
CROSS JOIN params
WHERE p.pairs >= params.min_pairs
GROUP BY c.subject
ORDER BY c.subject;
