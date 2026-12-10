"""Retail sales dashboard: KPIs, category/store performance, forecast and customer segments.

    python models.py      # builds forecast + segments
    streamlit run app.py
"""
import json
from pathlib import Path

import duckdb
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

ROOT = Path(__file__).parent
D = (ROOT / "data").as_posix()
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
FONT = dict(family="Segoe UI, system-ui, sans-serif", color="#191919", size=13)
st.set_page_config(page_title="Retail Sales Dashboard", layout="wide")


def style(fig, h=340):
    fig.update_layout(height=h, margin=dict(l=10, r=10, t=80, b=10), title_y=0.97, font=FONT, plot_bgcolor="white",
                      paper_bgcolor="white", legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=None))
    fig.update_xaxes(showgrid=False, linecolor="#c2c2c2")
    fig.update_yaxes(gridcolor="#e7e7e7")
    return fig


@st.cache_resource
def con():
    c = duckdb.connect()
    c.execute(f"""CREATE VIEW sales AS
        SELECT f.*, f.quantity * p.unit_cost AS cost, d.date, d.year, d.month, s.store_name, s.region, s.store_type,
               p.subcategory, p.brand, cu.segment AS customer_segment
        FROM read_csv_auto('{D}/fact_sales.csv') f
        JOIN read_csv_auto('{D}/dim_date.csv') d USING (date_key)
        JOIN read_csv_auto('{D}/dim_store.csv') s USING (store_key)
        JOIN read_csv_auto('{D}/dim_product.csv') p USING (product_key)
        JOIN read_csv_auto('{D}/dim_customer.csv') cu USING (customer_key)""")
    return c


def q(sql, *p):
    return con().execute(sql, list(p)).df()


st.title("Retail Sales Dashboard — 2024–2025")
regions = q("SELECT DISTINCT region FROM sales ORDER BY 1").region.tolist()
cats = q("SELECT DISTINCT category FROM sales ORDER BY 1").category.tolist()
f = st.columns([1, 2, 2])
year = f[0].selectbox("Year", ["Both", 2024, 2025])
reg = f[1].multiselect("Region", regions, default=regions)
cat = f[2].multiselect("Category", cats, default=cats)
where = "region IN (SELECT unnest(?)) AND category IN (SELECT unnest(?))" + ("" if year == "Both" else f" AND year = {int(year)}")
args = (reg or regions, cat or cats)

tab1, tab2, tab3 = st.tabs(["Performance", "Revenue forecast", "Customer segments"])
with tab1:
    k = q(f"""SELECT sum(revenue), sum(revenue - cost) / sum(revenue), count(*), count(DISTINCT customer_key),
                     avg((discount_pct > 0)::int) FROM sales WHERE {where}""", *args).iloc[0]
    m = st.columns(5)
    m[0].metric("Revenue", f"${k.iloc[0] / 1e6:,.2f}M")
    m[1].metric("Gross margin", f"{k.iloc[1]:.1%}")
    m[2].metric("Lines sold", f"{int(k.iloc[2]):,}")
    m[3].metric("Customers", f"{int(k.iloc[3]):,}")
    m[4].metric("Lines discounted", f"{k.iloc[4]:.0%}")
    l, r = st.columns(2)
    mo = q(f"SELECT date_trunc('month', date) AS month, category, sum(revenue) AS revenue FROM sales WHERE {where} GROUP BY 1, 2 ORDER BY 1", *args)
    fig = px.area(mo, x="month", y="revenue", color="category", color_discrete_sequence=SERIES,
                  category_orders={"category": cats}, title="Monthly revenue by category")
    l.plotly_chart(style(fig), width="stretch")
    disc = q(f"""SELECT round(discount_pct * 100)::int AS discount, sum(revenue - cost) / sum(revenue) * 100 AS margin
                 FROM sales WHERE {where} GROUP BY 1 ORDER BY 1""", *args)
    fig = px.bar(disc, x="discount", y="margin", title="Gross margin % by discount level", color_discrete_sequence=[SERIES[0]],
                 labels={"discount": "Discount (%)", "margin": "Margin (%)"})
    r.plotly_chart(style(fig), width="stretch")
    st.subheader("Store ranking")
    st.dataframe(q(f"""SELECT store_name AS store, region, store_type AS type, round(sum(revenue)) AS revenue,
                       round(100 * sum(revenue - cost) / sum(revenue), 1) AS margin_pct, count(DISTINCT customer_key) AS customers
                       FROM sales WHERE {where} GROUP BY ALL ORDER BY revenue DESC""", *args), hide_index=True, width="stretch")

with tab2:
    p = ROOT / "data" / "processed" / "weekly_forecast.parquet"
    if not p.exists():
        st.error("Run python models.py first.")
    else:
        w = pd.read_parquet(p)
        mm = json.loads((ROOT / "results" / "model_metrics.json").read_text())["weekly_forecast"]
        m = st.columns(4)
        m[0].metric("Forecast MAPE (12 wk)", f"{mm['model_mape_pct']:.1f}%")
        m[1].metric("Same-week-last-year MAPE", f"{mm['baseline_seasonal_naive_mape_pct']:.1f}%")
        m[2].metric("12-week total error", f"{mm['total_revenue_error_pct']:+.1f}%")
        m[3].metric("Backtest folds", len(mm["rolling_backtest"]))
        fig = go.Figure()
        fig.add_scatter(x=w.week, y=w.revenue, name="Actual", line_color=SERIES[0])
        fig.add_scatter(x=w.week, y=w.forecast, name="Forecast", line=dict(color=SERIES[1], width=3))
        fig.update_layout(title="Weekly revenue (all stores) — last 12 weeks held out", hovermode="x unified")
        st.plotly_chart(style(fig, 380), width="stretch")
        st.caption("Store/category filters do not apply to this model; it forecasts total company revenue. "
                   "The data is synthetic, so week-to-week noise sets a floor on accuracy.")
        st.dataframe(pd.DataFrame(mm["rolling_backtest"]), hide_index=True, width="stretch")

with tab3:
    p = ROOT / "data" / "processed" / "customer_segments.parquet"
    if p.exists():
        c = pd.read_parquet(p)
        prof = pd.read_csv(ROOT / "results" / "customer_segments.csv")
        st.dataframe(prof[["segment", "customers", "recency_days", "orders", "revenue", "avg_discount",
                           "electronics_share", "revenue_share_pct"]], hide_index=True, width="stretch")
        order = prof.segment.tolist()
        fig = px.scatter(c.sample(min(2000, len(c)), random_state=1), x="frequency", y="monetary", color="segment",
                         log_x=True, log_y=True, opacity=0.6, color_discrete_sequence=SERIES,
                         category_orders={"segment": order}, labels={"frequency": "Shopping days", "monetary": "Revenue ($)"},
                         title="Customers by frequency and spend (log scales)")
        st.plotly_chart(style(fig, 420), width="stretch")
