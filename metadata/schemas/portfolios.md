# Table: public.portfolios

## DDL
```sql
CREATE TABLE public.portfolios (
    portfolio_id    VARCHAR(36)   NOT NULL COMMENT 'Unique portfolio (book) identifier',
    portfolio_name  VARCHAR(200)  NOT NULL COMMENT 'Trading book name',
    desk            VARCHAR(100)  NOT NULL COMMENT 'Trading desk that owns the book',
    strategy        VARCHAR(100)  NOT NULL COMMENT 'Trading strategy classification',
    base_currency   VARCHAR(3)    NOT NULL COMMENT 'Reporting currency of the book',
    inception_date  DATE          NOT NULL COMMENT 'Date the book was opened',
    is_active       BOOLEAN       DEFAULT TRUE COMMENT 'Whether the book is currently trading'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| portfolio_id | VARCHAR(36) | Unique portfolio identifier | `p1q2r3s4-...` |
| portfolio_name | VARCHAR(200) | Trading book name | `Global Rates`, `EM Credit`, `G10 FX` |
| desk | VARCHAR(100) | Trading desk | `Rates`, `Credit`, `FX`, `Equities`, `Repo` |
| strategy | VARCHAR(100) | Strategy classification | `Market Making`, `Relative Value`, `Directional`, `Hedging` |
| base_currency | VARCHAR(3) | Reporting currency | `USD`, `EUR`, `GBP` |
| is_active | BOOLEAN | Active book flag | `TRUE`, `FALSE` |

## Relationships
- Referenced by `public.counterparty_exposure` on `portfolios.portfolio_id = counterparty_exposure.portfolio_id`
- Referenced by `public.trades` on `portfolios.portfolio_id = trades.portfolio_id`

## Common Query Patterns
- Active books: `WHERE is_active = TRUE`
- By desk: `GROUP BY desk`
- Exposure by book: join to counterparty_exposure and `SUM(notional_amount)`
