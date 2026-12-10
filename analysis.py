"""Retail sales analysis on a 5-table star schema with DuckDB SQL."""
from pathlib import Path

import duckdb
import pandas as pd

from src.sql_runner import run_all
from src.viz_style import plt, SERIES, INK_2, finish

ROOT = Path(__file__).parent
DATA, RES, IMG = ROOT / "data", ROOT / "results", ROOT / "images"
IMG.mkdir(exist_ok=True)

SALES_VIEW = """
CREATE OR REPLACE VIEW sales AS
SELECT f.sale_id, f.date_key, f.time_of_day, f.category, f.quantity, f.discount_pct, f.revenue, f.unit_price,
       f.customer_key, d.date, d.year, d.month, d.day_of_week, d.day_name, d.is_weekend, d.is_holiday,
       p.product_name, p.subcategory, p.brand, p.unit_cost, p.list_price,
       c.city AS customer_city, c.region AS customer_region, c.segment AS customer_segment,
       s.store_name, s.city AS store_city, s.region AS store_region, s.store_type
FROM fact_sales f
JOIN dim_date d     ON d.date_key = f.date_key
JOIN dim_product p  ON p.product_key = f.product_key
JOIN dim_customer c ON c.customer_key = f.customer_key
JOIN dim_store s    ON s.store_key = f.store_key
"""


def main():
    con = duckdb.connect()
    for t in ["fact_sales", "dim_date", "dim_product", "dim_customer", "dim_store"]:
        con.execute(f"CREATE TABLE {t} AS SELECT * FROM read_csv_auto('{(DATA / f'{t}.csv').as_posix()}')")
    con.execute(SALES_VIEW)
    r = run_all(con, ROOT / "sql" / "01_data_quality.sql", RES)
    print(r["dq_checks"].to_string(index=False))
    r |= run_all(con, ROOT / "sql" / "02_kpis.sql", RES)

    # Monthly revenue
    m = r["monthly_revenue"]
    m["month_start"] = pd.to_datetime(m["month_start"])
    fig, ax = plt.subplots(figsize=(9, 3.6))
    ax.plot(m["month_start"], m["revenue"] / 1000, color=SERIES[0], marker="o", markersize=4)
    for i in (0, len(m) - 1):
        ax.annotate(f"${m.revenue[i]/1000:,.0f}k", (m.month_start[i], m.revenue[i] / 1000),
                    textcoords="offset points", xytext=(0, 8), ha="center", fontsize=9)
    ax.set_ylim(0, m["revenue"].max() / 1000 * 1.2)
    ax.set_ylabel("Revenue ($ thousands)")
    ax.set_title("Monthly revenue, Jan 2024 - Dec 2025")
    finish(fig, IMG / "monthly_revenue.png")

    # Category: revenue share vs share of sale lines (paired bars, one axis in %)
    c = r["category_performance"]
    fig, ax = plt.subplots(figsize=(8, 3.6))
    x = range(len(c))
    w = 0.38
    ax.bar([i - w / 2 for i in x], c["revenue_share_pct"], w, color=SERIES[0], label="Share of revenue")
    ax.bar([i + w / 2 for i in x], c["line_share_pct"], w, color=SERIES[1], label="Share of sale lines")
    for i, (a, b) in enumerate(zip(c["revenue_share_pct"], c["line_share_pct"])):
        ax.text(i - w / 2, a, f"{a:.0f}%", ha="center", va="bottom", fontsize=9)
        ax.text(i + w / 2, b, f"{b:.0f}%", ha="center", va="bottom", fontsize=9)
    for p in ax.patches:
        p.set_edgecolor("white")
        p.set_linewidth(1.5)
    ax.set_xticks(list(x), c["category"])
    ax.set_ylabel("%")
    ax.set_ylim(0, 75)
    ax.legend(loc="upper center", ncol=2)
    ax.set_title("Category share of revenue vs share of sale lines, 2024-2025")
    finish(fig, IMG / "category_mix.png")

    # Customer concentration (cumulative)
    cc = r["customer_concentration"]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.bar(cc["decile"], cc["revenue_share_pct"], color=SERIES[0], width=0.6)
    for d, v in zip(cc["decile"], cc["revenue_share_pct"]):
        ax.text(d, v, f"{v:.0f}%", ha="center", va="bottom", fontsize=9)
    ax.set_xticks(cc["decile"], [f"Top {d*10}%" if d == 1 else f"D{d}" for d in cc["decile"]])
    ax.set_ylabel("Share of revenue (%)")
    ax.set_title("Revenue share by customer decile (D1 = highest spenders)")
    finish(fig, IMG / "customer_deciles.png")

    # Margin by discount
    di = r["discount_impact"]
    fig, ax = plt.subplots(figsize=(8, 3.4))
    ax.plot(di["discount_pct"], di["gross_margin_pct"], color=SERIES[0], marker="o", markersize=5)
    for _, row in di.iterrows():
        ax.text(row.discount_pct, row.gross_margin_pct, f"  {row.gross_margin_pct:.0f}%", fontsize=8, color=INK_2, va="bottom")
    ax.set_xlabel("Discount on the line (%)")
    ax.set_ylabel("Gross margin (%)")
    ax.set_ylim(0, di["gross_margin_pct"].max() * 1.2)
    ax.set_title("Gross margin by discount level")
    finish(fig, IMG / "margin_by_discount.png")


if __name__ == "__main__":
    main()
