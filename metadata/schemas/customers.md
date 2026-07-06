# Table: public.customers

## DDL
```sql
CREATE TABLE public.customers (
    customer_id     VARCHAR(36)   NOT NULL COMMENT 'Unique customer identifier',
    email           VARCHAR(255)  NOT NULL COMMENT 'Customer email address',
    name            VARCHAR(200)  NOT NULL COMMENT 'Full name',
    segment         VARCHAR(50)   NOT NULL COMMENT 'Customer segment',
    tier            VARCHAR(20)   NOT NULL COMMENT 'Loyalty tier',
    signup_date     DATE          NOT NULL COMMENT 'Account creation date',
    region          VARCHAR(50)   NOT NULL COMMENT 'Geographic region',
    lifetime_value  DECIMAL(12,2) DEFAULT 0 COMMENT 'Cumulative spend',
    is_active       BOOLEAN       DEFAULT TRUE COMMENT 'Active account flag',
    last_order_date DATE          COMMENT 'Most recent order date'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| customer_id | VARCHAR(36) | Unique customer identifier | `x9y8z7w6-...` |
| segment | VARCHAR(50) | Customer segment | `enterprise`, `mid-market`, `smb`, `consumer` |
| tier | VARCHAR(20) | Loyalty tier | `platinum`, `gold`, `silver`, `bronze` |
| region | VARCHAR(50) | Geographic region | `North America`, `EMEA`, `APAC`, `LATAM` |
| lifetime_value | DECIMAL(12,2) | Total cumulative spend in USD | `0.00` to `500000.00` |
| is_active | BOOLEAN | Whether account is active | `TRUE`, `FALSE` |

## Relationships
- Referenced by `public.orders` on `customers.customer_id = orders.customer_id`

## Common Query Patterns
- Active customers: `WHERE is_active = TRUE`
- High-value: `WHERE lifetime_value > 10000`
- Churn candidates: `WHERE last_order_date < CURRENT_DATE - INTERVAL '90 days' AND is_active = TRUE`
