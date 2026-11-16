-- Q4 Persistent growers. THRESHOLDS MUST MATCH docs/analysis_plan.md (incl. Plan amendment 1):
-- verify the three numbers below against the amendment before using this for any reported result.
-- Interim default min_pairs = 1 so it returns rows early in the window; the final analysis uses
-- the coverage rule in the plan (80% of 21 day-pairs = 17).
WITH params AS (SELECT 0.60::numeric AS min_positive_share, 5 AS min_net_change, 1 AS min_pairs),
per_work AS (
    SELECT g.work_key,
           count(*)                                        AS pairs,
           count(*) FILTER (WHERE g.growth > 0)            AS positive_pairs,
           sum(g.growth)                                   AS net_change
    FROM daily_growth g
    GROUP BY g.work_key
)
SELECT c.subject, p.work_key, c.title, p.pairs, p.positive_pairs,
       round(p.positive_pairs::numeric / p.pairs, 2) AS positive_share, p.net_change,
       (p.positive_pairs::numeric / p.pairs >= params.min_positive_share
        AND p.net_change >= params.min_net_change)     AS persistent_grower
FROM per_work p
JOIN cohort_works c ON c.work_key = p.work_key
CROSS JOIN params
WHERE p.pairs >= params.min_pairs
ORDER BY persistent_grower DESC, p.net_change DESC, p.work_key;
