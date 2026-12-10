-- Data-quality checks before any analysis. Every check should return 0 problems.

-- name: dq_checks
SELECT 'fact rows without a matching customer' AS check_name,
       count(*) AS problems FROM fact_sales f LEFT JOIN dim_customer c USING (customer_key) WHERE c.customer_key IS NULL
UNION ALL
SELECT 'fact rows without a matching store', count(*) FROM fact_sales f LEFT JOIN dim_store s USING (store_key) WHERE s.store_key IS NULL
UNION ALL
SELECT 'fact rows without a matching product', count(*) FROM fact_sales f LEFT JOIN dim_product p USING (product_key) WHERE p.product_key IS NULL
UNION ALL
SELECT 'fact rows without a matching date', count(*) FROM fact_sales f LEFT JOIN dim_date d USING (date_key) WHERE d.date_key IS NULL
UNION ALL
SELECT 'duplicate sale_id', count(*) - count(DISTINCT sale_id) FROM fact_sales
UNION ALL
SELECT 'duplicate product_key in dim_product', count(*) - count(DISTINCT product_key) FROM dim_product
UNION ALL
-- unit_price is rounded to the cent, so allow half a cent of rounding per unit (max gap seen: $0.03)
SELECT 'revenue <> quantity x unit_price x (1 - discount), beyond rounding', count(*) FROM fact_sales
       WHERE abs(revenue - quantity * unit_price * (1 - discount_pct)) > 0.005 * quantity + 0.01
UNION ALL
SELECT 'fact category differs from product category', count(*) FROM fact_sales f JOIN dim_product p USING (product_key) WHERE f.category <> p.category
UNION ALL
SELECT 'sale dated before customer joined', count(*) FROM fact_sales f
       JOIN dim_customer c USING (customer_key) JOIN dim_date d USING (date_key) WHERE d.date < c.joined_on
UNION ALL
SELECT 'null or non-positive quantity / price', count(*) FROM fact_sales
       WHERE quantity IS NULL OR quantity <= 0 OR unit_price IS NULL OR unit_price <= 0;

-- name: lines_sold_below_cost
-- Not an error, but worth knowing: discounted lines that lose money.
SELECT count(*) AS lines_below_cost,
       round(100.0 * count(*) / (SELECT count(*) FROM fact_sales), 2) AS pct_of_lines,
       round(sum(f.revenue - f.quantity * p.unit_cost), 2) AS margin_lost
FROM fact_sales f JOIN dim_product p USING (product_key)
WHERE f.revenue < f.quantity * p.unit_cost;
