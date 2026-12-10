-- KPI analysis on the star schema. `sales` is a view joining the fact table to all four dimensions
-- (created in analysis.py) so each query reads like a business question.

-- name: headline_kpis
SELECT d.year,
       round(sum(revenue), 2)                                    AS revenue,
       round(sum(revenue - quantity * unit_cost), 2)             AS gross_profit,
       round(100 * sum(revenue - quantity * unit_cost) / sum(revenue), 1) AS gross_margin_pct,
       count(*)                                                  AS sale_lines,
       sum(quantity)::INT                                        AS units,
       count(DISTINCT customer_key)                              AS active_customers,
       round(sum(revenue) / count(DISTINCT customer_key), 2)     AS revenue_per_customer,
       round(avg(discount_pct) * 100, 1)                         AS avg_discount_pct
FROM sales d
GROUP BY d.year ORDER BY d.year;

-- name: monthly_revenue
-- Month-over-month and year-over-year growth with window functions.
WITH m AS (
  SELECT year, month, sum(revenue) AS revenue FROM sales GROUP BY year, month
)
SELECT year, month, make_date(year, month, 1) AS month_start, round(revenue, 2) AS revenue,
       round(100 * (revenue / lag(revenue) OVER (ORDER BY year, month) - 1), 1)        AS mom_growth_pct,
       round(100 * (revenue / lag(revenue, 12) OVER (ORDER BY year, month) - 1), 1)    AS yoy_growth_pct,
       round(sum(revenue) OVER (PARTITION BY year ORDER BY month), 2)                  AS ytd_revenue
FROM m ORDER BY year, month;

-- name: category_performance
SELECT category,
       round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue) / sum(sum(revenue)) OVER (), 2) AS revenue_share_pct,
       round(100 * sum(revenue - quantity * unit_cost) / sum(revenue), 1) AS gross_margin_pct,
       count(*) AS sale_lines,
       round(100.0 * count(*) / sum(count(*)) OVER (), 1) AS line_share_pct,
       round(sum(revenue) / count(*), 2) AS revenue_per_line
FROM sales GROUP BY category ORDER BY revenue DESC;

-- name: category_by_region
SELECT store_region AS region, category, round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue) / sum(sum(revenue)) OVER (PARTITION BY store_region), 1) AS share_of_region_pct
FROM sales GROUP BY store_region, category ORDER BY region, revenue DESC;

-- name: margin_by_tier
SELECT subcategory AS brand_tier,
       round(sum(revenue), 2) AS revenue,
       round(sum(quantity * unit_cost), 2) AS cost,
       round(100 * (1 - sum(quantity * unit_cost) / sum(revenue)), 1) AS gross_margin_pct,
       round(avg(discount_pct) * 100, 1) AS avg_discount_pct
FROM sales GROUP BY subcategory ORDER BY gross_margin_pct DESC;

-- name: discount_impact
-- How much margin do deeper discounts cost?
SELECT round(discount_pct * 100)::INT AS discount_pct,
       count(*) AS sale_lines,
       round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue - quantity * unit_cost) / sum(revenue), 1) AS gross_margin_pct
FROM sales GROUP BY 1 ORDER BY discount_pct;

-- name: store_ranking
SELECT store_name, store_region AS region, store_type,
       round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue - quantity * unit_cost) / sum(revenue), 1) AS gross_margin_pct,
       count(DISTINCT customer_key) AS customers,
       rank() OVER (ORDER BY sum(revenue) DESC) AS revenue_rank,
       rank() OVER (PARTITION BY store_region ORDER BY sum(revenue) DESC) AS rank_in_region
FROM sales GROUP BY store_name, store_region, store_type ORDER BY revenue_rank;

-- name: top_products
SELECT product_name, category, brand,
       sum(quantity)::INT AS units, round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue - quantity * unit_cost) / sum(revenue), 1) AS gross_margin_pct
FROM sales GROUP BY product_name, category, brand ORDER BY revenue DESC LIMIT 10;

-- name: weekday_pattern
SELECT day_of_week, day_name, count(*) AS sale_lines, round(sum(revenue), 2) AS revenue
FROM sales GROUP BY day_of_week, day_name ORDER BY day_of_week;

-- name: customer_concentration
-- Pareto check: what share of revenue comes from the top 10% / 20% of customers?
WITH c AS (
  SELECT customer_key, sum(revenue) AS revenue,
         ntile(10) OVER (ORDER BY sum(revenue) DESC) AS decile
  FROM sales GROUP BY customer_key
)
SELECT decile, count(*) AS customers, round(sum(revenue), 2) AS revenue,
       round(100 * sum(revenue) / sum(sum(revenue)) OVER (), 1) AS revenue_share_pct,
       round(100 * sum(sum(revenue)) OVER (ORDER BY decile) / sum(sum(revenue)) OVER (), 1) AS cumulative_share_pct
FROM c GROUP BY decile ORDER BY decile;

-- name: segment_performance
SELECT customer_segment AS segment, count(DISTINCT customer_key) AS customers,
       round(sum(revenue), 2) AS revenue,
       round(sum(revenue) / count(DISTINCT customer_key), 2) AS revenue_per_customer
FROM sales GROUP BY customer_segment ORDER BY revenue DESC;

-- name: away_shopping
-- Customers buying outside their home city (multi-dimension join).
SELECT customer_city AS home_city, store_city, count(*) AS sale_lines,
       count(DISTINCT customer_key) AS customers
FROM sales WHERE customer_city <> store_city
GROUP BY customer_city, store_city ORDER BY sale_lines DESC LIMIT 10;
