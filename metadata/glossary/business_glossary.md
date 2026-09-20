# Business Glossary

Maps risk-analytics terminology used by analysts to SQL-level implementation.

| Business Term | SQL Equivalent | Notes |
|---------------|---------------|-------|
| exposure | `SUM(counterparty_exposure.notional_amount)` | Analysts say "our exposure to X" meaning notional value |
| total exposure | `SUM(notional_amount)` | Usually grouped by counterparty or region |
| gross exposure | `SUM(notional_amount)` | Before netting or collateral |
| uncollateralized exposure | `SUM(notional_amount) WHERE is_collateralized = FALSE` | Exposure not backed by collateral |
| net MTM | `SUM(trades.mark_to_market)` | Net mark-to-market across trades |
| book / portfolio | `portfolio_id` | Join to portfolios for the book name |
| rating | `risk_rating` (exposure) or `credit_rating` (counterparty) | Analysts say "A-rated counterparties" |
| investment grade | `risk_rating IN ('AAA','AA','A','BBB')` | IG threshold |
| sub-investment grade / high yield | `risk_rating IN ('BB','B','CCC','D')` | Below BBB |
| defaulted | `risk_rating = 'D'` | In default |
| live trades | `trades.status = 'live'` | Currently active trades |
| maturing soon | `maturity_date <= CURRENT_DATE + INTERVAL '90 days'` | Within 90 days |
| active counterparty | `counterparties.is_active = TRUE` | Active trading relationship |
| desk | `portfolios.desk` | Trading desk that owns the book |

## Date Conventions
| Term | SQL Filter |
|------|-----------|
| today | `exposure_date = CURRENT_DATE` |
| latest snapshot | `exposure_date = (SELECT MAX(exposure_date) FROM counterparty_exposure)` |
| last 30 days | `exposure_date >= CURRENT_DATE - INTERVAL '30 days'` |
| this quarter | `DATE_TRUNC('quarter', exposure_date) = DATE_TRUNC('quarter', CURRENT_DATE)` |
| YTD | `exposure_date >= DATE_TRUNC('year', CURRENT_DATE)` |
| as of quarter end | `exposure_date = DATE_TRUNC('quarter', CURRENT_DATE) - INTERVAL '1 day'` |

## Region Mappings
| Business Term | Filter Value |
|---------------|-------------|
| Americas / US | `region = 'AMER'` |
| Europe | `region = 'EMEA'` |
| Asia / Asia-Pacific | `region = 'APAC'` |
| Latin America | `region = 'LATAM'` |

## Rating Scale (best to worst)
`AAA` > `AA` > `A` > `BBB` > `BB` > `B` > `CCC` > `D` (default). Investment grade is `BBB` and above.
