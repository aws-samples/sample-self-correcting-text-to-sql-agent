# Table Metadata for Knowledge Base

This folder contains the metadata documents that get uploaded to S3 and ingested into the Bedrock Knowledge Base. The agent uses this metadata to understand your database schema when generating SQL.

## Structure

```
metadata/
├── schemas/          # One file per table — DDL + column descriptions
├── glossary/         # Business term definitions
└── examples/         # Example natural language → SQL pairs
```

## How to Add a New Table

1. Create a new markdown file in `schemas/` named after the table (e.g. `counterparty_exposure.md`)
2. Include:
   - Table DDL (CREATE TABLE statement)
   - Column descriptions with data types and business meaning
   - Important constraints and relationships (foreign keys)
   - Sample values for key filter columns
3. Run `./scripts/sync_metadata.sh <env>` to upload and trigger KB sync

## Schema File Template

```markdown
# Table: schema_name.table_name

## DDL
\```sql
CREATE TABLE schema_name.table_name (
    column1 DATATYPE COMMENT 'description',
    ...
);
\```

## Column Descriptions
| Column | Type | Description | Sample Values |
|--------|------|-------------|---------------|
| column1 | VARCHAR | ... | ... |

## Relationships
- Joins to `other_table` on `column1 = other_table.id`

## Common Query Patterns
- Filter by date: `WHERE order_date >= DATEADD('day', -30, CURRENT_DATE)`
- Aggregate by region: `GROUP BY region`
```

## Glossary Format

Business terms go in `glossary/business_glossary.md`. Map domain language to SQL:

```markdown
| Business Term | SQL Equivalent | Notes |
|---------------|---------------|-------|
| "exposure" | SUM(notional_amount) | Notional value of positions |
| "active counterparties" | COUNT(DISTINCT counterparty_id) WHERE is_active = TRUE | Active relationships |
```
