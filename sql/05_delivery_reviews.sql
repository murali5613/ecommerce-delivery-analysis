-- Order-level delivery delay vs deduplicated review score
WITH review_dedup AS (
    SELECT order_id, AVG(review_score) AS review_score
    FROM order_reviews
    WHERE review_score IS NOT NULL
    GROUP BY order_id
),
order_gmv AS (
    SELECT order_id, SUM(price + freight_value) AS gmv
    FROM order_items
    GROUP BY order_id
)
SELECT
    o.order_id,
    c.customer_state,
    o.order_purchase_timestamp,
    o.order_delivered_customer_date,
    o.order_estimated_delivery_date,
    ROUND(julianday(o.order_delivered_customer_date) - julianday(o.order_purchase_timestamp), 2) AS actual_delivery_days,
    ROUND(julianday(date(o.order_delivered_customer_date)) - julianday(date(o.order_estimated_delivery_date)), 2) AS delay_days,
    CASE WHEN date(o.order_delivered_customer_date) > date(o.order_estimated_delivery_date) THEN 1 ELSE 0 END AS is_late,
    r.review_score,
    COALESCE(og.gmv, 0.0) AS gmv
FROM orders o
JOIN customers c ON c.customer_id = o.customer_id
JOIN review_dedup r ON r.order_id = o.order_id
LEFT JOIN order_gmv og ON og.order_id = o.order_id
WHERE o.order_status = 'delivered'
  AND o.order_delivered_customer_date IS NOT NULL
  AND o.order_estimated_delivery_date IS NOT NULL;
