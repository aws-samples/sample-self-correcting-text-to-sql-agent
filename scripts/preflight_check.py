"""
Pre-flight check — verifies every prerequisite before running the benchmark.

Run this FIRST. It fails fast with a clear message for each missing piece,
so you never discover a gap halfway through a benchmark run.

Usage:
    pip install -r requirements.txt
    python scripts/preflight_check.py
"""

import os
import sys

OK = "\033[92m[OK]\033[0m"
FAIL = "\033[91m[FAIL]\033[0m"
WARN = "\033[93m[WARN]\033[0m"

passed, failed = [], []


def check(label, ok, detail="", fatal=True):
    (passed if ok else failed).append((label, detail, fatal))
    tag = OK if ok else (FAIL if fatal else WARN)
    print(f"{tag} {label}" + (f" — {detail}" if detail else ""))
    return ok


print("=" * 60)
print("BENCHMARK PRE-FLIGHT CHECK")
print("=" * 60)

# 1. Python deps import
print("\n1. Python dependencies")
for mod, pkg in [("boto3", "boto3"), ("redis", "redis"), ("numpy", "numpy"),
                 ("psycopg2", "psycopg2-binary"), ("pydantic_settings", "pydantic-settings"),
                 ("structlog", "structlog"), ("strands", "strands-agents")]:
    try:
        __import__(mod)
        check(f"import {mod}", True)
    except ImportError:
        check(f"import {mod}", False, f"run: pip install {pkg}")

# 2. .env file exists and has required keys
print("\n2. Configuration (.env)")
env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
if check(".env exists", os.path.exists(env_path), "copy .env.example .env and fill it in"):
    from dotenv import dotenv_values
    cfg = dotenv_values(env_path)
    required = ["DATABASE_ENGINE", "AWS_REGION", "KNOWLEDGE_BASE_ID",
                "CACHE_ENDPOINT", "DB_SECRET_ARN", "BEDROCK_MODEL_ID", "EMBEDDING_MODEL_ID"]
    for k in required:
        v = cfg.get(k, "")
        check(f"  {k} set", bool(v and not v.startswith("<")), "empty or placeholder" if not v else "")
    # engine sanity
    eng = cfg.get("DATABASE_ENGINE", "")
    check("  DATABASE_ENGINE is a real engine", eng in
          ("snowflake", "redshift", "rds-postgresql", "rds-mysql"), f"got '{eng}'")

# 3. AWS credentials / identity
print("\n3. AWS access")
try:
    import boto3
    ident = boto3.client("sts").get_caller_identity()
    check("AWS credentials valid", True, f"account {ident['Account']}")
except Exception as e:
    check("AWS credentials valid", False, f"{type(e).__name__}: configure AWS credentials (e.g. aws sso login or aws configure)")

# 4. Secret is reachable and engine matches
print("\n4. Database secret")
try:
    from dotenv import dotenv_values
    cfg = dotenv_values(env_path)
    arn = cfg.get("DB_SECRET_ARN", "")
    region = cfg.get("AWS_REGION", "us-east-1")
    if arn and not arn.startswith("<"):
        import boto3, json
        sec = json.loads(boto3.client("secretsmanager", region_name=region)
                          .get_secret_value(SecretId=arn)["SecretString"])
        check("secret retrievable", True)
        check("  secret engine matches .env",
              sec.get("engine") == cfg.get("DATABASE_ENGINE"),
              f"secret={sec.get('engine')} env={cfg.get('DATABASE_ENGINE')}")
        check("  secret host is not placeholder",
              bool(sec.get("host")) and "your-account" not in sec.get("host", "")
              and "your-" not in sec.get("host", ""),
              f"host={sec.get('host')}")
    else:
        check("secret retrievable", False, "DB_SECRET_ARN not set", fatal=True)
except Exception as e:
    check("secret retrievable", False, f"{type(e).__name__}: {e}")

# 5. Database connectivity + tables exist
print("\n5. Database (risk-analytics schema)")
try:
    from src.config import Settings
    s = Settings()
    creds = s.get_db_credentials()
    if s.database_engine == "rds-postgresql":
        import psycopg2
        conn = psycopg2.connect(
            host=creds["host"], port=creds.get("port", 5432),
            dbname=creds["database"], user=creds["user"],
            password=creds.get("password", creds.get("db_access_key", "")),
            connect_timeout=10,
        )
        cur = conn.cursor()
        # Each check uses a fully static SQL string literal — no variables, no
        # interpolation, no user input. The table set is fixed and known at author
        # time, so we enumerate the queries as constants rather than building SQL
        # from a name at runtime. This is the safest possible form (nothing to inject).
        table_counts = (
            ("counterparties", "SELECT COUNT(*) FROM public.counterparties"),
            ("portfolios", "SELECT COUNT(*) FROM public.portfolios"),
            ("counterparty_exposure", "SELECT COUNT(*) FROM public.counterparty_exposure"),
            ("trades", "SELECT COUNT(*) FROM public.trades"),
        )
        for tbl, count_sql in table_counts:
            cur.execute(count_sql)
            n = cur.fetchone()[0]
            check(f"  table {tbl} has rows", n > 0, f"{n} rows")
        conn.close()
    else:
        check("DB connectivity", False,
              f"engine is {s.database_engine}; this check only covers rds-postgresql", fatal=False)
except Exception as e:
    check("DB connectivity", False, f"{type(e).__name__}: {e}")

# 6. Knowledge Base has the risk metadata ingested
print("\n6. Knowledge Base retrieval")
try:
    from dotenv import dotenv_values
    cfg = dotenv_values(env_path)
    kb_id = cfg.get("KNOWLEDGE_BASE_ID", "")
    region = cfg.get("AWS_REGION", "us-east-1")
    if kb_id and not kb_id.startswith("<"):
        import boto3
        r = boto3.client("bedrock-agent-runtime", region_name=region).retrieve(
            knowledgeBaseId=kb_id,
            retrievalQuery={"text": "counterparty exposure by region"},
            retrievalConfiguration={"vectorSearchConfiguration": {"numberOfResults": 3}},
        )
        hits = r.get("retrievalResults", [])
        joined = " ".join(h.get("content", {}).get("text", "") for h in hits).lower()
        check("KB returns results", len(hits) > 0, f"{len(hits)} chunks")
        check("  KB has risk metadata (not e-commerce)",
              "counterparty" in joined or "exposure" in joined,
              "re-sync metadata/ to the KB — it may still have e-commerce docs")
    else:
        check("KB configured", False, "KNOWLEDGE_BASE_ID not set")
except Exception as e:
    check("KB retrieval", False, f"{type(e).__name__}: {e}")

# 7. Bedrock model access
print("\n7. Bedrock model access")
try:
    from dotenv import dotenv_values
    cfg = dotenv_values(env_path)
    region = cfg.get("AWS_REGION", "us-east-1")
    import boto3
    boto3.client("bedrock", region_name=region).list_foundation_models()
    check("Bedrock reachable", True)
except Exception as e:
    check("Bedrock reachable", False, f"{type(e).__name__}: {e}")

# ---- summary ----
print("\n" + "=" * 60)
fatal_fails = [f for f in failed if f[2]]
if not fatal_fails:
    print(f"{OK} All critical checks passed — safe to run the benchmark:")
    print("    python scripts/benchmark.py --questions tests/fixtures/sample_questions.json --runs 2")
    sys.exit(0)
else:
    print(f"{FAIL} {len(fatal_fails)} blocking issue(s) — fix these before benchmarking:")
    for label, detail, _ in fatal_fails:
        print(f"    - {label}: {detail}")
    sys.exit(1)
