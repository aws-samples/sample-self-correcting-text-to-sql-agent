"""
Measure a TWO-STAGE semantic cache on the labeled paraphrase eval set.

Stage 1 (recall): embed the probe (Titan V2, with light normalization) and
retrieve the nearest cached base by cosine similarity. Keep candidates whose
similarity >= RETRIEVE_THRESHOLD (default 0.85) — a deliberately loose net.

Stage 2 (precision): for a retrieved candidate, ask a cheap LLM (Claude Haiku)
a single yes/no question — do the probe and the candidate base ask for the same
thing, such that the same SQL answer applies? Only count a hit when the LLM says
yes. This is the guard that embeddings cannot provide: distinguishing
"active" from "inactive", "top" from "bottom", "next 90 days" from "last 90 days".

Reports, over the eval set:
  - hit_rate            = paraphrases correctly served (retrieved AND llm-confirmed to own group)
  - false_positive_rate = distractors wrongly served (retrieved AND llm-confirmed)
  - stage2_calls        = how many Haiku verifications were made (cost proxy)
  - mean_verify_latency = average Haiku round-trip seconds

Requires Bedrock access (in-VPC host). Uses Titan for embeddings and Claude
Haiku for verification. Prints a comparison against the single-threshold baseline.

Usage:
    export PYTHONPATH=$(pwd)
    python scripts/two_stage_sweep.py --eval benchmark/paraphrase_eval_set.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time

import boto3
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import Settings

RETRIEVE_THRESHOLD = 0.70
# A small, cheap model is enough for the yes/no verification step. Uses the
# current Claude Haiku via its cross-region inference profile; adjust the ID to
# whatever Haiku version your account has Bedrock access to.
HAIKU_MODEL_ID = "us.anthropic.claude-haiku-4-5-20251001-v1:0"
FILLER = re.compile(r"^\s*(show me|show|what(?:'s| is| are)|list|give me|tell me|can you (?:show|tell me|list)|how much|how many|which|who are)\s+", re.I)


def cosine(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def normalize(text: str) -> str:
    t = text.strip().lower()
    t = FILLER.sub("", t)
    return t.rstrip("?.! ")


def embed_titan(client, model_id, text):
    body = json.dumps({"inputText": normalize(text)})
    r = client.invoke_model(modelId=model_id, contentType="application/json",
                            accept="application/json", body=body)
    return np.array(json.loads(r["body"].read())["embedding"], dtype=np.float32)


def llm_verify(client, q1: str, q2: str) -> bool:
    """Ask Haiku whether two questions want the same answer. Returns True/False."""
    prompt = (
        "You are a cache-match verifier for a Text-to-SQL system. Two natural-language "
        "questions match ONLY IF the exact same SQL query and answer would satisfy both. "
        "Pay close attention to words that flip meaning: active vs inactive, top vs bottom, "
        "next vs last, collateralized vs uncollateralized, investment-grade vs sub-investment-grade, "
        "counts vs sums, and different groupings (by region vs by asset class). "
        f"Question A: {q1}\nQuestion B: {q2}\n"
        "Do A and B ask for the same thing such that one cached answer serves both? "
        "Reply with exactly one word: YES or NO."
    )
    body = json.dumps({
        "anthropic_version": "bedrock-2023-05-31",
        "max_tokens": 5,
        "messages": [{"role": "user", "content": prompt}],
    })
    r = client.invoke_model(modelId=HAIKU_MODEL_ID, contentType="application/json",
                            accept="application/json", body=body)
    txt = json.loads(r["body"].read())["content"][0]["text"].strip().upper()
    return txt.startswith("YES")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", default="benchmark/paraphrase_eval_set.json")
    ap.add_argument("--out", default="benchmark/two_stage_results.json")
    ap.add_argument("--retrieve-threshold", type=float, default=RETRIEVE_THRESHOLD)
    args = ap.parse_args()

    settings = Settings()
    rt = boto3.client("bedrock-runtime", region_name=settings.aws_region)
    with open(args.eval) as f:
        pairs = json.load(f)["pairs"]

    # Embed bases once.
    print("Embedding base questions (Titan V2, normalized)...")
    bases = [(g["id"], g["base"], embed_titan(rt, settings.embedding_model_id, g["base"])) for g in pairs]

    probes = []
    for g in pairs:
        for p in g.get("paraphrases", []):
            probes.append((g["id"], p, True))
        for d in g.get("distractors", []):
            probes.append((g["id"], d, False))

    n_para = sum(1 for _, _, ip in probes if ip)
    n_dist = sum(1 for _, _, ip in probes if not ip)

    tp = fp = fn = tn = 0
    stage2_calls = 0
    verify_latencies = []
    per_probe = []

    print(f"Running two-stage over {len(probes)} probes (retrieve>={args.retrieve_threshold}, then Haiku verify)...\n")
    for gid, text, is_para in probes:
        pe = embed_titan(rt, settings.embedding_model_id, text)
        # Stage 1: nearest base
        best_sim, best = -1.0, None
        for bid, btext, be in bases:
            s = cosine(pe, be)
            if s > best_sim:
                best_sim, best = s, (bid, btext)
        served = False
        verified = None
        if best_sim >= args.retrieve_threshold:
            # Stage 2: LLM verification
            t0 = time.time()
            verified = llm_verify(rt, text, best[1])
            verify_latencies.append(time.time() - t0)
            stage2_calls += 1
            if verified:
                served = True
        served_group = best[0] if served else None
        correct = served and served_group == gid

        if is_para:
            if correct:
                tp += 1
            elif served and not correct:
                fp += 1  # served but matched wrong base
            else:
                fn += 1
        else:
            if served:
                fp += 1  # distractor served -> wrong answer
            else:
                tn += 1

        per_probe.append({
            "group": gid, "text": text, "is_paraphrase": is_para,
            "retrieved_sim": round(best_sim, 4), "retrieved_group": best[0] if best else None,
            "stage2_verified": verified, "served": served, "correct": correct,
        })

    hit_rate = tp / n_para if n_para else 0.0
    fpr = fp / n_dist if n_dist else 0.0
    mean_lat = sum(verify_latencies) / len(verify_latencies) if verify_latencies else 0.0

    summary = {
        "retrieve_threshold": args.retrieve_threshold,
        "hit_rate": round(hit_rate, 3),
        "false_positive_rate": round(fpr, 3),
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "n_paraphrases": n_para, "n_distractors": n_dist,
        "stage2_calls": stage2_calls,
        "mean_verify_latency_s": round(mean_lat, 3),
    }

    print("=" * 66)
    print("TWO-STAGE CACHE (Titan retrieve + Haiku verify)")
    print("=" * 66)
    print(f"  Hit rate (paraphrases served correctly): {hit_rate:.0%}  ({tp}/{n_para})")
    print(f"  False-positive rate (distractors served): {fpr:.0%}  ({fp}/{n_dist})")
    print(f"  Confusion: TP={tp} FP={fp} FN={fn} TN={tn}")
    print(f"  Stage-2 Haiku calls: {stage2_calls}")
    print(f"  Mean verify latency: {mean_lat:.3f}s per confirmed candidate")
    print()
    print("  Baseline (Titan raw @0.95): 0% hit / 0% false-pos")
    print("  Titan normalized @0.93:     15% hit / 0% false-pos")

    with open(args.out, "w") as f:
        json.dump({"summary": summary, "per_probe": per_probe}, f, indent=2)
    print(f"\nWrote {args.out}")


if __name__ == "__main__":
    main()
