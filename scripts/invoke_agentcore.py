#!/usr/bin/env python3
"""Send questions to the Text-to-SQL agent running on Amazon Bedrock AgentCore Runtime.

Single question:
    python scripts/invoke_agentcore.py --runtime-arn <ARN> --prompt "What is our total exposure to APAC counterparties?"

Benchmark through the runtime (cold run, then warm run), same question set as scripts/benchmark.py:
    python scripts/invoke_agentcore.py --runtime-arn <ARN> --questions tests/fixtures/sample_questions.json --runs 2
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import uuid
from statistics import mean, median

import boto3
from botocore.config import Config

_ARN_RE = re.compile(r"^arn:aws(-[a-z]+)?:bedrock-agentcore:[a-z0-9-]+:\d{12}:runtime/[A-Za-z0-9_-]+$")


def invoke(client, arn: str, session_id: str, prompt: str) -> tuple[dict, float]:
    start = time.time()
    resp = client.invoke_agent_runtime(
        agentRuntimeArn=arn,
        runtimeSessionId=session_id,
        payload=json.dumps({"prompt": prompt}).encode(),
        qualifier="DEFAULT",
    )
    body = resp["response"].read()
    elapsed = time.time() - start
    try:
        data = json.loads(body)
    except json.JSONDecodeError:
        data = {"raw": body.decode(errors="replace")}
    return data, elapsed


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runtime-arn", required=True)
    ap.add_argument("--region")
    ap.add_argument("--prompt")
    ap.add_argument("--questions")
    ap.add_argument("--runs", type=int, default=2)
    args = ap.parse_args()
    if not _ARN_RE.match(args.runtime_arn):
        sys.exit("ERROR: --runtime-arn is not a valid AgentCore Runtime ARN")
    if not (args.prompt or args.questions):
        sys.exit("ERROR: provide --prompt or --questions")

    region = args.region or args.runtime_arn.split(":")[3]
    # Cold questions can take close to a minute, so allow a long read timeout.
    client = boto3.client("bedrock-agentcore", region_name=region,
                          config=Config(read_timeout=300, retries={"max_attempts": 2}))
    # Session IDs must be at least 33 characters.
    session_id = f"text-to-sql-test-{uuid.uuid4()}"

    if args.prompt:
        data, elapsed = invoke(client, args.runtime_arn, session_id, args.prompt)
        print(json.dumps(data, indent=2))
        print(f"\nRound trip: {elapsed:.2f} s  (agent reported {data.get('latency_ms')} ms)")
        return 0

    with open(args.questions, encoding="utf-8") as f:
        questions = json.load(f)["questions"]
    runs = []
    for run in range(1, args.runs + 1):
        label = "cold" if run == 1 else "warm"
        print(f"\n=== Run {run} ({label}) ===")
        rows = []
        for q in questions:
            try:
                data, elapsed = invoke(client, args.runtime_arn, session_id, q["question"])
                src = data.get("source", "?")
                ok = "error" not in data
                print(f"  {'OK ' if ok else 'ERR'} {elapsed:6.2f}s [{src:5}] agent={data.get('latency_ms')}ms | {q['question'][:55]}")
                rows.append({"ok": ok, "source": src, "round_trip_s": elapsed, "agent_ms": data.get("latency_ms")})
            except Exception as exc:  # noqa: BLE001 - report and continue the run
                print(f"  ERR {q['question'][:55]} -> {exc}")
                rows.append({"ok": False, "source": None, "round_trip_s": None, "agent_ms": None})
            time.sleep(0.5)
        runs.append(rows)

    print("\n=== Summary ===")
    for i, rows in enumerate(runs, 1):
        rt = [r["round_trip_s"] for r in rows if r["round_trip_s"] is not None]
        ag = [r["agent_ms"] for r in rows if r["agent_ms"] is not None]
        ok = sum(r["ok"] for r in rows)
        cache = sum(r["source"] == "cache" for r in rows)
        print(f"Run {i}: {ok}/{len(rows)} OK | from cache {cache}/{len(rows)} | "
              f"round trip mean {mean(rt):.2f}s median {median(rt):.2f}s | "
              f"agent mean {mean(ag):.0f} ms" if rt and ag else f"Run {i}: no successful calls")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
