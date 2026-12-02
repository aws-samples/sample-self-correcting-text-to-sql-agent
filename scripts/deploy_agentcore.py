#!/usr/bin/env python3
"""Create or update the Amazon Bedrock AgentCore Runtime for the Text-to-SQL agent.

Run this after:
  1. the CloudFormation stack is deployed (scripts/deploy.py), and
  2. the container image is pushed to the stack's ECR repository
     (see docs/agentcore.md).

The script reads the stack outputs (ECR repository, runtime role, security group,
subnets, knowledge base, cache endpoint, secret), creates the runtime in VPC mode
(or updates it if it already exists), and waits until it is READY.

Usage:
    python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --region us-east-1
    python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --image-tag v2
    python scripts/deploy_agentcore.py --stack-name text-to-sql-agent-dev --delete
"""
from __future__ import annotations

import argparse
import re
import sys
import time

import boto3
from botocore.exceptions import ClientError

_STACK_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,127}$")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
_TAG_RE = re.compile(r"^[A-Za-z0-9_.-]{1,128}$")
_PROFILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")

DEFAULT_SQL_MODEL = "us.anthropic.claude-sonnet-4-6"


def _require(pattern: "re.Pattern[str]", value: str, label: str) -> str:
    if not pattern.match(value):
        sys.exit(f"ERROR: invalid {label!r}: {value!r}")
    return value


def stack_outputs(cfn, stack_name: str) -> dict:
    stacks = cfn.describe_stacks(StackName=stack_name)["Stacks"]
    return {o["OutputKey"]: o["OutputValue"] for o in stacks[0].get("Outputs", [])}


def find_runtime(ctl, name: str) -> dict | None:
    token = None
    while True:
        kwargs = {"maxResults": 100}
        if token:
            kwargs["nextToken"] = token
        resp = ctl.list_agent_runtimes(**kwargs)
        for rt in resp.get("agentRuntimes", []):
            if rt.get("agentRuntimeName") == name:
                return rt
        token = resp.get("nextToken")
        if not token:
            return None


def wait_ready(ctl, runtime_id: str, timeout_s: int = 900) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        rt = ctl.get_agent_runtime(agentRuntimeId=runtime_id)
        status = rt.get("status")
        print(f"  status: {status}")
        if status == "READY":
            return rt
        if status in ("CREATE_FAILED", "UPDATE_FAILED"):
            sys.exit(f"ERROR: runtime is {status}: {rt.get('failureReason', 'see the AgentCore console')}")
        time.sleep(15)
    sys.exit("ERROR: timed out waiting for the runtime to become READY")


def main() -> int:
    ap = argparse.ArgumentParser(description="Deploy the agent to Amazon Bedrock AgentCore Runtime.")
    ap.add_argument("--stack-name", required=True)
    ap.add_argument("--region")
    ap.add_argument("--profile")
    ap.add_argument("--image-tag", default="latest")
    ap.add_argument("--sql-model-id", default=DEFAULT_SQL_MODEL)
    ap.add_argument("--delete", action="store_true", help="Delete the runtime instead of creating it.")
    args = ap.parse_args()

    _require(_STACK_RE, args.stack_name, "stack name")
    _require(_TAG_RE, args.image_tag, "image tag")
    region = _require(_REGION_RE, args.region, "region") if args.region else None
    profile = _require(_PROFILE_RE, args.profile, "profile") if args.profile else None

    session = boto3.Session(profile_name=profile, region_name=region)
    cfn = session.client("cloudformation")
    ctl = session.client("bedrock-agentcore-control")
    region = session.region_name

    out = stack_outputs(cfn, args.stack_name)
    needed = ["AgentImageRepositoryUri", "AgentRuntimeRoleArn", "AgentRuntimeSecurityGroupId",
              "AgentRuntimeSubnetIds", "AgentRuntimeName", "KnowledgeBaseId",
              "SemanticCacheEndpoint", "DatabaseSecretArn", "DatabaseEngineOutput"]
    missing = [k for k in needed if k not in out]
    if missing:
        sys.exit(f"ERROR: stack outputs missing {missing}. Deploy the stack with EnableAgentCoreRuntime=true.")

    name = out["AgentRuntimeName"]
    existing = find_runtime(ctl, name)

    if args.delete:
        if not existing:
            print(f"No runtime named {name}; nothing to delete.")
            return 0
        ctl.delete_agent_runtime(agentRuntimeId=existing["agentRuntimeId"])
        print(f"Deleting runtime {name} ({existing['agentRuntimeId']}). Network interfaces can take up to 8 hours to be removed.")
        return 0

    spec = {
        "agentRuntimeArtifact": {
            "containerConfiguration": {"containerUri": f"{out['AgentImageRepositoryUri']}:{args.image_tag}"}
        },
        "roleArn": out["AgentRuntimeRoleArn"],
        "networkConfiguration": {
            "networkMode": "VPC",
            "networkModeConfig": {
                "subnets": out["AgentRuntimeSubnetIds"].split(","),
                "securityGroups": [out["AgentRuntimeSecurityGroupId"]],
            },
        },
        "protocolConfiguration": {"serverProtocol": "HTTP"},
        "environmentVariables": {
            "AWS_REGION": region,
            "DATABASE_ENGINE": out["DatabaseEngineOutput"],
            "DB_SECRET_ARN": out["DatabaseSecretArn"],
            "KNOWLEDGE_BASE_ID": out["KnowledgeBaseId"],
            "CACHE_ENDPOINT": out["SemanticCacheEndpoint"],
            "CACHE_PORT": "6379",
            "BEDROCK_MODEL_ID": args.sql_model_id,
            "OTEL_SERVICE_NAME": name,
        },
    }

    try:
        if existing:
            print(f"Updating runtime {name} ({existing['agentRuntimeId']}) with image tag {args.image_tag} ...")
            ctl.update_agent_runtime(agentRuntimeId=existing["agentRuntimeId"], **spec)
            runtime_id = existing["agentRuntimeId"]
        else:
            print(f"Creating runtime {name} in VPC mode ...")
            resp = ctl.create_agent_runtime(agentRuntimeName=name, **spec)
            runtime_id = resp["agentRuntimeId"]
    except ClientError as exc:
        sys.exit(f"ERROR: {exc}")

    rt = wait_ready(ctl, runtime_id)
    print("\nRuntime is READY.")
    print(f"  Runtime ARN: {rt['agentRuntimeArn']}")
    print("\nNext: python scripts/invoke_agentcore.py --runtime-arn <Runtime ARN> --prompt \"...\"")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
