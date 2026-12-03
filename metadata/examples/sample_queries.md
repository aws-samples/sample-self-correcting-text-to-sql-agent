# Example Queries

Natural language → SQL pairs for reference. These help the agent learn query patterns.

## Exposure

**Q: What is our total exposure to APAC counterparties?**
```sql
SELECT SUM(notional_amount) AS total_exposure
FROM public.counterparty_exposure
WHERE region = 'APAC'
  AND exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure);
```

**Q: Show total exposure by region**
```sql
SELECT region, SUM(notional_amount) AS total_exposure, COUNT(*) AS positions
FROM public.counterparty_exposure
WHERE exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure)
GROUP BY region
ORDER BY total_exposure DESC;
```

**Q: Top 10 counterparties by exposure**
```sql
SELECT c.counterparty_id, c.legal_name, c.sector, SUM(e.notional_amount) AS total_exposure
FROM public.counterparty_exposure e
JOIN public.counterparties c ON e.counterparty_id = c.counterparty_id
WHERE e.exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure)
GROUP BY c.counterparty_id, c.legal_name, c.sector
ORDER BY total_exposure DESC
LIMIT 10;
```
Group by `counterparty_id`, not only by name. Different counterparties can share a legal name.

## Credit Risk

**Q: How much uncollateralized exposure do we have to sub-investment-grade counterparties?**
```sql
SELECT SUM(notional_amount) AS uncollateralized_hy_exposure
FROM public.counterparty_exposure
WHERE is_collateralized = FALSE
  AND risk_rating IN ('BB','B','CCC','D')
  AND exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure);
```

**Q: Exposure broken down by risk rating**
```sql
SELECT risk_rating, SUM(notional_amount) AS exposure, COUNT(*) AS positions
FROM public.counterparty_exposure
WHERE exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure)
GROUP BY risk_rating
ORDER BY exposure DESC;
```

**Q: Which active counterparties are rated below investment grade?**
```sql
SELECT legal_name, sector, region, credit_rating
FROM public.counterparties
WHERE is_active = TRUE
  AND credit_rating IN ('BB','B','CCC','D')
ORDER BY credit_rating;
```

## Portfolios & Trades

**Q: Net mark-to-market by desk**
```sql
SELECT p.desk, SUM(t.mark_to_market) AS net_mtm, COUNT(*) AS live_trades
FROM public.trades t
JOIN public.portfolios p ON t.portfolio_id = p.portfolio_id
WHERE t.status = 'live'
GROUP BY p.desk
ORDER BY net_mtm DESC;
```

**Q: Which live trades mature in the next 90 days?**
```sql
SELECT trade_id, asset_class, notional, currency, maturity_date
FROM public.trades
WHERE status = 'live'
  AND maturity_date >= CURRENT_DATE
  AND maturity_date <= CURRENT_DATE + INTERVAL '90 days'
ORDER BY maturity_date;
```

**Q: Exposure by asset class**
```sql
SELECT asset_class, SUM(notional_amount) AS exposure, COUNT(*) AS positions
FROM public.counterparty_exposure
WHERE exposure_date = (SELECT MAX(exposure_date) FROM public.counterparty_exposure)
GROUP BY asset_class
ORDER BY exposure DESC;
```
