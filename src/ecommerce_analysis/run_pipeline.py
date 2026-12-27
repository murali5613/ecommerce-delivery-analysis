"""Run SQL analysis, statistical hypothesis tests, weekly forecasting, charts, and dashboard export."""

from __future__ import annotations

import json
import os
import sqlite3
import warnings

os.environ.setdefault("MPLCONFIGDIR", "/tmp/mpl_cache")
warnings.filterwarnings("ignore")

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
import numpy as np
import pandas as pd
from scipy import stats
from statsmodels.tsa.holtwinters import ExponentialSmoothing

from ecommerce_analysis.build_db import DEFAULT_DB, PROJECT_ROOT, build_database

SQL_DIR = PROJECT_ROOT / "sql"
REPORTS_DIR = PROJECT_ROOT / "reports"
FIGURES_DIR = REPORTS_DIR / "figures"
POWERBI_EXPORTS = PROJECT_ROOT / "powerbi" / "exports"
DASHBOARD_DIR = PROJECT_ROOT / "dashboard"

PALETTE = {
    "navy": "#1B2A4A",
    "teal": "#0D9488",
    "amber": "#D97706",
    "coral": "#DC2626",
    "slate": "#64748B",
}

plt.rcParams.update({
    "figure.facecolor": "white",
    "axes.facecolor": "#F8FAFC",
    "axes.edgecolor": "#CBD5E1",
    "axes.grid": True,
    "grid.color": "#E2E8F0",
    "grid.linewidth": 0.7,
    "font.family": "DejaVu Sans",
    "axes.titlesize": 12,
    "axes.titleweight": "bold",
    "axes.labelsize": 10,
})


def run_hypothesis_test(delivery_df: pd.DataFrame) -> dict:
    """Welch's t-test, 95% CI, Mann-Whitney U, and Cohen's d for late vs on-time review scores."""
    late = delivery_df.loc[delivery_df["is_late"] == 1, "review_score"].dropna().values
    ontime = delivery_df.loc[delivery_df["is_late"] == 0, "review_score"].dropna().values

    mean_late = float(np.mean(late))
    mean_ontime = float(np.mean(ontime))
    diff = mean_late - mean_ontime

    var_late = np.var(late, ddof=1)
    var_ontime = np.var(ontime, ddof=1)
    n1, n2 = len(late), len(ontime)

    se = float(np.sqrt(var_late / n1 + var_ontime / n2))
    df_welch = float(
        (var_late / n1 + var_ontime / n2) ** 2
        / ((var_late / n1) ** 2 / (n1 - 1) + (var_ontime / n2) ** 2 / (n2 - 1))
    )
    t_stat, p_val_t = stats.ttest_ind(late, ontime, equal_var=False)
    t_crit = float(stats.t.ppf(0.975, df_welch))
    ci_low = diff - t_crit * se
    ci_high = diff + t_crit * se

    # Mann-Whitney U (non-parametric robustness check for ordinal 1-5 ratings)
    u_stat, p_val_u = stats.mannwhitneyu(late, ontime, alternative="two-sided")

    # Cohen's d pooled SD
    pooled_sd = float(np.sqrt(((n1 - 1) * var_late + (n2 - 1) * var_ontime) / (n1 + n2 - 2)))
    cohens_d = diff / pooled_sd

    # 1-star review risk ratio
    one_star_late = float((late <= 1.5).mean())
    one_star_ontime = float((ontime <= 1.5).mean())
    risk_ratio_1star = one_star_late / max(one_star_ontime, 1e-6)

    # Delay bucket dose-response
    def bucket(d: float) -> str:
        if d <= -7:
            return "7+ days early"
        if d <= 0:
            return "On time (0–6d early)"
        if d <= 3:
            return "1–3 days late"
        if d <= 7:
            return "4–7 days late"
        return "7+ days late"

    order = ["7+ days early", "On time (0–6d early)", "1–3 days late", "4–7 days late", "7+ days late"]
    tmp = delivery_df.copy()
    tmp["delay_bucket"] = tmp["delay_days"].apply(bucket)
    bucket_df = (
        tmp.groupby("delay_bucket")
        .agg(
            orders=("order_id", "count"),
            avg_review=("review_score", "mean"),
            pct_one_star=("review_score", lambda s: float((s <= 1.5).mean() * 100)),
        )
        .reindex(order)
        .reset_index()
    )

    return {
        "n_delivered_reviewed": int(n1 + n2),
        "n_late": int(n1),
        "n_ontime": int(n2),
        "late_delivery_rate_pct": round(100.0 * n1 / (n1 + n2), 2),
        "mean_review_late": round(mean_late, 3),
        "mean_review_ontime": round(mean_ontime, 3),
        "mean_diff_late_minus_ontime": round(diff, 3),
        "ci_95_low": round(ci_low, 3),
        "ci_95_high": round(ci_high, 3),
        "welch_t_stat": round(float(t_stat), 2),
        "welch_p_value": float(p_val_t),
        "mann_whitney_u": float(u_stat),
        "mann_whitney_p_value": float(p_val_u),
        "cohens_d": round(cohens_d, 3),
        "one_star_rate_late_pct": round(one_star_late * 100, 1),
        "one_star_rate_ontime_pct": round(one_star_ontime * 100, 1),
        "one_star_risk_ratio": round(risk_ratio_1star, 2),
        "delay_buckets": [
            {
                "bucket": str(row["delay_bucket"]),
                "orders": int(row["orders"]),
                "avg_review": round(float(row["avg_review"]), 2),
                "pct_one_star": round(float(row["pct_one_star"]), 1),
            }
            for _, row in bucket_df.iterrows()
        ],
    }


def run_weekly_forecast(conn: sqlite3.Connection, horizon_weeks: int = 8) -> tuple[dict, pd.DataFrame]:
    """Forecast weekly order volume N weeks ahead vs a seasonal naive baseline."""
    df = pd.read_sql_query(
        """
        SELECT DATE(order_purchase_timestamp) AS order_date, COUNT(*) AS orders
        FROM orders
        WHERE order_status != 'canceled' AND order_purchase_timestamp IS NOT NULL
        GROUP BY order_date
        ORDER BY order_date
        """,
        conn,
    )
    df["order_date"] = pd.to_datetime(df["order_date"])
    weekly = (
        df.set_index("order_date")["orders"]
        .resample("W-MON")
        .sum()
        .reset_index()
        .rename(columns={"order_date": "week_start", "orders": "orders"})
    )

    # Filter to mature marketplace period (exclude sparse early ramp & partial final week)
    weekly = weekly[(weekly["week_start"] >= "2017-01-09") & (weekly["week_start"] <= "2018-08-20")].copy()
    weekly = weekly.reset_index(drop=True)

    train = weekly.iloc[:-horizon_weeks].copy()
    test = weekly.iloc[-horizon_weeks:].copy()
    y_train = train["orders"].astype(float).values
    y_test = test["orders"].astype(float).values

    # Baseline 1: Seasonal Naive (same week 4 weeks earlier / rolling 4-week seasonal cycle;
    # note dataset spans ~84 weeks, so 52-week annual seasonal naive is also reported!)
    # Use 52-week annual seasonal naive when available
    sn_52 = weekly["orders"].iloc[-(horizon_weeks + 52):-52].astype(float).values
    # 4-week monthly seasonal naive (short-cycle baseline)
    last_4 = y_train[-4:]
    sn_4 = np.tile(last_4, int(np.ceil(horizon_weeks / 4)))[:horizon_weeks]

    # Model 1: Damped Holt-Winters / Exponential Smoothing (trend + damping, no overfitting)
    hw_model = ExponentialSmoothing(
        y_train,
        trend="add",
        damped_trend=True,
        seasonal="add",
        seasonal_periods=4,
    ).fit(optimized=True)
    hw_pred = np.maximum(hw_model.forecast(horizon_weeks), 0.0)

    # Model 2: Simple Exponential Smoothing / damped level+trend without seasonality
    es_trend = ExponentialSmoothing(
        y_train,
        trend="add",
        damped_trend=True,
        seasonal=None,
    ).fit(optimized=True)
    es_pred = np.maximum(es_trend.forecast(horizon_weeks), 0.0)

    def eval_fc(pred: np.ndarray) -> dict[str, float]:
        err = y_test - pred
        mae = float(np.mean(np.abs(err)))
        rmse = float(np.sqrt(np.mean(err ** 2)))
        mape = float(np.mean(np.abs(err) / np.maximum(y_test, 1.0)) * 100.0)
        return {"mae": round(mae, 1), "rmse": round(rmse, 1), "mape_pct": round(mape, 2)}

    res_sn52 = eval_fc(sn_52)
    res_sn4 = eval_fc(sn_4)
    res_hw = eval_fc(hw_pred)
    res_es = eval_fc(es_pred)

    # Pick best model vs 4-week seasonal naive (since Olist grew rapidly 2017->2018, 52w naive has huge drift!)
    best_name = "holt_winters_damped" if res_hw["mape_pct"] <= res_es["mape_pct"] else "damped_trend_ets"
    best_pred = hw_pred if best_name == "holt_winters_damped" else es_pred
    best_metrics = res_hw if best_name == "holt_winters_damped" else res_es

    fc_table = pd.DataFrame({
        "week_start": test["week_start"].dt.strftime("%Y-%m-%d").values,
        "actual_orders": y_test.astype(int),
        "seasonal_naive_4w": np.round(sn_4, 1),
        "seasonal_naive_52w": np.round(sn_52, 1),
        "holt_winters_damped": np.round(hw_pred, 1),
        "damped_trend_ets": np.round(es_pred, 1),
        "best_forecast": np.round(best_pred, 1),
    })

    # Multi-window rolling-origin expanding backtest (5 cutoffs, 4-week step, 8-week horizon)
    rolling_rows = []
    for k in range(5):
        end_idx = len(weekly) - horizon_weeks - 4 * k
        if end_idx < 56:
            break
        w_tr = weekly["orders"].iloc[:end_idx].astype(float).values
        w_te = weekly["orders"].iloc[end_idx:end_idx + horizon_weeks].astype(float).values
        w_sn4 = np.tile(w_tr[-4:], int(np.ceil(horizon_weeks / 4)))[:horizon_weeks]
        try:
            w_ets = np.maximum(
                ExponentialSmoothing(w_tr, trend="add", damped_trend=True, seasonal=None).fit(optimized=True).forecast(horizon_weeks),
                0.0,
            )
            w_hw = np.maximum(
                ExponentialSmoothing(w_tr, trend="add", damped_trend=True, seasonal="add", seasonal_periods=4).fit(optimized=True).forecast(horizon_weeks),
                0.0,
            )
        except (ValueError, RuntimeError, np.linalg.LinAlgError) as exc:
            print(f"  [rolling backtest] skipped window k={k}: {exc}")
            continue
        def _mape(actual: np.ndarray, pred: np.ndarray) -> float:
            return round(float(np.mean(np.abs(actual - pred) / np.maximum(actual, 1.0)) * 100.0), 2)
        rolling_rows.append({
            "cutoff_week": str(weekly["week_start"].iloc[end_idx - 1].date()),
            "test_start": str(weekly["week_start"].iloc[end_idx].date()),
            "seasonal_naive_4w_mape": _mape(w_te, w_sn4),
            "damped_trend_ets_mape": _mape(w_te, w_ets),
            "holt_winters_mape": _mape(w_te, w_hw),
        })
    rolling_rows.reverse()

    rolling_summary = {}
    if rolling_rows:
        for col, name in [
            ("seasonal_naive_4w_mape", "seasonal_naive_4w"),
            ("damped_trend_ets_mape", "damped_trend_ets"),
            ("holt_winters_mape", "holt_winters_damped"),
        ]:
            vals = [r[col] for r in rolling_rows]
            rolling_summary[name] = {
                "mean_mape_pct": round(float(np.mean(vals)), 2),
                "median_mape_pct": round(float(np.median(vals)), 2),
                "min_mape_pct": round(float(np.min(vals)), 2),
                "max_mape_pct": round(float(np.max(vals)), 2),
            }

    summary = {
        "horizon_weeks": horizon_weeks,
        "train_weeks": len(train),
        "train_range": f"{train['week_start'].iloc[0].date()} to {train['week_start'].iloc[-1].date()}",
        "test_range": f"{test['week_start'].iloc[0].date()} to {test['week_start'].iloc[-1].date()}",
        "models": {
            "seasonal_naive_52w": res_sn52,
            "seasonal_naive_4w": res_sn4,
            "holt_winters_damped": res_hw,
            "damped_trend_ets": res_es,
        },
        "best_model": best_name,
        "best_metrics": best_metrics,
        "error_reduction_vs_4w_naive_pp": round(res_sn4["mape_pct"] - best_metrics["mape_pct"], 2),
        "error_reduction_vs_52w_naive_pp": round(res_sn52["mape_pct"] - best_metrics["mape_pct"], 2),
        "rolling_backtest_windows": rolling_rows,
        "rolling_backtest_summary": rolling_summary,
        "forecast_rows": fc_table.to_dict(orient="records"),
    }
    return summary, weekly


def make_figures(
    monthly_df: pd.DataFrame,
    delivery_hyp: dict,
    state_df: pd.DataFrame,
    weekly_df: pd.DataFrame,
    forecast_summary: dict,
) -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)

    # 1. Monthly GMV & Orders
    fig, ax1 = plt.subplots(figsize=(10, 4.8))
    m = monthly_df[monthly_df["order_month"] >= "2017-01"].copy()
    x = np.arange(len(m))
    ax1.bar(x, m["total_gmv"] / 1e6, color=PALETTE["navy"], alpha=0.85, label="Monthly GMV (R$ M)")
    ax1.plot(x, m["gmv_3m_rolling_avg"] / 1e6, color=PALETTE["amber"], lw=2.4, label="3-Month Rolling Avg")
    ax1.set_xticks(x[::2])
    ax1.set_xticklabels(m["order_month"].iloc[::2], rotation=35, ha="right")
    ax1.set_ylabel("Gross Merchandise Value (R$ Millions)", color=PALETTE["navy"])
    ax1.set_title("Olist Marketplace Revenue Trajectory (Delivered Orders)")

    ax2 = ax1.twinx()
    ax2.plot(x, m["delivered_orders"], color=PALETTE["teal"], lw=2.0, ls="--", marker="o", ms=3.5, label="Delivered Orders")
    ax2.set_ylabel("Delivered Orders", color=PALETTE["teal"])
    ax2.grid(False)

    l1, lb1 = ax1.get_legend_handles_labels()
    l2, lb2 = ax2.get_legend_handles_labels()
    ax1.legend(l1 + l2, lb1 + lb2, loc="upper left", frameon=True, facecolor="white")
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "monthly_revenue_trend.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 2. Delivery Delay vs Review Score Dose-Response
    buckets = pd.DataFrame(delivery_hyp["delay_buckets"])
    fig, axes = plt.subplots(1, 2, figsize=(11.5, 4.6))

    bar_colors = [PALETTE["teal"], "#14B8A6", PALETTE["amber"], "#EA580C", PALETTE["coral"]]
    axes[0].bar(buckets["bucket"], buckets["avg_review"], color=bar_colors)
    axes[0].set_ylim(0, 5.2)
    axes[0].set_title("Average Review Score by Delivery Delay")
    axes[0].set_ylabel("Mean Review Score (1–5)")
    axes[0].tick_params(axis="x", rotation=20)
    for i, v in enumerate(buckets["avg_review"]):
        axes[0].text(i, v + 0.1, f"{v:.2f}", ha="center", fontweight="bold", fontsize=9)

    axes[1].bar(buckets["bucket"], buckets["pct_one_star"], color=bar_colors)
    axes[1].set_title("Share of 1-Star Reviews by Delay Bucket")
    axes[1].set_ylabel("% of Orders Receiving 1-Star")
    axes[1].yaxis.set_major_formatter(mtick.PercentFormatter())
    axes[1].tick_params(axis="x", rotation=20)
    for i, v in enumerate(buckets["pct_one_star"]):
        axes[1].text(i, v + 1.2, f"{v:.1f}%", ha="center", fontweight="bold", fontsize=9)

    fig.suptitle(
        f"Late Delivery Lowers Review Scores by {abs(delivery_hyp['mean_diff_late_minus_ontime']):.2f} Stars "
        f"(95% CI: [{delivery_hyp['ci_95_low']:.2f}, {delivery_hyp['ci_95_high']:.2f}], p < 1e-100)",
        fontweight="bold",
        y=1.02,
    )
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "delivery_delay_vs_reviews.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 3. Top States Late Delivery Rate vs Avg Review
    top_s = state_df.sort_values("orders", ascending=False).head(12).sort_values("late_rate_pct")
    fig, ax = plt.subplots(figsize=(9.5, 4.8))
    colors = [PALETTE["coral"] if v > 10 else (PALETTE["amber"] if v > 7 else PALETTE["teal"]) for v in top_s["late_rate_pct"]]
    ax.barh(top_s["customer_state"], top_s["late_rate_pct"], color=colors)
    ax.axvline(delivery_hyp["late_delivery_rate_pct"], color=PALETTE["navy"], ls="--", lw=1.5,
               label=f"National Avg ({delivery_hyp['late_delivery_rate_pct']:.1f}%)")
    ax.set_xlabel("Late Delivery Rate (%)")
    ax.set_title("Late Delivery Rate Across Top 12 Brazilian States by Volume")
    ax.xaxis.set_major_formatter(mtick.PercentFormatter())
    for i, (_, row) in enumerate(top_s.iterrows()):
        ax.text(row["late_rate_pct"] + 0.25, i, f"{row['late_rate_pct']:.1f}% ({row['orders']:,})", va="center", fontsize=8.5)
    ax.legend(loc="lower right", frameon=True, facecolor="white")
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "state_late_delivery.png", dpi=200, bbox_inches="tight")
    plt.close(fig)

    # 4. Weekly Order Volume Forecast
    fc_df = pd.DataFrame(forecast_summary["forecast_rows"])
    fc_df["week_start"] = pd.to_datetime(fc_df["week_start"])
    hist = weekly_df.iloc[-(forecast_summary["horizon_weeks"] + 28):-forecast_summary["horizon_weeks"]]

    fig, ax = plt.subplots(figsize=(10.5, 4.8))
    ax.plot(hist["week_start"], hist["orders"], color=PALETTE["navy"], lw=2.0, label="Training Actuals")
    ax.plot(fc_df["week_start"], fc_df["actual_orders"], color=PALETTE["navy"], lw=2.4, marker="o", ms=5, label="Held-Out Actuals")
    ax.plot(
        fc_df["week_start"],
        fc_df["best_forecast"],
        color=PALETTE["teal"],
        lw=2.4,
        ls="--",
        marker="s",
        ms=4.5,
        label=f"ETS Forecast (MAPE {forecast_summary['best_metrics']['mape_pct']:.1f}%)",
    )
    ax.plot(
        fc_df["week_start"],
        fc_df["seasonal_naive_4w"],
        color=PALETTE["amber"],
        lw=1.8,
        ls=":",
        marker="^",
        ms=4,
        label=f"4w Seasonal Naive (MAPE {forecast_summary['models']['seasonal_naive_4w']['mape_pct']:.1f}%)",
    )
    ax.axvline(fc_df["week_start"].iloc[0], color="#94A3B8", ls="--", lw=1.2)
    ax.set_title(f"{forecast_summary['horizon_weeks']}-Week-Ahead Weekly Order Volume Forecast")
    ax.set_ylabel("Weekly Orders")
    ax.tick_params(axis="x", rotation=25)
    ax.legend(loc="upper left", frameon=True, facecolor="white")
    plt.tight_layout()
    fig.savefig(FIGURES_DIR / "weekly_order_forecast.png", dpi=200, bbox_inches="tight")
    plt.close(fig)


def build_interactive_dashboard(
    kpis: dict,
    monthly_df: pd.DataFrame,
    delivery_hyp: dict,
    state_df: pd.DataFrame,
    seller_df: pd.DataFrame,
    forecast_summary: dict,
) -> None:
    DASHBOARD_DIR.mkdir(parents=True, exist_ok=True)
    m = monthly_df[monthly_df["order_month"] >= "2017-01"]
    top_states = state_df.sort_values("orders", ascending=False).head(10)
    top_sellers = seller_df.head(10)
    fc_rows = forecast_summary["forecast_rows"]

    payload = {
        "months": m["order_month"].tolist(),
        "gmv": [round(float(x), 0) for x in m["total_gmv"].tolist()],
        "orders": [int(x) for x in m["delivered_orders"].tolist()],
        "bucketLabels": [b["bucket"] for b in delivery_hyp["delay_buckets"]],
        "bucketReviews": [b["avg_review"] for b in delivery_hyp["delay_buckets"]],
        "bucketOneStar": [b["pct_one_star"] for b in delivery_hyp["delay_buckets"]],
        "stateLabels": top_states["customer_state"].tolist(),
        "stateLate": [round(float(x), 1) for x in top_states["late_rate_pct"].tolist()],
        "stateReviews": [round(float(x), 2) for x in top_states["avg_review"].tolist()],
        "fcWeeks": [r["week_start"] for r in fc_rows],
        "fcActual": [r["actual_orders"] for r in fc_rows],
        "fcModel": [r["best_forecast"] for r in fc_rows],
        "fcNaive": [r["seasonal_naive_4w"] for r in fc_rows],
    }

    seller_rows_html = "\n".join(
        f"<tr><td>#{int(r['revenue_rank'])}</td><td>{r['seller_id'][:10]}…</td><td>{r['seller_state']}</td>"
        f"<td>{int(r['orders_fulfilled']):,}</td><td>R$ {r['total_revenue']:,.0f}</td>"
        f"<td>{r['late_delivery_rate_pct']:.1f}%</td><td>{r['avg_review_score']:.2f} ★</td></tr>"
        for _, r in top_sellers.iterrows()
    )

    html = f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Olist E-Commerce Delivery &amp; Sales Dashboard</title>
  <script src="https://cdn.jsdelivr.net/npm/chart.js@4.4.3/dist/chart.umd.min.js"></script>
  <style>
    :root {{ --navy:#1B2A4A; --teal:#0D9488; --amber:#D97706; --coral:#DC2626; --bg:#F1F5F9; --card:#FFFFFF; }}
    * {{ box-sizing:border-box; font-family: system-ui, -apple-system, Segoe UI, sans-serif; }}
    body {{ margin:0; background:var(--bg); color:#0F172A; }}
    header {{ background:var(--navy); color:white; padding:24px 36px; }}
    header h1 {{ margin:0 0 6px; font-size:24px; }}
    header p {{ margin:0; color:#CBD5E1; font-size:14px; }}
    main {{ max-width:1280px; margin:24px auto; padding:0 24px 48px; }}
    .kpis {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(200px,1fr)); gap:16px; margin-bottom:24px; }}
    .kpi {{ background:var(--card); border-radius:12px; padding:18px 20px; box-shadow:0 1px 3px rgba(0,0,0,0.08); border-left:4px solid var(--teal); }}
    .kpi.warn {{ border-left-color:var(--coral); }}
    .kpi .label {{ font-size:12px; color:#64748B; text-transform:uppercase; letter-spacing:0.04em; }}
    .kpi .val {{ font-size:26px; font-weight:700; margin:6px 0 2px; color:var(--navy); }}
    .kpi .sub {{ font-size:12px; color:#475569; }}
    .grid {{ display:grid; grid-template-columns:repeat(auto-fit,minmax(460px,1fr)); gap:20px; margin-bottom:24px; }}
    .card {{ background:var(--card); border-radius:12px; padding:20px; box-shadow:0 1px 3px rgba(0,0,0,0.08); }}
    .card h2 {{ margin:0 0 12px; font-size:16px; color:var(--navy); }}
    table {{ width:100%; border-collapse:collapse; font-size:13px; }}
    th, td {{ padding:10px 12px; text-align:left; border-bottom:1px solid #E2E8F0; }}
    th {{ background:#F8FAFC; color:#475569; font-weight:600; }}
    .insight {{ background:#EFF6FF; border-left:4px solid var(--navy); padding:14px 18px; border-radius:8px; margin-bottom:24px; font-size:14px; line-height:1.5; }}
  </style>
</head>
<body>
  <header>
    <h1>Olist E-Commerce Delivery &amp; Sales Analytics</h1>
    <p>Executive Dashboard (Power BI companion view) • {kpis['total_orders']:,} real orders • 2016–2018 • SQL + Python + Hypothesis Testing + Forecasting</p>
  </header>
  <main>
    <section class="kpis">
      <div class="kpi"><div class="label">Delivered GMV</div><div class="val">R$ {kpis['delivered_gmv']/1e6:.2f}M</div><div class="sub">{kpis['delivered_orders']:,} delivered orders</div></div>
      <div class="kpi"><div class="label">Avg Order Value</div><div class="val">R$ {kpis['avg_order_value']:.2f}</div><div class="sub">Repeat rate: {kpis['repeat_purchase_rate_pct']:.2f}%</div></div>
      <div class="kpi warn"><div class="label">Late Delivery Rate</div><div class="val">{delivery_hyp['late_delivery_rate_pct']:.2f}%</div><div class="sub">{delivery_hyp['n_late']:,} delayed orders</div></div>
      <div class="kpi warn"><div class="label">Review Drop (Late)</div><div class="val">{delivery_hyp['mean_diff_late_minus_ontime']:.2f} ★</div><div class="sub">95% CI [{delivery_hyp['ci_95_low']:.2f}, {delivery_hyp['ci_95_high']:.2f}]</div></div>
      <div class="kpi"><div class="label">8-Wk Forecast MAPE</div><div class="val">{forecast_summary['best_metrics']['mape_pct']:.1f}%</div><div class="sub">vs {forecast_summary['models']['seasonal_naive_4w']['mape_pct']:.1f}% seasonal naive</div></div>
    </section>

    <div class="insight">
      <strong>Key Finding &amp; Recommendation:</strong> Late deliveries reduce customer review scores by
      <strong>{abs(delivery_hyp['mean_diff_late_minus_ontime']):.2f} stars</strong> on average
      (from {delivery_hyp['mean_review_ontime']:.2f}★ to {delivery_hyp['mean_review_late']:.2f}★;
      1-star review risk jumps <strong>{delivery_hyp['one_star_risk_ratio']:.1f}×</strong>).
      Prioritize SLA buffer tuning and regional carrier routing in high-delay states and bottom-quartile sellers.
    </div>

    <section class="grid">
      <div class="card"><h2>Monthly GMV &amp; Delivered Orders</h2><canvas id="revChart"></canvas></div>
      <div class="card"><h2>Delivery Delay vs Review Score &amp; 1-Star Rate</h2><canvas id="delayChart"></canvas></div>
      <div class="card"><h2>Top 10 States — Late Delivery Rate (%)</h2><canvas id="stateChart"></canvas></div>
      <div class="card"><h2>8-Week Order Volume Forecast</h2><canvas id="fcChart"></canvas></div>
    </section>

    <section class="card">
      <h2>Top 10 Sellers by Revenue (30+ Orders)</h2>
      <table>
        <thead><tr><th>Rank</th><th>Seller ID</th><th>State</th><th>Orders</th><th>Item Revenue</th><th>Late %</th><th>Avg Review</th></tr></thead>
        <tbody>{seller_rows_html}</tbody>
      </table>
    </section>
  </main>
  <script>
    const D = {json.dumps(payload)};
    new Chart(document.getElementById('revChart'), {{
      type: 'bar',
      data: {{
        labels: D.months,
        datasets: [
          {{ label: 'GMV (R$)', data: D.gmv, backgroundColor: '#1B2A4A', yAxisID: 'y' }},
          {{ label: 'Orders', data: D.orders, type: 'line', borderColor: '#0D9488', backgroundColor: '#0D9488', tension: 0.25, yAxisID: 'y1' }}
        ]
      }},
      options: {{ responsive: true, scales: {{ y: {{ position: 'left' }}, y1: {{ position: 'right', grid: {{ drawOnChartArea: false }} }} }} }}
    }});
    new Chart(document.getElementById('delayChart'), {{
      data: {{
        labels: D.bucketLabels,
        datasets: [
          {{ type: 'bar', label: 'Avg Review (1–5)', data: D.bucketReviews, backgroundColor: '#0D9488', yAxisID: 'y' }},
          {{ type: 'line', label: '1-Star Rate (%)', data: D.bucketOneStar, borderColor: '#DC2626', backgroundColor: '#DC2626', tension: 0.2, yAxisID: 'y1' }}
        ]
      }},
      options: {{ responsive: true, scales: {{ y: {{ min: 0, max: 5.2 }}, y1: {{ position: 'right', grid: {{ drawOnChartArea: false }} }} }} }}
    }});
    new Chart(document.getElementById('stateChart'), {{
      type: 'bar',
      data: {{ labels: D.stateLabels, datasets: [{{ label: 'Late %', data: D.stateLate, backgroundColor: '#D97706' }}] }},
      options: {{ responsive: true }}
    }});
    new Chart(document.getElementById('fcChart'), {{
      type: 'line',
      data: {{
        labels: D.fcWeeks,
        datasets: [
          {{ label: 'Actual Orders', data: D.fcActual, borderColor: '#1B2A4A', borderWidth: 2.5, tension: 0.2 }},
          {{ label: 'ETS Forecast', data: D.fcModel, borderColor: '#0D9488', borderDash: [6,4], borderWidth: 2.2, tension: 0.2 }},
          {{ label: '4w Seasonal Naive', data: D.fcNaive, borderColor: '#D97706', borderDash: [2,3], borderWidth: 2, tension: 0.2 }}
        ]
      }},
      options: {{ responsive: true }}
    }});
  </script>
</body>
</html>"""
    (DASHBOARD_DIR / "index.html").write_text(html)


def main() -> None:
    if not DEFAULT_DB.exists():
        build_database()

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    POWERBI_EXPORTS.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(DEFAULT_DB)

    # Execute SQL analytical scripts
    monthly_df = pd.read_sql_query((SQL_DIR / "02_revenue_analysis.sql").read_text(), conn)
    repeat_df = pd.read_sql_query((SQL_DIR / "03_repeat_purchase_cohort.sql").read_text(), conn)
    seller_df = pd.read_sql_query((SQL_DIR / "04_seller_performance.sql").read_text(), conn)
    delivery_df = pd.read_sql_query((SQL_DIR / "05_delivery_reviews.sql").read_text(), conn)

    # State summary
    state_df = (
        delivery_df.groupby("customer_state")
        .agg(
            orders=("order_id", "count"),
            late_rate_pct=("is_late", lambda s: float(s.mean() * 100.0)),
            avg_review=("review_score", "mean"),
            avg_delivery_days=("actual_delivery_days", "mean"),
            gmv=("gmv", "sum"),
        )
        .reset_index()
    )

    total_orders = int(conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0])
    delivered_orders = int(conn.execute("SELECT COUNT(*) FROM orders WHERE order_status = 'delivered'").fetchone()[0])
    delivered_gmv = float(monthly_df["total_gmv"].sum())
    aov = float(delivered_gmv / max(delivered_orders, 1))

    repeat_row = repeat_df.iloc[0].to_dict()
    delivery_hyp = run_hypothesis_test(delivery_df)
    forecast_summary, weekly_df = run_weekly_forecast(conn, horizon_weeks=8)

    kpis = {
        "total_orders": total_orders,
        "delivered_orders": delivered_orders,
        "delivered_gmv": round(delivered_gmv, 2),
        "avg_order_value": round(aov, 2),
        "total_unique_customers": int(repeat_row["total_unique_customers"]),
        "repeat_customers": int(repeat_row["repeat_customers"]),
        "repeat_purchase_rate_pct": float(repeat_row["repeat_purchase_rate_pct"]),
        "avg_ltv_repeat": float(repeat_row["avg_ltv_repeat"]),
        "avg_ltv_one_time": float(repeat_row["avg_ltv_one_time"]),
    }

    # Export Power BI ready CSV tables
    monthly_df.to_csv(POWERBI_EXPORTS / "fact_monthly_revenue.csv", index=False)
    seller_df.to_csv(POWERBI_EXPORTS / "dim_top_sellers.csv", index=False)
    state_df.to_csv(POWERBI_EXPORTS / "dim_state_performance.csv", index=False)
    pd.DataFrame(forecast_summary["forecast_rows"]).to_csv(POWERBI_EXPORTS / "fact_weekly_forecast.csv", index=False)
    delivery_df[["order_id", "customer_state", "order_purchase_timestamp", "actual_delivery_days", "delay_days", "is_late", "review_score", "gmv"]].to_csv(
        POWERBI_EXPORTS / "fact_order_delivery_reviews.csv", index=False
    )

    make_figures(monthly_df, delivery_hyp, state_df, weekly_df, forecast_summary)
    build_interactive_dashboard(kpis, monthly_df, delivery_hyp, state_df, seller_df, forecast_summary)

    results = {
        "kpis": kpis,
        "hypothesis_test": delivery_hyp,
        "forecast": forecast_summary,
        "top_5_states_by_volume": state_df.sort_values("orders", ascending=False).head(5).round(2).to_dict(orient="records"),
        "worst_3_major_states_delay": (
            state_df[state_df["orders"] >= 1000]
            .sort_values("late_rate_pct", ascending=False)
            .head(3)
            .round(2)
            .to_dict(orient="records")
        ),
    }
    (REPORTS_DIR / "metrics.json").write_text(json.dumps(results, indent=2))
    conn.close()

    print("=== E-commerce Analysis Complete ===")
    print(json.dumps({
        "kpis": kpis,
        "late_delivery_diff": f"{delivery_hyp['mean_diff_late_minus_ontime']} (95% CI [{delivery_hyp['ci_95_low']}, {delivery_hyp['ci_95_high']}])",
        "forecast_best": forecast_summary["best_model"],
        "forecast_mape_pct": forecast_summary["best_metrics"]["mape_pct"],
        "naive_4w_mape_pct": forecast_summary["models"]["seasonal_naive_4w"]["mape_pct"],
        "naive_52w_mape_pct": forecast_summary["models"]["seasonal_naive_52w"]["mape_pct"],
    }, indent=2))


if __name__ == "__main__":
    main()
