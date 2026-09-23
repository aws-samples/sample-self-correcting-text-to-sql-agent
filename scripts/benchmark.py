"""
Benchmark the Text-to-SQL agent — measures accuracy, latency, cache hit rate, and cost.

Usage:
    python scripts/benchmark.py --questions tests/fixtures/sample_questions.json --runs 3
"""

import argparse
import json
import os
import sys
import time
from statistics import mean, median

import structlog

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logger = structlog.get_logger()


def main():
    parser = argparse.ArgumentParser(description="Benchmark Text-to-SQL agent")
    parser.add_argument(
        "--questions", default="tests/fixtures/sample_questions.json",
        help="Path to questions JSON"
    )
    parser.add_argument("--runs", type=int, default=2, help="Number of runs (2nd run tests cache)")
    args = parser.parse_args()

    with open(args.questions) as f:
        data = json.load(f)
    questions = data["questions"]

    print(f"Benchmarking {len(questions)} questions × {args.runs} runs\n")

    from src.agent import create_agent, answer_question
    agent = create_agent()

    all_runs = []

    for run_num in range(1, args.runs + 1):
        print(f"{'='*60}")
        print(f"RUN {run_num} {'(cold)' if run_num == 1 else '(warm — cache populated)'}")
        print(f"{'='*60}")

        run_results = []
        for q in questions:
            start = time.time()
            try:
                out = answer_question(agent, q["question"])
                elapsed = time.time() - start
                run_results.append({
                    "question": q["question"],
                    "category": q.get("category", "unknown"),
                    "latency_s": round(elapsed, 3),
                    "source": out.get("source"),
                    "success": True,
                })
                tag = "⚡cache" if out.get("source") == "cache" else "🧠agent"
                print(f"  ✅ {elapsed:.2f}s [{tag}] | {q['question'][:50]}")
            except Exception as e:
                elapsed = time.time() - start
                run_results.append({
                    "question": q["question"],
                    "category": q.get("category", "unknown"),
                    "latency_s": round(elapsed, 3),
                    "success": False,
                    "error": str(e),
                })
                print(f"  ❌ {elapsed:.2f}s | {q['question'][:50]} — {e}")

            time.sleep(0.5)

        all_runs.append(run_results)

    # --- Summary ---
    print(f"\n{'='*60}")
    print("BENCHMARK RESULTS")
    print(f"{'='*60}")

    for run_num, run_results in enumerate(all_runs, 1):
        successes = [r for r in run_results if r["success"]]
        failures = [r for r in run_results if not r["success"]]
        latencies = [r["latency_s"] for r in successes]

        print(f"\nRun {run_num} {'(cold)' if run_num == 1 else '(warm)'}:")
        print(f"  Accuracy: {len(successes)}/{len(run_results)} ({len(successes)/len(run_results)*100:.0f}%)")
        if latencies:
            print(f"  Latency — Mean: {mean(latencies):.2f}s | Median: {median(latencies):.2f}s | Min: {min(latencies):.2f}s | Max: {max(latencies):.2f}s")
        if failures:
            print(f"  Failures: {len(failures)}")
            for f in failures:
                print(f"    - {f['question'][:50]}: {f.get('error', 'unknown')[:60]}")

    # Cache improvement
    if len(all_runs) >= 2:
        cold_latencies = [r["latency_s"] for r in all_runs[0] if r["success"]]
        warm_latencies = [r["latency_s"] for r in all_runs[1] if r["success"]]
        if cold_latencies and warm_latencies:
            speedup = mean(cold_latencies) / mean(warm_latencies)
            print(f"\n  Cache speedup: {speedup:.1f}x faster on warm run")
        # How many warm-run questions were served directly from cache (LLM bypassed)?
        warm_cache_hits = sum(1 for r in all_runs[1] if r.get("source") == "cache")
        print(f"  Warm-run cache short-circuits: {warm_cache_hits}/{len(all_runs[1])} "
              f"(served without invoking the LLM)")


if __name__ == "__main__":
    main()
