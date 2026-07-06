# Table: public.products

## DDL
```sql
CREATE TABLE public.products (
    product_id      VARCHAR(36)   NOT NULL COMMENT 'Unique product identifier',
    sku             VARCHAR(50)   NOT NULL COMMENT 'Stock keeping unit',
    name            VARCHAR(300)  NOT NULL COMMENT 'Product name',
    category        VARCHAR(100)  NOT NULL COMMENT 'Product category',
    subcategory     VARCHAR(100)  COMMENT 'Product subcategory',
    unit_price      DECIMAL(10,2) NOT NULL COMMENT 'Current unit price in USD',
    cost_price      DECIMAL(10,2) NOT NULL COMMENT 'Cost to acquire/produce',
    inventory_qty   INTEGER       DEFAULT 0 COMMENT 'Current inventory quantity',
    is_active       BOOLEAN       DEFAULT TRUE COMMENT 'Product currently sold',
    launch_date     DATE          COMMENT 'Product launch date'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| product_id | VARCHAR(36) | Unique product identifier | `p1q2r3s4-...` |
| sku | VARCHAR(50) | Stock keeping unit code | `SKU-001234` |
| category | VARCHAR(100) | Top-level product category | `Electronics`, `Apparel`, `Home & Garden`, `Food & Beverage` |
| subcategory | VARCHAR(100) | Sub-category | `Laptops`, `T-Shirts`, `Furniture` |
| unit_price | DECIMAL(10,2) | Current selling price USD | `29.99`, `1299.00` |
| cost_price | DECIMAL(10,2) | Cost price USD | `15.00`, `850.00` |
| inventory_qty | INTEGER | Units currently in stock | `0` to `50000` |

## Relationships
- Referenced by `public.order_items` on `products.product_id = order_items.product_id`

## Common Query Patterns
- Margin calculation: `(unit_price - cost_price) / unit_price AS margin_pct`
- Low stock: `WHERE inventory_qty < 10 AND is_active = TRUE`
- By category: `GROUP BY category`
