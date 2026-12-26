-- Repeat purchase rate and customer order-frequency segmentation
WITH customer_orders AS (
    SELECT
        c.customer_unique_id,
        COUNT(DISTINCT o.order_id) AS order_count,
        MIN(o.order_purchase_timestamp) AS first_order_ts,
        MAX(o.order_purchase_timestamp) AS last_order_ts
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
),
customer_gmv AS (
    SELECT
        c.customer_unique_id,
        SUM(oi.price + oi.freight_value) AS lifetime_gmv
    FROM orders o
    JOIN customers c ON c.customer_id = o.customer_id
    JOIN order_items oi ON oi.order_id = o.order_id
    WHERE o.order_status = 'delivered'
    GROUP BY c.customer_unique_id
)
SELECT
    COUNT(*) AS total_unique_customers,
    SUM(CASE WHEN co.order_count >= 2 THEN 1 ELSE 0 END) AS repeat_customers,
    ROUND(100.0 * SUM(CASE WHEN co.order_count >= 2 THEN 1 ELSE 0 END) / COUNT(*), 2) AS repeat_purchase_rate_pct,
    ROUND(AVG(cg.lifetime_gmv), 2) AS avg_ltv_all,
    ROUND(AVG(CASE WHEN co.order_count >= 2 THEN cg.lifetime_gmv END), 2) AS avg_ltv_repeat,
    ROUND(AVG(CASE WHEN co.order_count = 1 THEN cg.lifetime_gmv END), 2) AS avg_ltv_one_time
FROM customer_orders co
JOIN customer_gmv cg ON cg.customer_unique_id = co.customer_unique_id;
