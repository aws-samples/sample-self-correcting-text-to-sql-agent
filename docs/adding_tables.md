# Adding New Tables

How to onboard new tables to the Text-to-SQL agent's Knowledge Base.

## Steps

### 1. Create a metadata file

Create `metadata/schemas/<table_name>.md` following the template in `metadata/README.md`:

```markdown
# Table: schema_name.table_name

## DDL
(CREATE TABLE statement)

## Column Descriptions
(table with column, type, description, sample values)

## Relationships
(foreign keys and join patterns)

## Common Query Patterns
(frequently used filters and aggregations)
```

### 2. Update the business glossary (if needed)

If the new table introduces business terms that analysts use, add them to:
`metadata/glossary/business_glossary.md`

### 3. Add example queries (recommended)

Add 2-3 example NL→SQL pairs to `metadata/examples/sample_queries.md` that reference the new table.

### 4. Sync to the Knowledge Base

```bash
./scripts/sync_metadata.sh <env>
```

This uploads to S3 and triggers a Bedrock KB ingestion job.

### 5. Verify retrieval

Test that the agent can find the new table metadata:

```python
from src.agent import create_agent
agent = create_agent()
result = agent("Describe the <new_table> table")
```

### 6. Warm the cache (optional)

Add common questions about the new table to `tests/fixtures/sample_questions.json` and run:

```bash
python scripts/warm_cache.py
```

## Tips

- **Be specific in column descriptions** — "Customer's geographic region" is better than "region"
- **Include sample filter values** — the agent needs to know that `status` can be `'completed'`, `'pending'`, etc.
- **Document joins explicitly** — the agent can't infer FK relationships from the DDL alone
- **Add SQL dialect notes** — if a column requires engine-specific syntax (e.g., Snowflake FLATTEN for JSON)
