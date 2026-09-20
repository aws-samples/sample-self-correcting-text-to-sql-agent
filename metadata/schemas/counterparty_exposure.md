# Table: public.counterparty_exposure

## DDL
```sql
CREATE TABLE public.counterparty_exposure (
    exposure_id       VARCHAR(36)   NOT NULL COMMENT 'Unique exposure record identifier',
    counterparty_id   VARCHAR(36)   NOT NULL COMMENT 'FK to counterparties.counterparty_id',
    portfolio_id      VARCHAR(36)   NOT NULL COMMENT 'FK to portfolios.portfolio_id',
    asset_class       VARCHAR(100)  NOT NULL COMMENT 'Financial instrument category',
    notional_amount   DECIMAL(18,2) NOT NULL COMMENT 'Face value of the contract in the specified currency',
    currency          VARCHAR(3)    NOT NULL COMMENT 'ISO 4217 currency code',
    exposure_date     DATE          NOT NULL COMMENT 'Date the exposure was recorded (updated daily)',
    risk_rating       VARCHAR(10)   NOT NULL COMMENT 'Internal credit rating AAA (lowest risk) to D (default)',
    region            VARCHAR(50)   NOT NULL COMMENT 'Geographic region of the counterparty',
    is_collateralized BOOLEAN       DEFAULT FALSE COMMENT 'Whether the exposure is backed by collateral'
);
```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| exposure_id | VARCHAR(36) | Unique exposure record identifier | `a1b2c3d4-...` |
| counterparty_id | VARCHAR(36) | FK to counterparties table | `x9y8z7w6-...` |
| asset_class | VARCHAR(100) | Financial instrument category | `Interest Rate Swap`, `Credit Default Swap`, `FX Forward`, `Equity Option`, `Repo` |
| notional_amount | DECIMAL(18,2) | Face value of the contract | `1000000.00` to `500000000.00` |
| currency | VARCHAR(3) | ISO 4217 currency code | `USD`, `EUR`, `GBP`, `JPY` |
| exposure_date | DATE | Date the exposure was recorded | `2025-06-30`, `2026-03-15` |
| risk_rating | VARCHAR(10) | Internal credit rating | `AAA`, `AA`, `A`, `BBB`, `BB`, `B`, `CCC`, `D` |
| region | VARCHAR(50) | Geographic region | `AMER`, `EMEA`, `APAC`, `LATAM` |
| is_collateralized | BOOLEAN | Backed by collateral | `TRUE`, `FALSE` |

## Relationships
- Joins to `public.counterparties` on `counterparty_exposure.counterparty_id = counterparties.counterparty_id`
- Joins to `public.portfolios` on `counterparty_exposure.portfolio_id = portfolios.portfolio_id`

## Common Query Patterns
- Total exposure: `SUM(notional_amount)`, usually grouped by counterparty or region
- By region: `WHERE region = 'APAC'`
- Investment grade: `WHERE risk_rating IN ('AAA','AA','A','BBB')`
- Uncollateralized risk: `WHERE is_collateralized = FALSE`
- Latest snapshot: `WHERE exposure_date = (SELECT MAX(exposure_date) FROM counterparty_exposure)`
