"""
Seed the benchmark database with realistic risk-analytics data.

Generates:
  - 150 counterparties
  - 40 portfolios (trading books)
  - 8,000 counterparty_exposure records (daily snapshots across recent quarters)
  - 6,000 trades

Usage:
    pip install psycopg2-binary
    python 02_seed_data.py \
        --host <rds-endpoint> --port 5432 \
        --dbname analytics_db --user agent_user --password '<pwd>'
"""

import argparse
import random
import uuid
from datetime import date, timedelta

import psycopg2
from psycopg2.extras import execute_values

REGIONS = ["AMER", "EMEA", "APAC", "LATAM"]
SECTORS = ["Banking", "Insurance", "Hedge Fund", "Sovereign", "Corporate", "Asset Manager"]
RATINGS = ["AAA", "AA", "A", "BBB", "BB", "B", "CCC", "D"]
RATING_WEIGHTS = [5, 15, 25, 25, 15, 8, 5, 2]  # skew toward investment grade
ASSET_CLASSES = ["Interest Rate Swap", "Credit Default Swap", "FX Forward", "Equity Option", "Repo"]
CURRENCIES = ["USD", "EUR", "GBP", "JPY"]
DESKS = ["Rates", "Credit", "FX", "Equities", "Repo"]
STRATEGIES = ["Market Making", "Relative Value", "Directional", "Hedging"]
TRADE_STATUS = ["live", "live", "live", "matured", "terminated", "novated"]

CP_NAME_PREFIXES = ["Meridian", "Deutsche", "Pacific", "Atlas", "Sterling", "Nordic",
                    "Summit", "Crown", "Vertex", "Harbor", "Zenith", "Cardinal"]
CP_NAME_SUFFIXES = ["Capital Group", "Finanz AG", "Securities Ltd", "Partners LLC",
                    "Bank plc", "Holdings", "Investments", "Asset Management"]


def rand_date(start_days_ago, end_days_ago=0):
    return date.today() - timedelta(days=random.randint(end_days_ago, start_days_ago))


def weighted_rating():
    return random.choices(RATINGS, weights=RATING_WEIGHTS, k=1)[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--host", required=True)
    ap.add_argument("--port", default="5432")
    ap.add_argument("--dbname", required=True)
    ap.add_argument("--user", required=True)
    ap.add_argument("--password", required=True)
    ap.add_argument("--counterparties", type=int, default=150)
    ap.add_argument("--portfolios", type=int, default=40)
    ap.add_argument("--exposures", type=int, default=8000)
    ap.add_argument("--trades", type=int, default=6000)
    args = ap.parse_args()

    conn = psycopg2.connect(host=args.host, port=args.port, dbname=args.dbname,
                            user=args.user, password=args.password)
    conn.autocommit = False
    cur = conn.cursor()

    # ---- counterparties ----
    counterparties, cp_ids = [], []
    for _ in range(args.counterparties):
        cid = str(uuid.uuid4())
        cp_ids.append(cid)
        name = f"{random.choice(CP_NAME_PREFIXES)} {random.choice(CP_NAME_SUFFIXES)}"
        counterparties.append((
            cid, name, random.choice(SECTORS), random.choice(REGIONS),
            weighted_rating(), rand_date(1800, 60), random.random() > 0.1, None,
        ))
    execute_values(cur,
        "INSERT INTO counterparties (counterparty_id,legal_name,sector,region,credit_rating,onboarding_date,is_active,parent_entity) VALUES %s",
        counterparties)
    print(f"inserted {len(counterparties)} counterparties")

    # ---- portfolios ----
    portfolios, pf_ids = [], []
    for i in range(args.portfolios):
        pid = str(uuid.uuid4())
        pf_ids.append(pid)
        desk = random.choice(DESKS)
        portfolios.append((
            pid, f"{desk} Book {i+1}", desk, random.choice(STRATEGIES),
            random.choice(["USD", "EUR", "GBP"]), rand_date(2000, 100), random.random() > 0.1,
        ))
    execute_values(cur,
        "INSERT INTO portfolios (portfolio_id,portfolio_name,desk,strategy,base_currency,inception_date,is_active) VALUES %s",
        portfolios)
    print(f"inserted {len(portfolios)} portfolios")

    # ---- counterparty_exposure ----
    # Use a small set of snapshot dates so "latest snapshot" queries are meaningful
    snapshot_dates = [date.today() - timedelta(days=d) for d in (0, 1, 30, 60, 90)]
    cp_region = {c[0]: c[3] for c in counterparties}
    exposures = []
    for _ in range(args.exposures):
        cid = random.choice(cp_ids)
        exposures.append((
            str(uuid.uuid4()), cid, random.choice(pf_ids),
            random.choice(ASSET_CLASSES),
            round(random.uniform(1_000_000, 500_000_000), 2),
            random.choice(CURRENCIES), random.choice(snapshot_dates),
            weighted_rating(), cp_region[cid], random.random() > 0.4,
        ))
    execute_values(cur,
        "INSERT INTO counterparty_exposure (exposure_id,counterparty_id,portfolio_id,asset_class,notional_amount,currency,exposure_date,risk_rating,region,is_collateralized) VALUES %s",
        exposures)
    print(f"inserted {len(exposures)} exposure records")

    # ---- trades ----
    trades = []
    for _ in range(args.trades):
        tdate = rand_date(720, 0)
        mdate = tdate + timedelta(days=random.randint(30, 3650))
        trades.append((
            str(uuid.uuid4()), random.choice(pf_ids), random.choice(cp_ids),
            tdate, mdate, random.choice(ASSET_CLASSES),
            round(random.uniform(1_000_000, 250_000_000), 2),
            random.choice(CURRENCIES),
            round(random.uniform(-5_000_000, 5_000_000), 2),
            random.choice(TRADE_STATUS),
        ))
    execute_values(cur,
        "INSERT INTO trades (trade_id,portfolio_id,counterparty_id,trade_date,maturity_date,asset_class,notional,currency,mark_to_market,status) VALUES %s",
        trades)
    print(f"inserted {len(trades)} trades")

    conn.commit()
    cur.close()
    conn.close()
    print("done — committed.")


if __name__ == "__main__":
    main()
