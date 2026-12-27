-- Seller performance leaderboard with SLA breach rate, GMV rank, and review quality
WITH order_review_dedup AS (
    SELECT order_id, AVG(review_score) AS avg_review_score
    FROM order_reviews
    WHERE review_score IS NOT NULL
    GROUP BY order_id
),
seller_orders AS (
    SELECT
        oi.seller_id,
        s.seller_state,
        oi.order_id,
        SUM(oi.price) AS seller_item_gmv,
        MAX(
            CASE
                WHEN date(o.order_delivered_customer_date) > date(o.order_estimated_delivery_date) THEN 1
                ELSE 0
            END
        ) AS is_late,
        MAX(r.avg_review_score) AS review_score
    FROM order_items oi
    JOIN orders o ON o.order_id = oi.order_id
    JOIN sellers s ON s.seller_id = oi.seller_id
    LEFT JOIN order_review_dedup r ON r.order_id = oi.order_id
    WHERE o.order_status = 'delivered'
      AND o.order_delivered_customer_date IS NOT NULL
      AND o.order_estimated_delivery_date IS NOT NULL
    GROUP BY oi.seller_id, s.seller_state, oi.order_id
),
seller_metrics AS (
    SELECT
        seller_id,
        seller_state,
        COUNT(*) AS orders_fulfilled,
        ROUND(SUM(seller_item_gmv), 2) AS total_revenue,
        ROUND(100.0 * AVG(is_late), 2) AS late_delivery_rate_pct,
        ROUND(AVG(review_score), 2) AS avg_review_score
    FROM seller_orders
    GROUP BY seller_id, seller_state
    HAVING COUNT(*) >= 30
)
SELECT
    seller_id,
    seller_state,
    orders_fulfilled,
    total_revenue,
    late_delivery_rate_pct,
    avg_review_score,
    RANK() OVER (ORDER BY total_revenue DESC) AS revenue_rank,
    NTILE(4) OVER (ORDER BY late_delivery_rate_pct DESC) AS delay_risk_quartile
FROM seller_metrics
ORDER BY total_revenue DESC
LIMIT 25;
