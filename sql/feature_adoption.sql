-- Business question: how many users adopt each feature in their first 7 and 30 days,
-- and do early adopters retain better than users who do not adopt?
--
-- Retention is measured in week 4 (days 28 to 34), after the 3-day and 7-day adoption
-- windows have closed, so it cannot overlap them. The gap is a correlation: keen
-- users both explore more and stay longer. The 'onboarded users' rows remove one
-- obvious confounder by comparing only people who completed onboarding.

WITH base AS (
    SELECT
        u.user_id,
        u.signup_timestamp,
        u.signup_timestamp::DATE + 34 <= dw.data_end::DATE              AS seen_week_4,
        u.signup_timestamp + INTERVAL 7 DAY <= dw.data_end              AS seen_7d,
        u.signup_timestamp + INTERVAL 30 DAY <= dw.data_end             AS seen_30d
    FROM users AS u
    CROSS JOIN data_window AS dw
),

user_flags AS (
    SELECT
        b.user_id,
        coalesce(bool_or(e.event_name = 'onboarding_complete'), FALSE)  AS onboarded,
        coalesce(bool_or(
            e.event_name = 'session_start'
            AND e.event_timestamp::DATE - b.signup_timestamp::DATE BETWEEN 28 AND 34
        ), FALSE)                                                       AS active_week_4
    FROM base AS b
    LEFT JOIN events AS e USING (user_id)
    GROUP BY b.user_id
),

first_use AS (
    SELECT user_id, replace(event_name, '_used', '') AS feature, event_timestamp AS first_used_at
    FROM events
    WHERE event_name IN ('feature_a_used', 'feature_b_used', 'feature_c_used')
    QUALIFY row_number() OVER (PARTITION BY user_id, event_name ORDER BY event_timestamp) = 1
),

user_features AS (
    SELECT
        b.*,
        f.onboarded,
        f.active_week_4,
        features.feature,
        coalesce(fu.first_used_at < b.signup_timestamp + INTERVAL 3 DAY, FALSE)  AS adopted_3d,
        coalesce(fu.first_used_at < b.signup_timestamp + INTERVAL 7 DAY, FALSE)  AS adopted_7d,
        coalesce(fu.first_used_at < b.signup_timestamp + INTERVAL 30 DAY, FALSE) AS adopted_30d
    FROM base AS b
    JOIN user_flags AS f USING (user_id)
    CROSS JOIN (VALUES ('feature_a'), ('feature_b'), ('feature_c')) AS features (feature)
    LEFT JOIN first_use AS fu
        ON fu.user_id = b.user_id AND fu.feature = features.feature
),

populations AS (
    SELECT 'all users' AS population, * FROM user_features
    UNION ALL
    SELECT 'onboarded users' AS population, * FROM user_features WHERE onboarded
),

summary AS (
    SELECT
        population,
        feature,
        count(*) FILTER (seen_week_4)                                             AS users_seen_week_4,
        count(*) FILTER (seen_week_4 AND adopted_3d)                              AS adopters_3d,
        avg(adopted_7d::INTEGER) FILTER (seen_7d)                                 AS pct_adopted_7d,
        avg(adopted_30d::INTEGER) FILTER (seen_30d)                               AS pct_adopted_30d,
        avg(active_week_4::INTEGER) FILTER (seen_week_4 AND adopted_3d)           AS w4_retention_adopters_3d,
        avg(active_week_4::INTEGER) FILTER (seen_week_4 AND NOT adopted_3d)       AS w4_retention_non_adopters_3d,
        avg(active_week_4::INTEGER) FILTER (seen_week_4 AND adopted_7d)           AS w4_retention_adopters_7d,
        avg(active_week_4::INTEGER) FILTER (seen_week_4 AND NOT adopted_7d)       AS w4_retention_non_adopters_7d
    FROM populations
    GROUP BY population, feature
)

SELECT
    *,
    w4_retention_adopters_3d / nullif(w4_retention_non_adopters_3d, 0) AS retention_ratio_3d,
    w4_retention_adopters_7d / nullif(w4_retention_non_adopters_7d, 0) AS retention_ratio_7d,
    rank() OVER (
        PARTITION BY population
        ORDER BY w4_retention_adopters_3d / nullif(w4_retention_non_adopters_3d, 0) DESC
    )                                                                  AS ratio_rank
FROM summary
ORDER BY population, feature;
