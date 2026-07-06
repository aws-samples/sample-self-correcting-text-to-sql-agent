# Table: public.orders

## DDL
```sql
CREATE TABLE public.orders (
    order_id        VARCHAR(36)   NOT NULL COMMENT 'Unique order identifier (UUID)',
    customer_id     VARCHAR(36)   NOT NULL COMMENT 'FK to customers.customer_id',
    order_date      DATE          NOT NULL COMMENT 'Date the order was placed',
    status          VARCHAR(20)   NOT NULL COMMENT 'Order status',
    total_amount    DECIMAL(12,2) NOT NULL COMMENT 'Order total in USD',
    discount_amount DECIMAL(12,2) DEFAULT 0 COMMENT 'Total discount applied',
    region          VARCHAR(50)   NOT NULL COMMENT 'Geographic region',
    channel         VARCHAR(20)   NOT NULL COMMENT 'Sales channel',
    created_at      TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP     NOT NULL DEFAULT CURRENT_TIMESTAMP
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| order_id | VARCHAR(36) | Unique order identifier (UUID) | `a1b2c3d4-...` |
| customer_id | VARCHAR(36) | Foreign key to customers table | `x9y8z7w6-...` |
| order_date | DATE | Date the order was placed | `2025-01-15`, `2026-03-22` |
| status | VARCHAR(20) | Current order status | `completed`, `pending`, `cancelled`, `refunded` |
| total_amount | DECIMAL(12,2) | Order total in USD (before discount) | `149.99`, `2500.00` |
| discount_amount | DECIMAL(12,2) | Total discount applied | `0.00`, `25.50` |
| region | VARCHAR(50) | Geographic region | `North America`, `EMEA`, `APAC`, `LATAM` |
| channel | VARCHAR(20) | Sales channel | `web`, `mobile`, `in-store`, `partner` |

## Relationships
- Joins to `public.customers` on `orders.customer_id = customers.customer_id`
- Joins to `public.order_items` on `orders.order_id = order_items.order_id`

## Common Query Patterns
- Revenue by month: `SELECT DATE_TRUNC('month', order_date), SUM(total_amount)`
- Filter by status: `WHERE status = 'completed'`
- Net revenue: `SUM(total_amount - discount_amount)`
- Last 30 days: `WHERE order_date >= CURRENT_DATE - INTERVAL '30 days'`
