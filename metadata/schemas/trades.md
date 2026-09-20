# Table: public.trades

## DDL
```sql
CREATE TABLE public.trades (
    trade_id         VARCHAR(36)   NOT NULL COMMENT 'Unique trade identifier',
    portfolio_id     VARCHAR(36)   NOT NULL COMMENT 'FK to portfolios.portfolio_id',
    counterparty_id  VARCHAR(36)   NOT NULL COMMENT 'FK to counterparties.counterparty_id',
    trade_date       DATE          NOT NULL COMMENT 'Date the trade was executed',
    maturity_date    DATE          NOT NULL COMMENT 'Trade maturity/expiry date',
    asset_class      VARCHAR(100)  NOT NULL COMMENT 'Instrument category',
    notional         DECIMAL(18,2) NOT NULL COMMENT 'Trade notional in trade currency',
    currency         VARCHAR(3)    NOT NULL COMMENT 'ISO 4217 currency code',
    mark_to_market   DECIMAL(18,2) NOT NULL COMMENT 'Current mark-to-market value in USD',
    status           VARCHAR(20)   NOT NULL COMMENT 'Trade lifecycle status'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| trade_id | VARCHAR(36) | Unique trade identifier | `t1u2v3w4-...` |
| portfolio_id | VARCHAR(36) | FK to portfolios table | `p1q2r3s4-...` |
| counterparty_id | VARCHAR(36) | FK to counterparties table | `x9y8z7w6-...` |
| trade_date | DATE | Execution date | `2025-11-02`, `2026-04-18` |
| maturity_date | DATE | Maturity/expiry date | `2027-11-02`, `2031-04-18` |
| asset_class | VARCHAR(100) | Instrument category | `Interest Rate Swap`, `Credit Default Swap`, `FX Forward`, `Equity Option`, `Repo` |
| notional | DECIMAL(18,2) | Trade notional | `1000000.00` to `250000000.00` |
| currency | VARCHAR(3) | ISO 4217 currency code | `USD`, `EUR`, `GBP`, `JPY` |
| mark_to_market | DECIMAL(18,2) | Current MTM value in USD | `-5000000.00` to `5000000.00` |
| status | VARCHAR(20) | Trade lifecycle status | `live`, `matured`, `terminated`, `novated` |

## Relationships
- Joins to `public.portfolios` on `trades.portfolio_id = portfolios.portfolio_id`
- Joins to `public.counterparties` on `trades.counterparty_id = counterparties.counterparty_id`

## Common Query Patterns
- Live trades: `WHERE status = 'live'`
- Maturing soon: `WHERE maturity_date <= CURRENT_DATE + INTERVAL '90 days' AND status = 'live'`
- Net MTM by desk: join to portfolios and `SUM(mark_to_market)`
- By asset class: `GROUP BY asset_class`
