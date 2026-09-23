"""
Compare embedding strategies for the semantic cache, measured on the labeled
paraphrase eval set. Answers: can we catch paraphrases WITHOUT catching
antonym/negation distractors?

Strategies compared:
  A. titan_raw        - Titan Embeddings V2 on the raw question (current baseline)
  B. titan_normalized - Titan V2 after light query normalization (lowercase,
                        strip leading filler like "show me", "what is")
  C. cohere_v3        - Cohere Embed v3 on Bedrock (search_query input type),
                        a model tuned more for semantic textual similarity

For each strategy the script computes, at every threshold, the paraphrase
hit rate and the distractor false-positive rate, plus a single "separation"
score = (mean paraphrase sim) - (mean distractor sim). Higher separation means
a threshold exists that catches paraphrases while rejecting distractors.

Requires Bedrock access (run from the in-VPC host or wherever AWS creds resolve).
Cohere Embed v3 must be enabled in Bedrock model access; if it is not, strategy C
is skipped with a clear message rather than failing the run.

Usage:
    export PYTHONPATH=$(pwd)
    python scripts/embedding_comparison.py --eval benchmark/paraphrase_eval_set.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys

import boto3
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import Settings

# Titan V2 cosine similarities sit in a higher absolute band than Cohere v3
# (which uses asymmetric search_query/search_document input types). Each model
# is therefore swept over a grid appropriate to its own similarity scale, so the
# comparison is apples-to-apples on hit-rate / false-positive tradeoff rather
# than on raw threshold numbers.
THRESHOLDS = [0.85, 0.88, 0.90, 0.93, 0.95, 0.97]          # Titan-scale (default)
COHERE_THRESHOLDS = [0.60, 0.65, 0.70, 0.73, 0.75, 0.80]   # Cohere v3 scale
FILLER = re.compile(r"^\s*(show me|show|what(?:'s| is| are)|list|give me|tell me|can you (?:show|tell me|list)|how much|how many|which|who are)\s+", re.I)


def cosine(a, b):
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def normalize(text: str) -> str:
    t = text.strip().lower()
    t = FILLER.sub("", t)
    t = t.rstrip("?.! ")
    return t


def embed_titan(client, model_id, text):
    body = json.dumps({"inputText": text})
    r = client.invoke_model(modelId=model_id, contentType="application/json",
                            accept="application/json", body=body)
    return np.array(json.loads(r["body"].read())["embedding"], dtype=np.float32)


def embed_cohere(client, text, input_type):
    body = json.dumps({"texts": [text], "input_type": input_type})
    r = client.invoke_model(modelId="cohere.embed-english-v3",
                            contentType="application/json", accept="application/json", body=body)
    return np.array(json.loads(r["body"].read())["embeddings"][0], dtype=np.float32)


def evaluate(embed_base_fn, embed_probe_fn, pairs, thresholds=THRESHOLDS):
    """Return (per_threshold rows, separation) for a given embedding strategy."""
    bases = [(g["id"], embed_base_fn(g["base"])) for g in pairs]
    probes = []
    for g in pairs:
        for p in g.get("paraphrases", []):
            probes.append((g["id"], p, True))
        for d in g.get("distractors", []):
            probes.append((g["id"], d, False))

    scored = []
    for gid, text, is_para in probes:
        pe = embed_probe_fn(text)
        best_sim, best_gid = -1.0, None
        for bid, be in bases:
            s = cosine(pe, be)
            if s > best_sim:
                best_sim, best_gid = s, bid
        scored.append((gid, is_para, best_sim, best_gid == gid))

    n_para = sum(1 for _, ip, _, _ in scored if ip)
    n_dist = sum(1 for _, ip, _, _ in scored if not ip)
    para_sims = [s for _, ip, s, _ in scored if ip]
    dist_sims = [s for _, ip, s, _ in scored if not ip]
    separation = (sum(para_sims) / len(para_sims)) - (sum(dist_sims) / len(dist_sims))

    rows = []
    for th in thresholds:
        tp = sum(1 for _, ip, s, own in scored if ip and s >= th and own)
        fp_para = sum(1 for _, ip, s, own in scored if ip and s >= th and not own)
        fp_dist = sum(1 for _, ip, s, _ in scored if not ip and s >= th)
        fp = fp_para + fp_dist
        rows.append({"threshold": th,
                     "hit_rate": round(tp / n_para, 3) if n_para else 0,
                     "false_positive_rate": round(fp_dist / n_dist, 3) if n_dist else 0,
                     "tp": tp, "fp": fp})
    return rows, round(separation, 4)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--eval", default="benchmark/paraphrase_eval_set.json")
    ap.add_argument("--out", default="benchmark/embedding_comparison_results.json")
    args = ap.parse_args()

    settings = Settings()
    rt = boto3.client("bedrock-runtime", region_name=settings.aws_region)
    with open(args.eval) as f:
        pairs = json.load(f)["pairs"]

    results = {}

    # A. Titan raw
    print("Strategy A: Titan V2 (raw)...")
    tf = lambda t: embed_titan(rt, settings.embedding_model_id, t)
    results["titan_raw"] = evaluate(tf, tf, pairs)

    # B. Titan normalized
    print("Strategy B: Titan V2 (normalized)...")
    tfn = lambda t: embed_titan(rt, settings.embedding_model_id, normalize(t))
    results["titan_normalized"] = evaluate(tfn, tfn, pairs)

    # C. Cohere Embed v3 (search_document for base, search_query for probe)
    print("Strategy C: Cohere Embed v3...")
    try:
        results["cohere_v3"] = evaluate(
            lambda t: embed_cohere(rt, t, "search_document"),
            lambda t: embed_cohere(rt, t, "search_query"),
            pairs,
            thresholds=COHERE_THRESHOLDS,
        )
    except Exception as e:
        print(f"  [skipped] Cohere Embed v3 unavailable: {type(e).__name__}: {str(e)[:120]}")
        print("  Enable 'cohere.embed-english-v3' in Bedrock model access to include it.")
        results["cohere_v3"] = None

    # Print comparison
    print("\n" + "=" * 78)
    for strat, val in results.items():
        if val is None:
            print(f"\n{strat}: (skipped)")
            continue
        rows, sep = val
        print(f"\n{strat}   separation(mean_para - mean_dist) = {sep}")
        print(f"  {'thr':>5} | {'hit':>5} | {'false-pos':>9}")
        for r in rows:
            print(f"  {r['threshold']:>5.2f} | {r['hit_rate']:>4.0%} | {r['false_positive_rate']:>8.0%}")

    with open(args.out, "w") as f:
        json.dump(results, f, indent=2)
    print(f"\nWrote {args.out}")
    print("\nRead: the best strategy is the one with the HIGHEST separation and a")
    print("threshold row with high hit rate AND low false-positive rate.")


if __name__ == "__main__":
    main()
