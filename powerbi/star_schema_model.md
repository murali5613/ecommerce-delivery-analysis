# Power BI Star Schema & Import Guide

## Tables exported in `powerbi/exports/`
1. **`fact_order_delivery_reviews.csv`** — Order-grain fact table (delivery delay, late flag, review score, GMV, state)
2. **`fact_monthly_revenue.csv`** — Monthly aggregated revenue, MoM growth, and 3-month rolling GMV
3. **`fact_weekly_forecast.csv`** — 8-week-ahead actual vs ETS forecast vs seasonal naive baseline
4. **`dim_state_performance.csv`** — State-level SLA & review rollup (joined on `customer_state`)
5. **`dim_top_sellers.csv`** — Top sellers by revenue (30+ orders) with late % and delay risk quartile

## Relationships
- `dim_state_performance[customer_state]` **1 : *** `fact_order_delivery_reviews[customer_state]`
- Import measures from [`DAX_measures.dax`](DAX_measures.dax)

## Recommended Report Pages
1. **Executive Overview:** KPI cards (GMV, Orders, AOV, Late %, Review Drop), monthly GMV trend, state choropleth
2. **Delivery & Customer Satisfaction:** Delay bucket bar chart, 1-star review risk card, seller SLA leaderboard
3. **Demand Forecasting:** Weekly actual vs ETS forecast vs 4-week seasonal naive baseline with MAPE card
