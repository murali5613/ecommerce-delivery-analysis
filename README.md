# E-Commerce Delivery & Sales Analysis (Olist)

End-to-end SQL, statistical inference, rolling time-series forecasting, and an interactive HTML/Chart.js dashboard (plus Power BI-ready star-schema CSVs & DAX measures) on **99,441 real Brazilian e-commerce orders** (`96,478` delivered) across 7 relational tables in SQLite.

![Monthly Revenue Trend](reports/figures/monthly_revenue_trend.png)

## Executive KPIs

| Metric | Value |
| --- | ---: |
| Total Orders | 99,441 |
| Delivered Orders | 96,478 |
| Delivered GMV | R$ 15.42M |
| Average Order Value (AOV) | R$ 159.83 |
| Unique Customers | 93,358 |
| Repeat Purchase Rate | 3.00% (2,801 customers) |
| Avg LTV (Repeat vs One-Time) | R$ 308.53 vs R$ 160.73 |

## Hypothesis Test: Does Late Delivery Lower Review Scores?

Comparing **calendar dates** (`date(order_delivered_customer_date) > date(order_estimated_delivery_date)`, since `order_estimated_delivery_date` is stored at `00:00:00` — comparing raw timestamps wrongly flags 1,292 same-day deliveries as late) across **95,824** delivered and reviewed orders (`6,381` late = **6.66%**):

- **On-time mean review:** **4.29 ★** (`6.6%` 1-star)
- **Late mean review:** **2.27 ★** (`53.7%` 1-star — **8.15× higher 1-star risk**)
- **Difference (Late − On-time):** **−2.02 stars**, **95% CI [−2.06, −1.98]**
- **Tests:** Welch's `t = −100.74` (`p < 1e-100`), Mann–Whitney U (`p < 1e-100`), Cohen's `d = −1.71` (very large effect)

![Delivery Delay vs Reviews](reports/figures/delivery_delay_vs_reviews.png)

### Regional Delay Hotspots & Recommendation

Worst 3 major states (≥1,000 orders, calendar-date basis): **CE (13.7% late)**, **RJ (11.9% late, 12,211 orders)**, **BA (11.9% late)**. **Action:** Add a 2–3 day dynamic ETA buffer and tighten regional carrier SLAs in CE, RJ, and BA, plus trigger proactive customer outreach before deliveries slip past day 3 late.

![State Late Delivery](reports/figures/state_late_delivery.png)

## 8-Week Weekly Order Volume Forecast (5-Window Rolling Backtest)

Single holdout window (`2018-07-02` to `2018-08-20`): Damped Trend ETS **20.6% MAPE** vs 4-week seasonal naive **24.5%** and 52-week annual naive **39.1%**.

However, **across 5 rolling expanding-origin cutoffs (8-week horizon, 4-week step), ETS does NOT consistently beat the 4-week seasonal naive baseline** — naive won **3 of 5 windows**, and ETS only won overall mean MAPE because of a single sharp trailing dip at the `2018-05-28` cutoff (Brazil truckers' strike period):

| Cutoff Week | 4w Seasonal Naive MAPE | Damped Trend ETS MAPE | Damped Holt–Winters MAPE |
| --- | ---: | ---: | ---: |
| 2018-03-05 | **8.23%** | 20.64% | 10.68% |
| 2018-04-02 | **14.46%** | 16.42% | 22.23% |
| 2018-04-30 | **23.33%** | 26.01% | 33.98% |
| 2018-05-28 | 45.26% | **16.96%** | 38.85% |
| 2018-06-25 | 24.47% | **20.60%** | 21.25% |
| **Mean across 5 windows** | **23.15%** | **20.13%** | **25.40%** |
| **Median across 5 windows** | **23.33%** | **20.60%** | **22.23%** |

**Takeaway:** Damped-trend ETS is more robust to trailing volume shocks (max error `26.0%` vs `45.3%` naive), while simple 4-week seasonal naive performed better during steady periods. Neither model should be described as universally beating the other on this 85-week series.

![Weekly Order Forecast](reports/figures/weekly_order_forecast.png)

## Repository Highlights

- `sql/` — 5 analytical SQL scripts (`JOIN`s, CTEs, `LAG`, rolling window averages, `RANK`, `NTILE`, deduplication, calendar-date `date()` SLA checks)
- `powerbi/` — **Power BI-ready data model package** (clean star-schema CSV exports, [`DAX_measures.dax`](powerbi/DAX_measures.dax), and [`star_schema_model.md`](powerbi/star_schema_model.md); no `.pbix` binary file included)
- `dashboard/index.html` — working standalone interactive HTML/Chart.js executive dashboard (open directly in any browser)

## Quickstart

```bash
pip install -r requirements.txt
# Place Olist CSVs in data/raw/
PYTHONPATH=src python -m ecommerce_analysis.run_pipeline
PYTHONPATH=src pytest -v
```
