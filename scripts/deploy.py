#!/usr/bin/env python3
"""Cross-platform CloudFormation deploy helper (works on macOS, Linux, Windows).

Reads a parameter file in the CloudFormation
``{"Parameters": [{"ParameterKey": ..., "ParameterValue": ...}]}`` shape and
deploys the stack via the AWS SDK for Python (boto3) using a change set --
create-or-update, execute, and wait. Using boto3 directly avoids shelling out
to the AWS CLI (no ``aws`` binary dependency, no external process), and sidesteps the
``--parameter-overrides file://`` pitfall (that CLI syntax only works with
``create-stack``/``update-stack``, not ``deploy``).

Usage:
    python scripts/deploy.py --env dev
    python scripts/deploy.py --env dev --profile myprofile --region us-east-1
    python scripts/deploy.py --params infra/parameters/dev.json --stack-name my-stack

Requires: Python 3.8+ and boto3 (pip install boto3).
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = REPO_ROOT / "infra" / "template.yaml"

# Strict patterns for the only externally-supplied values used in the request.
# These are defense-in-depth so a malformed flag fails fast with a clear message.
_STACK_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,127}$")   # CloudFormation stack-name rules
_PROFILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")


def _require(pattern: "re.Pattern[str]", value: str, label: str) -> str:
    if not pattern.match(value):
        sys.exit(f"ERROR: invalid {label!r}: {value!r}")
    return value


def load_parameters(params_path: Path) -> list[dict]:
    """Return CloudFormation params as [{'ParameterKey':..., 'ParameterValue':...}, ...]."""
    try:
        data = json.loads(params_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"ERROR: parameter file not found: {params_path}")
    except json.JSONDecodeError as exc:
        sys.exit(f"ERROR: {params_path} is not valid JSON: {exc}")

    params = data.get("Parameters")
    if not isinstance(params, list):
        sys.exit(f"ERROR: {params_path} must contain a top-level 'Parameters' list.")

    parameters: list[dict] = []
    placeholders: list[str] = []
    for item in params:
        key = item.get("ParameterKey")
        value = item.get("ParameterValue")
        if key is None or value is None:
            sys.exit(f"ERROR: each entry needs ParameterKey and ParameterValue: {item}")
        parameters.append({"ParameterKey": str(key), "ParameterValue": str(value)})
        if "REPLACE_ME" in str(value):
            placeholders.append(str(key))

    if placeholders:
        print(
            "WARNING: these parameters still contain placeholder values and will "
            "likely fail:\n  " + ", ".join(placeholders),
            file=sys.stderr,
        )
    return parameters


def _stack_exists(cfn, stack_name: str) -> bool:
    """True if the stack exists in a non-REVIEW state (mirrors `deploy` behavior)."""
    try:
        resp = cfn.describe_stacks(StackName=stack_name)
    except ClientError as exc:
        if "does not exist" in str(exc):
            return False
        raise
    statuses = {s["StackStatus"] for s in resp.get("Stacks", [])}
    # A stack left in REVIEW_IN_PROGRESS (from a create change set never executed)
    # must be treated as not-yet-created, exactly as `aws cloudformation deploy` does.
    return statuses != {"REVIEW_IN_PROGRESS"} and bool(statuses)


def deploy(cfn, stack_name: str, template_body: str, parameters: list[dict]) -> int:
    """Create-or-update via a change set, execute it, and wait. Returns an exit code."""
    exists = _stack_exists(cfn, stack_name)
    change_set_type = "UPDATE" if exists else "CREATE"
    change_set_name = f"{stack_name}-cs-{int(time.time())}"

    cfn.create_change_set(
        StackName=stack_name,
        TemplateBody=template_body,
        Parameters=parameters,
        Capabilities=["CAPABILITY_NAMED_IAM"],
        ChangeSetType=change_set_type,
        ChangeSetName=change_set_name,
    )

    # Wait for the change set to be created; tolerate the "no changes" case
    # the same way `aws cloudformation deploy --no-fail-on-empty-changeset` does.
    waiter = cfn.get_waiter("change_set_create_complete")
    try:
        waiter.wait(
            ChangeSetName=change_set_name,
            StackName=stack_name,
            WaiterConfig={"Delay": 5, "MaxAttempts": 120},
        )
    except Exception:
        desc = cfn.describe_change_set(ChangeSetName=change_set_name, StackName=stack_name)
        reason = desc.get("StatusReason", "")
        if "didn't contain changes" in reason or "No updates are to be performed" in reason:
            print("No changes to deploy (empty change set). Nothing to do.")
            cfn.delete_change_set(ChangeSetName=change_set_name, StackName=stack_name)
            if not exists:
                # A CREATE that produced no changes leaves an empty REVIEW stack; clean it up.
                try:
                    cfn.delete_stack(StackName=stack_name)
                except ClientError:
                    pass
            return 0
        print(f"ERROR: change set failed to create: {reason}", file=sys.stderr)
        return 1

    cfn.execute_change_set(ChangeSetName=change_set_name, StackName=stack_name)

    print(f"Executing change set ({change_set_type}); waiting for completion...")
    complete_waiter = cfn.get_waiter(
        "stack_update_complete" if exists else "stack_create_complete"
    )
    try:
        complete_waiter.wait(
            StackName=stack_name, WaiterConfig={"Delay": 15, "MaxAttempts": 240}
        )
    except Exception as exc:
        print(f"ERROR: stack {change_set_type} did not complete cleanly: {exc}", file=sys.stderr)
        return 1

    print(f"Stack '{stack_name}' {change_set_type} complete.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy the Text-to-SQL Agent stack.")
    parser.add_argument(
        "--env",
        choices=["dev", "staging", "prod"],
        help="Environment; selects infra/parameters/<env>.json and the stack name.",
    )
    parser.add_argument("--params", help="Explicit path to a parameter JSON file.")
    parser.add_argument("--stack-name", help="Override the stack name.")
    parser.add_argument("--profile", help="AWS profile.")
    parser.add_argument("--region", help="AWS region.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the planned deploy instead of executing it.",
    )
    args = parser.parse_args()

    if not args.env and not args.params:
        parser.error("provide --env, or --params with --stack-name")

    params_path = (
        Path(args.params)
        if args.params
        else REPO_ROOT / "infra" / "parameters" / f"{args.env}.json"
    )
    if not params_path.is_absolute():
        params_path = (REPO_ROOT / params_path).resolve()

    stack_name = args.stack_name or (f"text-to-sql-agent-{args.env}" if args.env else None)
    if not stack_name:
        parser.error("--stack-name is required when using --params without --env")
    _require(_STACK_RE, stack_name, "stack name")

    profile = _require(_PROFILE_RE, args.profile, "profile") if args.profile else None
    region = _require(_REGION_RE, args.region, "region") if args.region else None

    parameters = load_parameters(params_path)
    template_body = TEMPLATE.read_text(encoding="utf-8")

    print(f"Deploying stack '{stack_name}' from {params_path.name}")
    if args.dry_run:
        print(f"  region:  {region or '(default from environment/profile)'}")
        print(f"  profile: {profile or '(default)'}")
        print(f"  template: {TEMPLATE}")
        print("  parameters:")
        for p in parameters:
            print(f"    {p['ParameterKey']}={p['ParameterValue']}")
        return 0

    session = boto3.Session(profile_name=profile, region_name=region)
    cfn = session.client("cloudformation")
    return deploy(cfn, stack_name, template_body, parameters)


if __name__ == "__main__":
    raise SystemExit(main())
