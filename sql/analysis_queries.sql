-- Run these on the Lakehouse SQL analytics endpoint (T-SQL, read-only).
-- They answer the questions a marketplace team usually asks first.

-- 1. Monthly net value and platform fee
SELECT
    DATEFROMPARTS(YEAR(booking_date), MONTH(booking_date), 1) AS month_start,
    COUNT(*)                                                  AS bookings,
    SUM(gross_value)                                          AS gross_value,
    SUM(refund_amount)                                        AS refunds,
    SUM(net_value)                                            AS net_value,
    SUM(platform_fee)                                         AS platform_fee
FROM fact_bookings
GROUP BY DATEFROMPARTS(YEAR(booking_date), MONTH(booking_date), 1)
ORDER BY month_start;

-- 2. Cancellation rate by category
SELECT
    category,
    COUNT(*) AS bookings,
    SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancelled,
    CAST(100.0 * SUM(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) / COUNT(*) AS DECIMAL(5,2)) AS cancel_pct
FROM fact_bookings
GROUP BY category
ORDER BY cancel_pct DESC;

-- 3. Top 10 talents by net value (completed bookings only)
SELECT TOP 10
    t.talent_id,
    t.full_name,
    t.category,
    t.city,
    COUNT(*)         AS completed_bookings,
    SUM(f.net_value) AS net_value,
    t.rating
FROM fact_bookings f
JOIN dim_talent t ON t.talent_id = f.talent_id
WHERE f.status = 'completed'
GROUP BY t.talent_id, t.full_name, t.category, t.city, t.rating
ORDER BY net_value DESC;

-- 4. Repeat clients: how much of the business comes from people who booked more than once
SELECT
    c.is_repeat_client,
    COUNT(DISTINCT c.client_id) AS clients,
    SUM(f.net_value)            AS net_value
FROM dim_client c
JOIN fact_bookings f ON f.client_id = c.client_id
GROUP BY c.is_repeat_client;

-- 5. Wedding season vs rest of the year (average booking value)
SELECT
    d.is_wedding_season,
    COUNT(*)                     AS bookings,
    AVG(CAST(f.quoted_amount AS FLOAT)) AS avg_booking_value
FROM fact_bookings f
JOIN dim_date d ON d.date = f.booking_date
GROUP BY d.is_wedding_season;

-- 6. Money still held in escrow (paid, event done or upcoming, not yet released)
SELECT
    COUNT(*)         AS bookings_waiting,
    SUM(gross_value) AS amount_held
FROM fact_bookings
WHERE status IN ('confirmed', 'completed')
  AND gross_value > 0
  AND escrow_released_date IS NULL;
