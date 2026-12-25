-- Business question: at which step between signup and upgrade do we lose users, and
-- does the loss differ by platform or acquisition channel?
--
-- The funnel is strict: a user counts at a step only after reaching every earlier
-- step, in time order. Recent signups have had less time to upgrade.

WITH signups AS (
    SELECT user_id, platform, channel, signup_timestamp
    FROM users
),

onboarding_started AS (
    SELECT s.user_id, min(e.event_timestamp) AS reached_at
    FROM signups AS s
    JOIN events AS e
        ON e.user_id = s.user_id
        AND e.event_name = 'onboarding_start'
        AND e.event_timestamp >= s.signup_timestamp
    GROUP BY s.user_id
),

onboarding_completed AS (
    SELECT p.user_id, min(e.event_timestamp) AS reached_at
    FROM onboarding_started AS p
    JOIN events AS e
        ON e.user_id = p.user_id
        AND e.event_name = 'onboarding_complete'
        AND e.event_timestamp >= p.reached_at
    GROUP BY p.user_id
),

first_feature AS (
    SELECT p.user_id, min(e.event_timestamp) AS reached_at
    FROM onboarding_completed AS p
    JOIN events AS e
        ON e.user_id = p.user_id
        AND e.event_name IN ('feature_a_used', 'feature_b_used', 'feature_c_used')
        AND e.event_timestamp >= p.reached_at
    GROUP BY p.user_id
),

upgraded AS (
    SELECT p.user_id, min(e.event_timestamp) AS reached_at
    FROM first_feature AS p
    JOIN events AS e
        ON e.user_id = p.user_id
        AND e.event_name = 'upgrade_to_premium'
        AND e.event_timestamp >= p.reached_at
    GROUP BY p.user_id
),

counts AS (
    SELECT
        CASE
            WHEN grouping(s.platform) = 0 THEN 'platform'
            WHEN grouping(s.channel) = 0 THEN 'channel'
            ELSE 'all'
        END                                  AS segment_type,
        coalesce(s.platform, s.channel, 'all users') AS segment,
        count(*)                             AS n_signup,
        count(os.user_id)                    AS n_onboarding_start,
        count(oc.user_id)                    AS n_onboarding_complete,
        count(ff.user_id)                    AS n_first_feature_use,
        count(up.user_id)                    AS n_upgrade
    FROM signups AS s
    LEFT JOIN onboarding_started   AS os ON os.user_id = s.user_id
    LEFT JOIN onboarding_completed AS oc ON oc.user_id = s.user_id
    LEFT JOIN first_feature        AS ff ON ff.user_id = s.user_id
    LEFT JOIN upgraded             AS up ON up.user_id = s.user_id
    GROUP BY GROUPING SETS ((), (s.platform), (s.channel))
),

steps AS (
    SELECT segment_type, segment, 1 AS step_order, 'signup' AS step, n_signup AS users FROM counts
    UNION ALL
    SELECT segment_type, segment, 2, 'onboarding_start', n_onboarding_start FROM counts
    UNION ALL
    SELECT segment_type, segment, 3, 'onboarding_complete', n_onboarding_complete FROM counts
    UNION ALL
    SELECT segment_type, segment, 4, 'first_feature_use', n_first_feature_use FROM counts
    UNION ALL
    SELECT segment_type, segment, 5, 'upgrade', n_upgrade FROM counts
)

SELECT
    segment_type,
    segment,
    step_order,
    step,
    users,
    users / nullif(lag(users) OVER by_segment, 0)         AS step_conversion,
    1 - users / nullif(lag(users) OVER by_segment, 0)     AS step_drop_off,
    lag(users) OVER by_segment - users                    AS users_lost,
    users / nullif(first_value(users) OVER by_segment, 0) AS overall_conversion
FROM steps
WINDOW by_segment AS (PARTITION BY segment_type, segment ORDER BY step_order)
ORDER BY segment_type, segment, step_order;
