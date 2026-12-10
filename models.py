"""Forecasting and customer segmentation on the retail star schema.

1. Weekly revenue forecast (12 weeks ahead) - LightGBM on calendar + trend features vs seasonal-naive
   and linear-trend baselines; rolling-origin backtest, final test = last 12 weeks of 2025.
2. Customer segmentation - K-means on standardised log-RFM + behaviour features, k chosen by silhouette,
   stability checked with the adjusted Rand index across bootstrap re-fits.

The data is synthetic (Misata, CC0), so forecast accuracy reflects how regular the generator is, not a real
business. This is stated in the README.
"""
import json
from pathlib import Path

import duckdb
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.linear_model import LinearRegression
from sklearn.metrics import adjusted_rand_score, mean_absolute_error, r2_score, silhouette_score
from sklearn.preprocessing import StandardScaler

from src.viz_style import plt, SERIES, INK_2, MUTED, finish

ROOT = Path(__file__).parent
RES, IMG, PROC = ROOT / "results", ROOT / "images", ROOT / "data" / "processed"
PROC.mkdir(parents=True, exist_ok=True)
SEED = 42
H = 12   # forecast horizon, weeks


def mape(y, p):
    return round(float(np.mean(np.abs(p - y) / y) * 100), 2)


def weekly(con):
    w = con.execute("""
        SELECT date_trunc('week', d.date) AS week, sum(f.revenue) AS revenue, count(*) AS lines,
               max(d.is_holiday::int) AS has_holiday
        FROM read_csv_auto('data/fact_sales.csv') f
        JOIN read_csv_auto('data/dim_date.csv') d USING (date_key)
        GROUP BY 1 ORDER BY 1""").df()
    w = w[(w.week >= "2024-01-01") & (w.week < "2025-12-29")].reset_index(drop=True)   # full weeks only
    w["t"] = np.arange(len(w))
    w["woy"] = w.week.dt.isocalendar().week.astype(int)
    w["month"] = w.week.dt.month
    w["q4"] = (w.month >= 10).astype(int)
    w["lag_52"] = w.revenue.shift(52)
    return w


def forecast(w, metrics):
    feats = ["t", "woy", "month", "q4", "has_holiday"]

    def predict(train, test):
        # LightGBM cannot extrapolate a trend, so model revenue / linear trend, then multiply back
        lin = LinearRegression().fit(train[["t"]], train.revenue)
        trend_tr, trend_te = lin.predict(train[["t"]]), lin.predict(test[["t"]])
        m = lgb.train(dict(objective="regression", learning_rate=0.05, num_leaves=7, min_data_in_leaf=5,
                           seed=SEED, verbose=-1), lgb.Dataset(train[feats], train.revenue / trend_tr), 300)
        return m.predict(test[feats]) * trend_te, trend_te

    # Rolling-origin backtest: 4 origins, each forecasting the next 12 weeks
    folds = []
    for origin in range(len(w) - 4 * H, len(w), H):
        tr, te = w.iloc[:origin], w.iloc[origin:origin + H]
        p, trend = predict(tr, te)
        folds.append({"origin": str(te.week.iloc[0].date()), "mape_model": mape(te.revenue, p),
                      "mape_trend_only": mape(te.revenue, trend),
                      "mape_seasonal_naive": mape(te.revenue, te.lag_52) if te.lag_52.notna().all() else None})
    tr, te = w.iloc[:-H], w.iloc[-H:].copy()
    te["forecast"], te["trend"] = predict(tr, te)
    metrics["weekly_forecast"] = {
        "horizon_weeks": H, "test": f"{te.week.iloc[0].date()} to {te.week.iloc[-1].date()}",
        "model_mape_pct": mape(te.revenue, te.forecast), "model_r2": round(r2_score(te.revenue, te.forecast), 3),
        "baseline_seasonal_naive_mape_pct": mape(te.revenue, te.lag_52),
        "baseline_linear_trend_mape_pct": mape(te.revenue, te.trend),
        "total_revenue_error_pct": round(float((te.forecast.sum() / te.revenue.sum() - 1) * 100), 2),
        "rolling_backtest": folds}
    w.merge(te[["week", "forecast"]], on="week", how="left").to_parquet(PROC / "weekly_forecast.parquet", index=False)

    fig, ax = plt.subplots(figsize=(10, 3.6))
    ax.plot(w.week, w.revenue / 1000, color=SERIES[0], linewidth=1.6, label="Actual")
    ax.plot(te.week, te.forecast / 1000, color=SERIES[1], linewidth=2, label="Forecast (12 weeks ahead)")
    ax.plot(te.week, te.lag_52 / 1000, color=MUTED, linewidth=1, linestyle="--", label="Same week last year")
    ax.axvline(te.week.iloc[0], color=MUTED, linewidth=0.8)
    ax.set_ylim(0)
    ax.set_ylabel("Weekly revenue ($k)")
    ax.legend(loc="upper left", ncol=3)
    ax.set_title(f"Weekly revenue: 12-week-ahead forecast, MAPE {metrics['weekly_forecast']['model_mape_pct']:.1f}%")
    finish(fig, IMG / "weekly_forecast.png", "Model trained only on weeks before the grey line. Data is synthetic.")


def segmentation(con, metrics):
    c = con.execute("""
        WITH s AS (SELECT f.*, d.date FROM read_csv_auto('data/fact_sales.csv') f
                   JOIN read_csv_auto('data/dim_date.csv') d USING (date_key)),
        ref AS (SELECT max(date) + 1 AS ref FROM s)
        SELECT customer_key,
               date_diff('day', max(date), (SELECT ref FROM ref)) AS recency_days,
               count(DISTINCT date) AS frequency,
               sum(revenue) AS monetary,
               avg(discount_pct) AS avg_discount,
               count(DISTINCT category) AS categories,
               avg(CASE WHEN category = 'Electronics' THEN 1 ELSE 0 END) AS electronics_share
        FROM s GROUP BY 1""").df()
    X = np.column_stack([np.log1p(c.recency_days), np.log1p(c.frequency), np.log1p(c.monetary),
                         c.avg_discount, c.categories, c.electronics_share])
    Xs = StandardScaler().fit_transform(X)
    sil = {k: round(float(silhouette_score(Xs, KMeans(k, n_init=10, random_state=SEED).fit_predict(Xs),
                                           sample_size=min(4000, len(Xs)), random_state=SEED)), 4)
           for k in range(2, 9)}
    k = max(sil, key=sil.get)
    if k == 2:   # two clusters is rarely actionable; take the best k >= 3 if silhouette is within 0.05
        alt = max((kk for kk in sil if kk >= 3), key=sil.get)
        k = alt if sil[2] - sil[alt] < 0.05 else 2
    km = KMeans(k, n_init=20, random_state=SEED).fit(Xs)
    c["cluster"] = km.labels_
    # Stability: refit on bootstrap samples, compare labels on the full set
    rng = np.random.default_rng(SEED)
    ari = []
    for i in range(20):
        idx = rng.choice(len(Xs), len(Xs), replace=True)
        ari.append(adjusted_rand_score(km.labels_, KMeans(k, n_init=10, random_state=i).fit(Xs[idx]).predict(Xs)))
    prof = c.groupby("cluster").agg(customers=("customer_key", "size"), recency_days=("recency_days", "median"),
                                    orders=("frequency", "median"), revenue=("monetary", "median"),
                                    total_revenue=("monetary", "sum"), avg_discount=("avg_discount", "mean"),
                                    electronics_share=("electronics_share", "mean")).round(3)
    prof["revenue_share_pct"] = (100 * prof.total_revenue / prof.total_revenue.sum()).round(1)

    def name(r):
        if r.recency_days > c.recency_days.quantile(0.75):
            return "Lapsed"
        if r.revenue >= c.monetary.quantile(0.75):
            return "High-value" + (" tech buyers" if r.electronics_share > c.electronics_share.mean() * 1.5 else "")
        if r.avg_discount > c.avg_discount.mean() * 1.15:
            return "Deal seekers"
        if r.electronics_share < c.electronics_share.mean() * 0.3:
            return "Low-spend essentials buyers"
        return "Occasional mixed-basket buyers"
    prof["segment"] = prof.apply(name, axis=1)
    dup = prof.segment.duplicated(keep=False)
    prof.loc[dup, "segment"] = prof.loc[dup, "segment"] + " " + (prof[dup].groupby("segment").cumcount() + 1).astype(str)
    prof = prof.reset_index().sort_values("revenue", ascending=False)
    prof.to_csv(RES / "customer_segments.csv", index=False)
    c.merge(prof[["cluster", "segment"]], on="cluster").to_parquet(PROC / "customer_segments.parquet", index=False)
    metrics["segmentation"] = {"features": "log recency, log frequency, log monetary, avg discount, categories, "
                                           "electronics share (standardised)",
                               "silhouette_by_k": sil, "chosen_k": k,
                               "bootstrap_stability_ari_mean": round(float(np.mean(ari)), 3),
                               "bootstrap_stability_ari_min": round(float(np.min(ari)), 3)}

    fig, ax = plt.subplots(figsize=(8.5, 3.8))
    p = prof.sort_values("revenue_share_pct")
    y = np.arange(len(p))
    ax.barh(y - 0.18, p.customers / p.customers.sum() * 100, 0.34, color=SERIES[0], label="% of customers")
    ax.barh(y + 0.18, p.revenue_share_pct, 0.34, color=SERIES[1], label="% of revenue")
    ax.set_yticks(y, p.segment)
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", visible=True)
    ax.set_xlabel("%")
    ax.legend(loc="lower right")
    ax.set_title(f"K-means customer segments (k={k}): share of customers vs revenue")
    finish(fig, IMG / "customer_segments.png",
           f"Silhouette {sil[k]:.2f}; bootstrap stability ARI {np.mean(ari):.2f}.")


def main():
    con = duckdb.connect()
    metrics = {}
    forecast(weekly(con), metrics)
    segmentation(con, metrics)
    (RES / "model_metrics.json").write_text(json.dumps(metrics, indent=2))
    print(json.dumps(metrics, indent=2))


if __name__ == "__main__":
    main()
