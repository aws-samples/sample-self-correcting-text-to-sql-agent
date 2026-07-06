# Supported Databases

The agent supports multiple SQL engines via a pluggable connector architecture.

## Engine Comparison

| Feature | Snowflake | Redshift | RDS PostgreSQL | RDS MySQL |
|---------|-----------|----------|----------------|-----------|
| Parameter value | `snowflake` | `redshift` | `rds-postgresql` | `rds-mysql` |
| Connector library | snowflake-connector-python | redshift_connector | psycopg2 | pymysql |
| Default port | 443 | 5439 | 5432 | 3306 |
| Auth method | User/pass + role | User/pass or IAM | User/pass or IAM | User/pass |
| Network | Internet or PrivateLink | VPC | VPC | VPC |
| JSON support | VARIANT + FLATTEN | SUPER type | JSONB | JSON functions |
| Case sensitivity | Case-insensitive (default) | Case-insensitive | Case-sensitive | Case-insensitive |

## Snowflake-Specific Notes

- Uses ILIKE for case-insensitive matching (not LIKE)
- FLATTEN() for semi-structured/JSON data
- DATE_TRUNC and DATEADD for date operations
- Warehouse must be specified (paused warehouses auto-resume)
- Role-based access control — use a read-only role

## Redshift-Specific Notes

- PostgreSQL-compatible syntax (mostly)
- Uses DISTKEY/SORTKEY for performance — agent should be aware of sort keys for WHERE clauses
- COPY and UNLOAD not supported (read-only agent)
- APPROXIMATE COUNT(DISTINCT ...) for large tables
- No support for recursive CTEs

## RDS PostgreSQL Notes

- Full PostgreSQL syntax support (CTEs, window functions, LATERAL joins)
- Use `::type` for casting
- JSONB operators: `->`, `->>`, `@>`
- `ILIKE` for case-insensitive matching

## RDS MySQL Notes

- Use backticks for reserved words: `` `order` ``
- LIMIT instead of FETCH FIRST
- DATE_FORMAT for date formatting
- No FULL OUTER JOIN (use UNION of LEFT + RIGHT)
- JSON_EXTRACT for JSON columns

## Switching Engines

To switch the database engine:

1. Update the CloudFormation parameter:
   ```bash
   aws cloudformation deploy ... --parameter-overrides DatabaseEngine=redshift ...
   ```

2. Update Secrets Manager with the new connection credentials:
   ```bash
   aws secretsmanager update-secret --secret-id text-to-sql-agent/database-connection ...
   ```

3. Update metadata documents if they contain engine-specific SQL in examples

4. Re-warm the cache (different engines produce different SQL):
   ```bash
   python scripts/warm_cache.py
   ```
