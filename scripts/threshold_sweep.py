"""
Measure semantic-cache hit rate and false-positive rate at varying similarity
thresholds, using a labeled paraphrase evaluation set.

Method
------
Each 'base' question is treated as the single cached entry for its group. For
every probe (paraphrase or distractor) we embed it with the SAME model the cache
uses (Titan Embeddings V2), compute cosine similarity to each base, and take the
best match. At each candidate threshold we classify the probe:

  - paraphrase + best_sim >= threshold  -> TRUE POSITIVE  (correct hit)
  - paraphrase + best_sim <  threshold  -> false negative (missed a real repeat)
  - distractor + best_sim >= threshold  -> FALSE POSITIVE (wrong answer served)
  - distractor + best_sim <  threshold  -> true negative  (correctly declined)

Reported per threshold:
  - hit_rate         = TP / (total paraphrases)          "how many real repeats we catch"
  - false_positive_rate = FP / (total distractors)       "how often we serve a wrong cached answer"

This isolates the embedding/threshold behavior and is fully reproducible; it does
not require the live MemoryDB cluster (the server-side FT.SEARCH uses the same
cosine metric on the same embeddings).

Usage:
    export PYTHONPATH=$(pwd)
    python scripts/threshold_sweep.py --eval benchmark/paraphrase_eval_set.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from src.config import Settings
from src.tools.cache_lookup import _embed, _get_settings  # reuse the real embedder

THRESHOLDS = [0.90, 0.93, 0.95, 0.97, 0.99]


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def main():
    ap = argparse.ArgumentParser(description="Sweep cache similarity thresholds")
    ap.add_argument("--eval", default="benchmark/paraphrase_eval_set.json")
    ap.add_argument("--out", default="benchmark/threshold_results.json")
    args = ap.parse_args()

    settings = _get_settings()

    with open(args.eval) as f:
        data = json.load(f)
    pairs = data["pairs"]

    # Embed every base once (these are the "cached" entries).
    print("Embedding base questions and probes (Titan Embeddings V2)...")
    bases = []
    for grp in pairs:
        emb = np.array(_embed(grp["base"], settings), dtype=np.float32)
        bases.append((grp["id"], emb))

    # Build probe list with labels.
    probes = []  # (group_id, text, is_paraphrase)
    for grp in pairs:
        for p in grp.get("paraphrases", []):
            probes.append((grp["id"], p, True))
        for d in grp.get("distractors", []):
            probes.append((grp["id"], d, False))

    # For each probe, find best similarity across ALL bases and whether the best
    # match is its own group (a paraphrase matching a different base is still a
    # false positive).
    scored = []
    for gid, text, is_para in probes:
        pe = np.array(_embed(text, settings), dtype=np.float32)
        best_sim, best_gid = -1.0, None
        for bid, be in bases:
            s = cosine(pe, be)
            if s > best_sim:
                best_sim, best_gid = s, bid
        # A probe is a "correct match" only if the nearest base is its own group.
        correct_group = (best_gid == gid)
        scored.append({
            "group": gid, "text": text, "is_paraphrase": is_para,
            "best_sim": round(best_sim, 4), "best_group": best_gid,
            "matches_own_group": correct_group,
        })

    n_para = sum(1 for s in scored if s["is_paraphrase"])
    n_dist = sum(1 for s in scored if not s["is_paraphrase"])

    print(f"\nProbes: {n_para} paraphrases (should hit), {n_dist} distractors (should miss)\n")
    print(f"{'Threshold':>9} | {'Hit rate':>9} | {'False-pos rate':>14} | {'TP':>3} {'FN':>3} {'FP':>3} {'TN':>3}")
    print("-" * 70)

    table = []
    for th in THRESHOLDS:
        tp = fn = fp = tn = 0
        for s in scored:
            hit = s["best_sim"] >= th and s["matches_own_group"]
            # A paraphrase whose nearest base is a DIFFERENT group above threshold
            # is a false positive too (served the wrong cached answer).
            wrong_hit = s["best_sim"] >= th and not s["matches_own_group"]
            if s["is_paraphrase"]:
                if hit:
                    tp += 1
                elif wrong_hit:
                    fp += 1  # matched, but to the wrong base -> wrong answer
                else:
                    fn += 1
            else:  # distractor
                if s["best_sim"] >= th:
                    fp += 1
                else:
                    tn += 1
        hit_rate = tp / n_para if n_para else 0.0
        fpr = fp / (n_dist + 0) if n_dist else 0.0  # distractors dominate FP denom
        table.append({
            "threshold": th, "hit_rate": round(hit_rate, 3),
            "false_positive_rate": round(fpr, 3),
            "tp": tp, "fn": fn, "fp": fp, "tn": tn,
        })
        print(f"{th:>9.2f} | {hit_rate:>8.0%} | {fpr:>13.0%} | {tp:>3} {fn:>3} {fp:>3} {tn:>3}")

    with open(args.out, "w") as f:
        json.dump({"per_probe": scored, "per_threshold": table,
                   "n_paraphrases": n_para, "n_distractors": n_dist}, f, indent=2)
    print(f"\nWrote {args.out}")
    print("\nNote: hit_rate = paraphrases correctly matched to their own base;")
    print("false_positive_rate = distractors that incorrectly cleared the threshold.")


if __name__ == "__main__":
    main()
