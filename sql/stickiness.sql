-- Business question: how many people use the app each day, week and month, and how
-- often does a monthly user come back on a given day (DAU / MAU)?
--
-- Active means at least one session_start. WAU and MAU are rolling 7-day and
-- 30-day distinct users ending on activity_date.

WITH user_days AS (
    SELECT DISTINCT user_id, event_timestamp::DATE AS active_date
    FROM events
    WHERE event_name = 'session_start'
),

calendar AS (
    SELECT unnest(generate_series(data_start::DATE, data_end::DATE, INTERVAL 1 DAY))::DATE
               AS activity_date
    FROM data_window
),

-- Each active day counts towards the 30 rolling windows that contain it.
rolling AS (
    SELECT
        c.activity_date,
        count(DISTINCT d.user_id) FILTER (d.active_date = c.activity_date)     AS dau,
        count(DISTINCT d.user_id) FILTER (d.active_date > c.activity_date - 7) AS wau,
        count(DISTINCT d.user_id)                                              AS mau
    FROM calendar AS c
    LEFT JOIN user_days AS d
        ON d.active_date BETWEEN c.activity_date - 29 AND c.activity_date
    GROUP BY c.activity_date
)

SELECT
    activity_date,
    dau,
    wau,
    mau,
    dau / nullif(mau, 0)                             AS dau_mau,
    avg(dau) OVER last_7_days                        AS dau_7d_avg,
    avg(dau / nullif(mau, 0)) OVER last_7_days       AS dau_mau_7d_avg,
    isodow(activity_date) >= 6                       AS is_weekend,
    -- MAU is understated until 30 days of history exist.
    row_number() OVER (ORDER BY activity_date) >= 30 AS has_full_mau_window
FROM rolling
WINDOW last_7_days AS (ORDER BY activity_date ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)
ORDER BY activity_date;
