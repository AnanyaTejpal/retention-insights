-- Business question: how long does it take a new user to reach a first key action, and
-- did any weekly signup cohort retain unusually badly?
--
-- Key action = first use of any feature (A, B or C) within 30 days of signup. The
-- fixed window keeps old and new cohorts comparable. Times cover only users who got
-- there. A cohort is flagged when its week-4 retention is more than 2 standard
-- deviations below the average of all cohorts old enough to measure.

WITH cohorts AS (
    SELECT
        user_id,
        signup_timestamp,
        date_trunc('week', signup_timestamp)::DATE AS cohort_week
    FROM users
),

first_action AS (
    SELECT c.user_id, epoch(e.event_timestamp - c.signup_timestamp) / 60 AS minutes_to_action
    FROM cohorts AS c
    JOIN events AS e USING (user_id)
    WHERE e.event_name IN ('feature_a_used', 'feature_b_used', 'feature_c_used')
        AND e.event_timestamp < c.signup_timestamp + INTERVAL 30 DAY
    QUALIFY row_number() OVER (PARTITION BY c.user_id ORDER BY e.event_timestamp) = 1
),

week_4_active AS (
    SELECT DISTINCT c.user_id
    FROM cohorts AS c
    JOIN events AS e USING (user_id)
    WHERE e.event_name = 'session_start'
        AND e.event_timestamp::DATE - c.signup_timestamp::DATE BETWEEN 28 AND 34
),

by_cohort AS (
    SELECT
        c.cohort_week,
        count(*)                                                       AS cohort_size,
        count(fa.user_id) / count(*)                                   AS pct_activated_30d,
        quantile_cont(fa.minutes_to_action, 0.50) AS median_minutes,
        quantile_cont(fa.minutes_to_action, 0.75) AS p75_minutes,
        quantile_cont(fa.minutes_to_action, 0.90) AS p90_minutes,
        -- FALSE while some of the cohort is still inside its 30-day window.
        c.cohort_week + 6 + 30 <= any_value(dw.data_end)::DATE         AS seen_30d,
        -- NULL until the whole cohort has lived through days 28 to 34.
        CASE WHEN c.cohort_week + 6 + 34 <= any_value(dw.data_end)::DATE
             THEN count(w4.user_id) / count(*) END                     AS w4_retention
    FROM cohorts AS c
    CROSS JOIN data_window AS dw
    LEFT JOIN first_action AS fa ON fa.user_id = c.user_id
    LEFT JOIN week_4_active AS w4 ON w4.user_id = c.user_id
    GROUP BY c.cohort_week
),

scored AS (
    SELECT
        *,
        avg(w4_retention) OVER ()         AS avg_w4_retention,
        stddev_samp(w4_retention) OVER () AS sd_w4_retention
    FROM by_cohort
)

SELECT
    *,
    (w4_retention - avg_w4_retention) / nullif(sd_w4_retention, 0)                AS z_score,
    coalesce(w4_retention < avg_w4_retention - 2 * sd_w4_retention, FALSE)        AS is_anomalous
FROM scored
ORDER BY cohort_week;
