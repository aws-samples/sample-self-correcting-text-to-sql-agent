# Observability & Monitoring

## AgentCore Observability

The agent uses Amazon Bedrock AgentCore Observability for end-to-end tracing.

### What's Traced

Every agent invocation produces a trace with:
- User question (input)
- Cache lookup result (hit/miss, similarity score)
- Knowledge Base retrieval (documents retrieved, relevance scores)
- LLM invocations (input/output tokens, latency, model ID)
- SQL generated (each attempt)
- Execution result or error
- Correction attempts (if any)
- Final response

### Viewing Traces

1. Navigate to **Bedrock Console → AgentCore → Observability**
2. Select your agent
3. View individual traces or aggregate dashboards

### CloudWatch Metrics

Key metrics published to CloudWatch:

| Metric | Namespace | Description |
|--------|-----------|-------------|
| CacheHitRate | Custom/TextToSQL | % of queries served from cache |
| QueryLatency | Custom/TextToSQL | End-to-end response time (p50, p95, p99) |
| SQLAccuracy | Custom/TextToSQL | % of queries that succeed without correction |
| CorrectionAttempts | Custom/TextToSQL | Avg corrections per failed query |
| TokenUsage | Custom/TextToSQL | Input + output tokens per invocation |
| ErrorRate | Custom/TextToSQL | % of queries that fail after all retries |

### Log Groups

| Log Group | Content |
|-----------|---------|
| `/aws/text-to-sql-agent/agent-traces` | Full execution traces |
| `/aws/text-to-sql-agent/cache-events` | Cache hit/miss events |
| `/aws/text-to-sql-agent/sql-errors` | Failed SQL + error messages |

### Alarms (Recommended)

```yaml
# Cache hit rate drops below 50% (indicates cache invalidation or new query patterns)
CacheHitRateAlarm:
  Threshold: 50
  ComparisonOperator: LessThanThreshold
  Period: 300

# Error rate exceeds 10%
ErrorRateAlarm:
  Threshold: 10
  ComparisonOperator: GreaterThanThreshold
  Period: 300

# P95 latency exceeds 15 seconds
LatencyAlarm:
  Threshold: 15000
  Statistic: p95
  Period: 60
```

## Compliance & Audit

For regulated environments (financial services, healthcare):

- Every LLM invocation is logged with full input/output (model invocation logging)
- Agent identity is verifiable via AgentCore Identity
- Read-only database access is enforced at the connector level
- All traces are retained for 90 days (configurable in CloudFormation)
- Traces can be exported to S3 for long-term archival
