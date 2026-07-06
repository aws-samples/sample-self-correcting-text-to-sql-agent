"""
Pre-populate the semantic cache with common queries.

Runs a set of frequently asked questions through the agent and caches
the results, ensuring fast responses from day one.

Usage:
    python scripts/warm_cache.py --env dev --questions tests/fixtures/sample_questions.json
"""

import argparse
import json
import os
import sys
import time

import boto3
import structlog

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.agent import create_agent
from src.config import Settings

logger = structlog.get_logger()


def main():
    parser = argparse.ArgumentParser(description="Warm the semantic cache with common queries")
    parser.add_argument(
        "--questions",
        default="tests/fixtures/sample_questions.json",
        help="Path to JSON file with questions",
    )
    parser.add_argument("--dry-run", action="store_true", help="Print questions without executing")
    args = parser.parse_args()

    # Load questions
    with open(args.questions) as f:
        data = json.load(f)

    questions = [q["question"] for q in data["questions"]]
    logger.info("warming_cache", total_questions=len(questions))

    if args.dry_run:
        for q in questions:
            print(f"  [DRY RUN] {q}")
        return

    # Create agent and run each question
    agent = create_agent()
    results = {"success": 0, "failed": 0, "questions": []}

    for i, question in enumerate(questions, 1):
        logger.info("processing", index=i, total=len(questions), question=question[:60])
        try:
            start = time.time()
            result = agent(question)
            elapsed = time.time() - start
            results["success"] += 1
            results["questions"].append({
                "question": question,
                "status": "success",
                "latency_s": round(elapsed, 2),
            })
            logger.info("success", latency=f"{elapsed:.2f}s")
        except Exception as e:
            results["failed"] += 1
            results["questions"].append({
                "question": question,
                "status": "failed",
                "error": str(e),
            })
            logger.error("failed", error=str(e))

        # Small delay to avoid throttling
        time.sleep(1)

    # Summary
    print(f"\n{'='*60}")
    print(f"Cache Warming Complete")
    print(f"  Success: {results['success']}/{len(questions)}")
    print(f"  Failed:  {results['failed']}/{len(questions)}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
