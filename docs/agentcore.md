# Running the agent on Amazon Bedrock AgentCore Runtime

This guide deploys the Text-to-SQL agent to Amazon Bedrock AgentCore Runtime in VPC mode, turns on AgentCore Observability, and tests it end to end. The agent code doesn't change: `src/runtime_app.py` wraps the same `answer_question()` function that the local CLI and `scripts/benchmark.py` call.

## What gets deployed

| Piece | Where it comes from |
|---|---|
| ECR repository, runtime security group, runtime execution role | CloudFormation stack (`EnableAgentCoreRuntime=true`, the default) |
| Container image (linux/arm64) | `Dockerfile.agentcore`, built and pushed by you |
| AgentCore Runtime in VPC mode | `scripts/deploy_agentcore.py` |
| Traces and metrics | AgentCore Observability (ADOT in the image plus CloudWatch Transaction Search) |

The runtime gets network interfaces in the stack's `SubnetIds`, so it can reach the MemoryDB cache and your database, which aren't publicly reachable.

## Before you start

- The stack's `SubnetIds` must be **private subnets** with a route to a NAT gateway, or VPC endpoints for Amazon ECR (`ecr.api`, `ecr.dkr`), Amazon S3 (gateway endpoint), CloudWatch Logs, Amazon Bedrock Runtime, Amazon Bedrock Agent Runtime, Secrets Manager, and X-Ray. AgentCore Runtime has no internet access in VPC mode unless your subnets provide it. Putting it in a public subnet does not give it internet access.
- The subnets must be in Availability Zones that AgentCore Runtime supports. Check a subnet's AZ ID with:
  ```bash
  aws ec2 describe-subnets --subnet-ids subnet-XXXX --query 'Subnets[0].AvailabilityZoneId'
  ```
  For us-east-1, use subnets in `use1-az1`, `use1-az2`, or `use1-az4`. See [Configure AgentCore Runtime for VPC](https://docs.aws.amazon.com/bedrock-agentcore/latest/devguide/agentcore-vpc.html) for other Regions.
- Docker with `buildx`, so you can build a linux/arm64 image.
- Your IAM identity needs permission to create AgentCore runtimes and pass the runtime role. The `BedrockAgentCoreFullAccess` managed policy covers this for testing.

## Step 1: Run the unit tests

```bash
pip install -r requirements.txt
pytest tests/unit -v
```

`tests/unit/test_runtime_app.py` checks that the entry point rejects empty prompts, passes the question to `answer_question()`, and builds the agent once per container.

## Step 2: Deploy or update the stack

```bash
python scripts/deploy.py --env dev --region us-east-1
```

Check that the AgentCore outputs exist:

```bash
aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs[?starts_with(OutputKey,'AgentRuntime') || OutputKey=='AgentImageRepositoryUri']" \
  --output table
```

## Step 3: Test the entry point locally

Run this from a host inside the VPC (the same EC2 instance you used for the benchmark), with `.env` filled in:

```bash
python -m src.runtime_app
```

In a second terminal:

```bash
curl -s http://localhost:8080/ping
curl -s -X POST http://localhost:8080/invocations -H "Content-Type: application/json" \
  -d '{"prompt": "What is our total exposure to APAC counterparties?"}'
```

Send the same question twice. The first response should show `"source": "agent"` and the second `"source": "cache"`.

## Step 4: Build and push the image

```bash
REGION=us-east-1
REPO_URI=$(aws cloudformation describe-stacks --stack-name text-to-sql-agent-dev \
  --query "Stacks[0].Outputs[?OutputKey=='AgentImageRepositoryUri'].OutputValue" --output text)

aws ecr get-login-password --region $REGION | docker login --username AWS --password-stdin ${REPO_URI%%/*}
docker buildx build --platform linux/arm64 -f Dockerfile.agentcore -t $REPO_URI:latest --push .
```

## Step 5: Turn on CloudWatch Transaction Search (once per account and Region)

In the CloudWatch console, choose **Application Signals (APM) > Transaction search > Enable Transaction Search**, and select the option to ingest spans as structured logs. Without this, AgentCore can't deliver traces.

## Step 6: Create the runtime

```bash
python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --region us-east-1
```

The script reads the stack outputs, creates the runtime in VPC mode with the agent's environment variables, and waits until it's `READY`. It prints the runtime ARN. To deploy a new image later, push it with a new tag and run the script again with `--image-tag <tag>`.

## Step 7: Test the deployed agent

One question:

```bash
python scripts/invoke_agentcore.py --runtime-arn <RUNTIME_ARN> \
  --prompt "What is our total exposure to APAC counterparties?"
```

The full question set, cold then warm:

```bash
python scripts/invoke_agentcore.py --runtime-arn <RUNTIME_ARN> \
  --questions tests/fixtures/sample_questions.json --runs 2
```

Run 1 should answer every question with `source` `agent`. Run 2 should answer them from the cache.

## Step 8: Check traces

Open the CloudWatch console, choose **GenAI Observability**, and select the agent. Open a trace for a cold question and a trace for a warm question. The warm trace should be short, with no Claude Sonnet call. Examples from our test are in [docs/images/agentcore_trace_cold_console.png](images/agentcore_trace_cold_console.png) and [docs/images/agentcore_trace_warm_console.png](images/agentcore_trace_warm_console.png).

Newer runtimes send spans to the runtime's own log group (`/aws/bedrock-agentcore/runtimes/<runtime-id>-DEFAULT`, `spans` stream) rather than the shared `aws/spans` log group. The console reads both.

## Cleanup

```bash
python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --region us-east-1 --delete
```

Then delete the stack. AgentCore can take up to 8 hours to remove the network interfaces it created. If the stack deletion fails on the runtime security group, wait and retry.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| Runtime stuck in `CREATING`, then `CREATE_FAILED` | Subnets are in an unsupported AZ, or the runtime can't pull the image from ECR (no NAT gateway or ECR/S3 endpoints) |
| Invocations time out | The runtime can't reach Bedrock, Secrets Manager, or the cache. Check the NAT gateway or VPC endpoints, and the cache security group rule from the runtime security group |
| `AccessDeniedException` on a Bedrock model | The model or inference profile isn't enabled in your account, or `BEDROCK_MODEL_ID` doesn't match the runtime role's permissions |
| Every warm question returns `source: agent` | The runtime can't reach MemoryDB, so cache errors are skipped. Check the runtime logs in `/aws/bedrock-agentcore/runtimes/` |
| No traces in GenAI Observability | Transaction Search isn't turned on, or the image wasn't started with `opentelemetry-instrument` |
| `ResourceNotFoundException: This Model is marked by provider as Legacy` | The SQL model is a Legacy model on Amazon Bedrock. Set `BEDROCK_MODEL_ID` to a current model (the default is `us.anthropic.claude-sonnet-4-6`) and redeploy the runtime |
| Answers for later questions pick up filters from earlier ones | You're running an older copy of `src/agent.py`. Current code clears the conversation before each question |
