-- Monthly revenue, orders, AOV, and month-over-month growth using CTEs and window functions
WITH order_totals AS (
    SELECT
        o.order_id,
        strftime('%Y-%m', o.order_purchase_timestamp) AS order_month,
        SUM(oi.price) AS item_revenue,
        SUM(oi.freight_value) AS freight_revenue,
        SUM(oi.price + oi.freight_value) AS gmv
    FROM orders o
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.order_status = 'delivered'
      AND o.order_purchase_timestamp IS NOT NULL
    GROUP BY o.order_id, order_month
),
monthly AS (
    SELECT
        order_month,
        COUNT(DISTINCT order_id) AS delivered_orders,
        ROUND(SUM(gmv), 2) AS total_gmv,
        ROUND(SUM(item_revenue), 2) AS total_item_revenue,
        ROUND(AVG(gmv), 2) AS avg_order_value
    FROM order_totals
    GROUP BY order_month
)
SELECT
    order_month,
    delivered_orders,
    total_gmv,
    total_item_revenue,
    avg_order_value,
    LAG(total_gmv) OVER (ORDER BY order_month) AS prev_month_gmv,
    ROUND(
        100.0 * (total_gmv - LAG(total_gmv) OVER (ORDER BY order_month))
        / NULLIF(LAG(total_gmv) OVER (ORDER BY order_month), 0),
        2
    ) AS mom_growth_pct,
    ROUND(
        AVG(total_gmv) OVER (ORDER BY order_month ROWS BETWEEN 2 PRECEDING AND CURRENT ROW),
        2
    ) AS gmv_3m_rolling_avg
FROM monthly
ORDER BY order_month;
