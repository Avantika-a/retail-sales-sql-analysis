# Retail Sales Analysis (SQL joins, data cleaning, KPIs)

SQL analysis of a retail chain's star schema: **20 stores, 2,000 loyalty customers, 400 products, 43,900 sale lines over 2024–2025**. The focus is practising multi-table joins, validating data before trusting it, and turning raw sales lines into business KPIs.

![Monthly revenue](images/monthly_revenue.png)

## Data model

```
dim_date (731) ─────────┐
dim_product (400) ──────┼──> fact_sales (43,900)
dim_customer (2,000) ───┤
dim_store (20) ─────────┘
```

A single `sales` view joins the fact table to all four dimensions, so every KPI query reads like the business question it answers.

## Step 1 — Data quality (`sql/01_data_quality.sql`)

Ten checks run before any analysis: orphaned foreign keys on all four joins, duplicate keys, category consistency between fact and dimension, sales dated before the customer joined, null or non-positive values, and whether `revenue = quantity × unit_price × (1 − discount)`. **All ten pass.**

One finding worth noting: the revenue formula is off by up to **$0.03** on 2,530 lines when checked to the cent. That is rounding — `unit_price` is stored to the cent, then multiplied by quantity — so the check uses a rounding-aware tolerance. Separately, **566 discounted lines (1.3%) sell below cost**, losing $3,415 of margin.

## Step 2 — KPIs (`sql/02_kpis.sql`)

| KPI | 2024 | 2025 |
|---|---|---|
| Revenue | $1,123,323 | $1,345,417 (**+19.8%**) |
| Gross margin | 32.7% | 32.3% |
| Active customers | 1,703 | 1,985 |
| Revenue per customer | $659.61 | $677.79 |

## Key findings

- **Growth:** monthly revenue grew from **$82,000 (Jan 2024) to $148,000 (Dec 2025)**, 1.8×; December 2025 was +28.7% year over year.
- **Electronics drives revenue, Grocery drives traffic:** Electronics is **42% of revenue from 8.8% of sale lines** but has the lowest margin (20.3%). Grocery is **62% of lines but 12% of revenue**. Apparel has the best margin (51.0%).
- **Discounts are expensive:** gross margin falls from **39.2% at full price to 14.8% at a 30% discount**. 59% of lines carry some discount.
- **Brand tiers:** Standard earns the highest margin (35.3%), ahead of Premium (32.3%) and Budget (29.5%) — premium products are discounted no more often, they just carry thinner markups.
- **Customer concentration:** the **top 10% of customers generate 50.2% of revenue**; the top 30% generate 75%.
- **Stores:** Austin Flagship is #1 with $433,655 — more than double the #2 store. All four Outlets rank in the bottom six. Austin is also the top destination for customers shopping away from their home city.
- **Weekly rhythm:** Saturday is the busiest day (19.8% of revenue), Friday second.

![Category mix](images/category_mix.png)
![Margin by discount](images/margin_by_discount.png)
![Customer deciles](images/customer_deciles.png)

## SQL techniques used

Multi-table `JOIN`s across a star schema · anti-joins (`LEFT JOIN … IS NULL`) for orphan checks · `UNION ALL` check suites · window functions (`LAG` for MoM/YoY, running `SUM … OVER` for YTD, `RANK` overall and `PARTITION BY` region, `NTILE` deciles) · conditional aggregation · CTEs.

## Forecasting and segmentation (`models.py`)

### 12-week revenue forecast
- **Method.** LightGBM models the ratio of weekly revenue to a linear trend, using calendar features (week of year, month, Q4, holiday weeks). The trend is added back afterwards, because tree models cannot extrapolate growth on their own.
- **Validation.** Rolling-origin backtest with 4 origins in 2025, each forecasting the next 12 weeks. The final test is the last 12 weeks of 2025.

| Method | MAPE, final 12 weeks | Mean MAPE, 4 backtest folds |
|---|---|---|
| **LightGBM on detrended revenue** | **11.0%** | 11.5% |
| Linear trend only | 11.8% | 10.7% |
| Same week last year | 18.0% | 18.7% |

- **Totals.** The 12-week total comes in **4.5% under** actual.
- **Honest reading.** The model clearly beats the naive seasonal baseline. Against a plain linear trend, though, the comparison is mixed: it wins the final fold and one of the other three. Week-to-week noise in this synthetic data sets a floor of about 10% MAPE. A real business with promotions and calendar events would give the calendar features more to work with.

![Weekly forecast](images/weekly_forecast.png)

### Customer segmentation
- **Method.** K-means on standardised log-RFM (recency, frequency, monetary) plus average discount, number of categories bought, and Electronics share.
- **Choice of k.** Silhouette scores were compared for k = 2–8. k = 2 scored best (0.26), but k = 3 (0.22) was chosen because it is more actionable and the silhouette cost is small. That rule is fixed in code: take the best k ≥ 3 if it is within 0.05 of the best overall.
- **Stability.** Refitting on 20 bootstrap samples gives a mean adjusted Rand index of **0.92**, so the segments are stable.

| Segment | Customers | Median orders | Median revenue | Share of revenue |
|---|---|---|---|---|
| High-value | 538 (27%) | 28 | $1,814 | **67.8%** |
| Occasional mixed-basket buyers | 772 (39%) | 10 | $598 | 23.5% |
| Low-spend essentials buyers | 690 (35%) | 8 | $248 | 8.8% |

The essentials segment almost never buys Electronics (1% of lines). That makes it the natural target for cross-sell campaigns.

![Segments](images/customer_segments.png)

## Dashboard

```bash
streamlit run app.py
```
Three tabs: performance (KPIs, category trend, margin by discount, store ranking, filterable by year, region and category), revenue forecast with backtest table, and customer segments.

![Dashboard](images/dashboard_performance.jpg)

## Run it

```bash
pip install -r requirements.txt
python analysis.py     # SQL analysis
python models.py       # forecast + segmentation
streamlit run app.py
```

Outputs: `results/*.csv` (one per query), `results/model_metrics.json`, and `images/*.png`.

## Data

[Retail star schema](https://www.misata.studio/datasets/retail-star-schema) by Misata Studio — a **synthetic** dataset released under CC0 (public domain). No real customers or transactions. Included in `data/`; the publisher's notes are in `data/DATASET_README.md`.

**Tools:** SQL (DuckDB), Python, pandas, LightGBM, scikit-learn, Plotly, Streamlit, matplotlib
