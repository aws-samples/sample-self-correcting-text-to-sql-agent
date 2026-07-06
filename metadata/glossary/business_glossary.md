# Business Glossary

Maps business terminology used by analysts to SQL-level implementation.

| Business Term | SQL Equivalent | Notes |
|---------------|---------------|-------|
| revenue | `SUM(orders.total_amount)` | Only `status = 'completed'` orders |
| net revenue | `SUM(orders.total_amount - orders.discount_amount)` | After discounts, completed only |
| GMV | `SUM(orders.total_amount)` | Gross Merchandise Value — all statuses except cancelled |
| AOV | `AVG(orders.total_amount)` | Average Order Value — completed orders |
| active customers | `COUNT(DISTINCT customer_id) WHERE is_active = TRUE` | Currently active accounts |
| MAU | `COUNT(DISTINCT customer_id)` with `last_order_date` in last 30 days | Monthly Active Users |
| churn | Customers where `last_order_date < CURRENT_DATE - 90 days AND is_active = TRUE` | 90-day inactivity threshold |
| high-value customer | `lifetime_value > 10000` | Top-tier spending threshold |
| conversion rate | `completed_orders / total_sessions * 100` | Requires sessions table join |
| margin | `(unit_price - cost_price) / unit_price` | Product-level gross margin |
| low stock | `inventory_qty < 10 AND is_active = TRUE` | Reorder threshold |
| YoY growth | `(current_period - prior_period) / prior_period * 100` | Year-over-year percentage |
| MoM growth | Same formula, month-over-month | Use `DATE_TRUNC('month', ...)` |
| basket size | `COUNT(DISTINCT product_id)` per order | Items per order |
| repeat rate | Customers with `COUNT(order_id) > 1` / total customers | Repeat purchase rate |

## Date Conventions
| Term | SQL Filter |
|------|-----------|
| today | `order_date = CURRENT_DATE` |
| yesterday | `order_date = CURRENT_DATE - 1` |
| last 7 days | `order_date >= CURRENT_DATE - INTERVAL '7 days'` |
| last 30 days | `order_date >= CURRENT_DATE - INTERVAL '30 days'` |
| this month | `DATE_TRUNC('month', order_date) = DATE_TRUNC('month', CURRENT_DATE)` |
| last month | `DATE_TRUNC('month', order_date) = DATE_TRUNC('month', CURRENT_DATE) - INTERVAL '1 month'` |
| this quarter | `DATE_TRUNC('quarter', order_date) = DATE_TRUNC('quarter', CURRENT_DATE)` |
| YTD | `order_date >= DATE_TRUNC('year', CURRENT_DATE)` |

## Region Mappings
| Business Term | Filter Value |
|---------------|-------------|
| US / domestic | `region = 'North America'` |
| Europe | `region = 'EMEA'` |
| Asia | `region = 'APAC'` |
| Latin America | `region = 'LATAM'` |
