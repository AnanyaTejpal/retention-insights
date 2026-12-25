-- Business question: what share of each weekly signup cohort is still active 0 to 12
-- weeks later, and which channels and platforms retain best?
--
-- Week N covers days 7N to 7N+6 after the user's own signup date, so week 0 is 100%
-- by definition. A cell is returned only when the whole cohort has lived through
-- that week. Output is long format, ready to pivot into a heatmap.

WITH cohorts AS (
    SELECT
        user_id,
        platform,
        channel,
        signup_timestamp::DATE                     AS signup_date,
        date_trunc('week', signup_timestamp)::DATE AS cohort_week
    FROM users
),

activity AS (
    SELECT DISTINCT
        c.user_id,
        (e.event_timestamp::DATE - c.signup_date) // 7 AS week_number
    FROM cohorts AS c
    JOIN events AS e USING (user_id)
    WHERE e.event_name = 'session_start'
),

-- One row per user and observable week, so weeks with no activity count as zero.
user_weeks AS (
    SELECT c.user_id, c.platform, c.channel, c.cohort_week, w.week_number
    FROM cohorts AS c
    CROSS JOIN (SELECT unnest(range(0, 13)) AS week_number) AS w
    CROSS JOIN data_window AS dw
    -- The last member of a cohort signs up 6 days after cohort_week.
    WHERE c.cohort_week + 6 + (7 * w.week_number + 6)::INTEGER <= dw.data_end::DATE
),

rates AS (
    SELECT
        CASE
            WHEN grouping(uw.cohort_week) = 0 THEN 'cohort_week'
            WHEN grouping(uw.channel) = 0 THEN 'channel'
            WHEN grouping(uw.platform) = 0 THEN 'platform'
            ELSE 'all'
        END                                                  AS segment_type,
        coalesce(strftime(uw.cohort_week, '%Y-%m-%d'), uw.channel, uw.platform, 'all users')
                                                             AS segment,
        uw.week_number,
        count(*)                                             AS eligible_users,
        count(a.user_id)                                     AS retained_users
    FROM user_weeks AS uw
    LEFT JOIN activity AS a
        ON a.user_id = uw.user_id AND a.week_number = uw.week_number
    GROUP BY GROUPING SETS (
        (uw.week_number),
        (uw.week_number, uw.cohort_week),
        (uw.week_number, uw.channel),
        (uw.week_number, uw.platform)
    )
)

SELECT
    segment_type,
    segment,
    week_number,
    eligible_users,
    retained_users,
    retained_users / eligible_users AS retention_rate,
    retained_users / eligible_users
        - lag(retained_users / eligible_users) OVER (
            PARTITION BY segment_type, segment ORDER BY week_number
        )                           AS change_vs_previous_week
FROM rates
ORDER BY segment_type, segment, week_number;
