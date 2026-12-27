# E-Commerce Delivery & Sales Analysis (Olist)

End-to-end SQL, statistical inference, time-series forecasting, and an interactive HTML/Chart.js dashboard (plus Power BI-ready star-schema CSVs & DAX measures) on **99,441 real Brazilian e-commerce orders** (`96,478` delivered) across 7 relational tables in SQLite.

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

Across **95,824** delivered and reviewed orders (`7,661` late = **7.99%**):

- **On-time mean review:** **4.29 ★** (`6.6%` 1-star)
- **Late mean review:** **2.57 ★** (`46.1%` 1-star — **7.0× higher 1-star risk**)
- **Difference (Late − On-time):** **−1.73 stars**, **95% CI [−1.77, −1.69]**
- **Tests:** Welch's `t = −89.38` (`p < 1e-100`), Mann–Whitney U (`p < 1e-100`), Cohen's `d = −1.45` (very large effect)

![Delivery Delay vs Reviews](reports/figures/delivery_delay_vs_reviews.png)

### Actionable Recommendation

There is a sharp satisfaction cliff past **3 days late**: 1-star reviews jump from **13.8%** (`1–3d late`) to **53.0%** (`4–7d late`) and **68.7%** (`7+d late`). **Action:** Add a 2–3 day carrier ETA buffer and negotiate regional SLA routing upgrades in the worst major states (**CE 15.2%**, **BA 13.7%**, **RJ 13.3%** late vs **SP 5.8%**, **PR 4.9%**), plus trigger proactive apology/voucher outreach at day 3 late.

![State Late Delivery](reports/figures/state_late_delivery.png)

## 8-Week-Ahead Weekly Order Volume Forecast

Evaluated on an 8-week held-out horizon (`2018-07-02` to `2018-08-20`, trained on 77 prior weeks):

| Model | MAE | RMSE | MAPE |
| --- | ---: | ---: | ---: |
| Seasonal Naive (52-week annual) | 663.4 | 733.9 | 39.06% |
| Seasonal Naive (4-week cycle) | 383.1 | 401.1 | 24.47% |
| Damped Holt–Winters (seasonal=4) | 328.4 | 357.1 | 21.25% |
| **Damped Trend ETS (best)** | **325.5** | **361.9** | **20.60%** |

Error dropped by **3.87 percentage points** vs 4-week seasonal naive (and **18.46 pp** vs 52-week annual naive).

![Weekly Order Forecast](reports/figures/weekly_order_forecast.png)

## Repository Highlights

- `sql/` — 5 analytical SQL scripts (`JOIN`s, CTEs, `LAG`, rolling window averages, `RANK`, `NTILE`, deduplication)
- `powerbi/` — **Power BI-ready data model package** (clean star-schema CSV exports, [`DAX_measures.dax`](powerbi/DAX_measures.dax), and [`star_schema_model.md`](powerbi/star_schema_model.md); no `.pbix` binary file included — import the CSVs and DAX measures into Power BI Desktop on Windows)
- `dashboard/index.html` — working standalone interactive HTML/Chart.js executive dashboard (open directly in any browser)

## Quickstart

```bash
pip install -r requirements.txt
# Place Olist CSVs in data/raw/
PYTHONPATH=src python -m ecommerce_analysis.run_pipeline
PYTHONPATH=src pytest -v
```
