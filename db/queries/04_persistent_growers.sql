-- Q4 Persistent growers, rule from docs/analysis_plan.md Amendment 1 (15 Nov 2026, approved by the
-- Module Leader 17 Nov): growth > 0 on >= 60% of valid day-pairs AND net relative change
-- (c_last - c_first) / c_first >= 2%.  NOTE: the first draft of this query used the superseded
-- absolute rule (net change >= 5); corrected 1 Dec 2026 after a repository audit.
-- Interim default min_pairs = 1 so it returns rows early; the final analysis uses the coverage rule in
-- the plan (80% of 21 day-pairs = 17). net change = sum of consecutive-day growth (= c_last - c_first
-- when there are no gap days).
WITH params AS (SELECT 0.60::numeric AS min_positive_share, 0.02::numeric AS min_net_rel_change, 1 AS min_pairs),
per_work AS (
    SELECT g.work_key,
           count(*)                                        AS pairs,
           count(*) FILTER (WHERE g.growth > 0)            AS positive_pairs,
           sum(g.growth)                                   AS net_change,
           (array_agg(g.previous_count ORDER BY g.obs_date))[1] AS first_count
    FROM daily_growth g
    GROUP BY g.work_key
)
SELECT c.subject, p.work_key, c.title, p.pairs, p.positive_pairs,
       round(p.positive_pairs::numeric / p.pairs, 2)             AS positive_share,
       p.net_change,
       round(p.net_change::numeric / NULLIF(p.first_count, 0), 4) AS net_rel_change,
       coalesce(p.positive_pairs::numeric / p.pairs >= params.min_positive_share
                AND p.net_change::numeric / NULLIF(p.first_count, 0) >= params.min_net_rel_change, false)
                                                                   AS persistent_grower
FROM per_work p
JOIN cohort_works c ON c.work_key = p.work_key
CROSS JOIN params
WHERE p.pairs >= params.min_pairs
ORDER BY persistent_grower DESC, p.net_change DESC, p.work_key;
