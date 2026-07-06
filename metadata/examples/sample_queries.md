# Example Queries

Natural language → SQL pairs for reference. These help the agent learn query patterns.

## Revenue & Sales

**Q: What was total revenue last month?**
```sql
SELECT SUM(total_amount) AS revenue
FROM public.orders
WHERE status = 'completed'
  AND DATE_TRUNC('month', order_date) = DATE_TRUNC('month', CURRENT_DATE) - INTERVAL '1 month';
```

**Q: Show me daily revenue for the past 7 days**
```sql
SELECT order_date, SUM(total_amount) AS daily_revenue, COUNT(*) AS order_count
FROM public.orders
WHERE status = 'completed'
  AND order_date >= CURRENT_DATE - INTERVAL '7 days'
GROUP BY order_date
ORDER BY order_date;
```

**Q: Revenue by region this quarter**
```sql
SELECT region, SUM(total_amount) AS revenue, COUNT(*) AS orders
FROM public.orders
WHERE status = 'completed'
  AND DATE_TRUNC('quarter', order_date) = DATE_TRUNC('quarter', CURRENT_DATE)
GROUP BY region
ORDER BY revenue DESC;
```

## Customer Analytics

**Q: How many active customers do we have?**
```sql
SELECT COUNT(*) AS active_customers
FROM public.customers
WHERE is_active = TRUE;
```

**Q: Top 10 customers by lifetime value**
```sql
SELECT customer_id, name, segment, tier, lifetime_value
FROM public.customers
WHERE is_active = TRUE
ORDER BY lifetime_value DESC
LIMIT 10;
```

**Q: Which customers are at risk of churning?**
```sql
SELECT customer_id, name, email, last_order_date, lifetime_value
FROM public.customers
WHERE is_active = TRUE
  AND last_order_date < CURRENT_DATE - INTERVAL '90 days'
ORDER BY lifetime_value DESC
LIMIT 50;
```

## Product & Inventory

**Q: Which products are low on stock?**
```sql
SELECT product_id, sku, name, category, inventory_qty
FROM public.products
WHERE inventory_qty < 10
  AND is_active = TRUE
ORDER BY inventory_qty ASC;
```

**Q: What are our highest margin products?**
```sql
SELECT product_id, name, category, unit_price, cost_price,
       ROUND((unit_price - cost_price) / unit_price * 100, 2) AS margin_pct
FROM public.products
WHERE is_active = TRUE
ORDER BY margin_pct DESC
LIMIT 20;
```

## Aggregations & Trends

**Q: Monthly revenue trend YTD**
```sql
SELECT DATE_TRUNC('month', order_date) AS month,
       SUM(total_amount) AS revenue,
       COUNT(DISTINCT customer_id) AS unique_customers,
       COUNT(*) AS total_orders
FROM public.orders
WHERE status = 'completed'
  AND order_date >= DATE_TRUNC('year', CURRENT_DATE)
GROUP BY DATE_TRUNC('month', order_date)
ORDER BY month;
```

**Q: Average order value by channel**
```sql
SELECT channel, 
       ROUND(AVG(total_amount), 2) AS avg_order_value,
       COUNT(*) AS order_count
FROM public.orders
WHERE status = 'completed'
  AND order_date >= CURRENT_DATE - INTERVAL '30 days'
GROUP BY channel
ORDER BY avg_order_value DESC;
```
