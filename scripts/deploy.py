#!/usr/bin/env python3
"""Cross-platform CloudFormation deploy helper (works on macOS, Linux, Windows).

Reads a parameter file in the CloudFormation
``{"Parameters": [{"ParameterKey": ..., "ParameterValue": ...}]}`` shape and
converts it to the ``Key=Value`` overrides that ``aws cloudformation deploy``
expects, then runs the deploy. This avoids the ``jq``/``make`` dependency and
the ``--parameter-overrides file://`` pitfall (that syntax only works with
``create-stack``/``update-stack``, not ``deploy``).

Usage:
    python scripts/deploy.py --env dev
    python scripts/deploy.py --env dev --profile myprofile --region us-east-1
    python scripts/deploy.py --params infra/parameters/dev.json --stack-name my-stack

Requires: Python 3.8+ and the AWS CLI v2 on PATH.
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
TEMPLATE = REPO_ROOT / "infra" / "template.yaml"

# Strict patterns for the only externally-supplied values that reach the AWS CLI.
# The command is invoked as an argv list (never a shell string), so there is no
# shell to inject into; these validators are defense-in-depth so a malformed
# flag fails fast with a clear message rather than reaching the subprocess.
_STACK_RE = re.compile(r"^[A-Za-z][A-Za-z0-9-]{0,127}$")   # CloudFormation stack-name rules
_PROFILE_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")
_REGION_RE = re.compile(r"^[a-z]{2}-[a-z]+-\d$")
_OVERRIDE_RE = re.compile(r"^[A-Za-z0-9]+=[\w./:,-]*$")     # Key=Value, no shell metachars

def _require(pattern: re.Pattern, value: str, label: str) -> str:
    if not pattern.match(value):
        sys.exit(f"ERROR: invalid {label!r}: {value!r}")
    return value


def load_overrides(params_path: Path) -> list[str]:
    """Return CloudFormation params as ['Key=Value', ...] for --parameter-overrides."""
    try:
        data = json.loads(params_path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        sys.exit(f"ERROR: parameter file not found: {params_path}")
    except json.JSONDecodeError as exc:
        sys.exit(f"ERROR: {params_path} is not valid JSON: {exc}")

    params = data.get("Parameters")
    if not isinstance(params, list):
        sys.exit(f"ERROR: {params_path} must contain a top-level 'Parameters' list.")

    overrides: list[str] = []
    placeholders: list[str] = []
    for item in params:
        key = item.get("ParameterKey")
        value = item.get("ParameterValue")
        if key is None or value is None:
            sys.exit(f"ERROR: each entry needs ParameterKey and ParameterValue: {item}")
        overrides.append(f"{key}={value}")
        if "REPLACE_ME" in str(value):
            placeholders.append(key)

    if placeholders:
        print(
            "WARNING: these parameters still contain placeholder values and will "
            "likely fail:\n  " + ", ".join(placeholders),
            file=sys.stderr,
        )
    return overrides


def main() -> int:
    parser = argparse.ArgumentParser(description="Deploy the Text-to-SQL Agent stack.")
    parser.add_argument(
        "--env",
        choices=["dev", "staging", "prod"],
        help="Environment; selects infra/parameters/<env>.json and the stack name.",
    )
    parser.add_argument("--params", help="Explicit path to a parameter JSON file.")
    parser.add_argument("--stack-name", help="Override the stack name.")
    parser.add_argument("--profile", help="AWS CLI profile.")
    parser.add_argument("--region", help="AWS region.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the aws command instead of running it.",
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

    if not shutil.which("aws"):
        sys.exit("ERROR: the AWS CLI ('aws') was not found on PATH. Install AWS CLI v2.")

    overrides = load_overrides(params_path)
    for ov in overrides:
        _require(_OVERRIDE_RE, ov, "parameter override")

    cmd = [
        "aws", "cloudformation", "deploy",
        "--template-file", str(TEMPLATE),
        "--stack-name", stack_name,
        "--parameter-overrides", *overrides,
        "--capabilities", "CAPABILITY_NAMED_IAM",
        "--no-fail-on-empty-changeset",
    ]
    if args.profile:
        cmd += ["--profile", _require(_PROFILE_RE, args.profile, "profile")]
    if args.region:
        cmd += ["--region", _require(_REGION_RE, args.region, "region")]

    print(f"Deploying stack '{stack_name}' from {params_path.name}")
    if args.dry_run:
        # Shell-agnostic preview of the command.
        print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
        return 0

    # argv list + shell=False: no shell interpretation, and every externally-
    # supplied token above was validated against a strict allowlist pattern.
    return subprocess.run(cmd, shell=False).returncode  # noqa: S603


if __name__ == "__main__":
    raise SystemExit(main())
