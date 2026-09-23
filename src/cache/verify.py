"""Stage-2 verification for the two-stage semantic cache.

The semantic cache retrieves candidates by embedding similarity (stage 1), then
confirms them with a cheap LLM call (stage 2) before serving a cached answer.
This module holds the stage-2 logic and the query normalization used on the
embedding path, so the production agent and the benchmark scripts share one
source of truth.

Why two stages
--------------
Raw embedding cosine similarity cannot reliably separate genuine paraphrases
from questions that share vocabulary but ask for the opposite thing. On a
labeled eval set, antonym/negation distractors ("inactive" vs "active",
"bottom 10" vs "top 10", "matured in the last 90 days" vs "mature in the next
90 days") scored HIGHER than many real paraphrases. No single threshold
separates them. A small, cheap LLM (Claude Haiku) does separate them: given the
incoming question and the retrieved cached question, it answers one yes/no
question -- would the same SQL answer satisfy both? On the eval set this gate
rejected 100% of distractors while passing genuine paraphrases, taking the
cache from an unusable 0% safe hit rate to ~77% at 0% false positives.
"""

from __future__ import annotations

import json
import re

import boto3
import structlog

logger = structlog.get_logger()

# Leading filler stripped before embedding so paraphrases that differ only in
# their preamble ("show me ...", "what is ...") embed closer together.
_FILLER = re.compile(
    r"^\s*(show me|show|what(?:'s| is| are)|list|give me|tell me|"
    r"can you (?:show|tell me|list)|how much|how many|which|who are)\s+",
    re.I,
)


def normalize_question(text: str) -> str:
    """Light, loss-tolerant normalization applied before embedding.

    Lowercases, strips a leading question stem, and trims trailing punctuation.
    Deliberately conservative -- it must not change meaning, only surface form.
    """
    t = text.strip().lower()
    t = _FILLER.sub("", t)
    return t.rstrip("?.! ")


_VERIFY_PROMPT = (
    "You are a cache-match verifier for a Text-to-SQL system. Two natural-language "
    "questions match ONLY IF the exact same SQL query and answer would satisfy both. "
    "Pay close attention to words that flip meaning: active vs inactive, top vs bottom, "
    "next vs last, collateralized vs uncollateralized, investment-grade vs sub-investment-grade, "
    "counts vs sums, and different groupings (by region vs by asset class). "
    "Question A: {q1}\nQuestion B: {q2}\n"
    "Do A and B ask for the same thing such that one cached answer serves both? "
    "Reply with exactly one word: YES or NO."
)


def verify_match(
    incoming_question: str,
    cached_question: str,
    model_id: str,
    region: str,
    client=None,
) -> bool:
    """Stage 2: ask a cheap LLM whether two questions want the same answer.

    Returns True only on an explicit YES. Any error is treated as "not a match"
    (fail closed) so the agent falls through to the full pipeline rather than
    risk serving a wrong cached answer.
    """
    try:
        rt = client or boto3.client("bedrock-runtime", region_name=region)
        body = json.dumps(
            {
                "anthropic_version": "bedrock-2023-05-31",
                "max_tokens": 5,
                "messages": [
                    {
                        "role": "user",
                        "content": _VERIFY_PROMPT.format(
                            q1=incoming_question, q2=cached_question
                        ),
                    }
                ],
            }
        )
        resp = rt.invoke_model(
            modelId=model_id,
            contentType="application/json",
            accept="application/json",
            body=body,
        )
        text = json.loads(resp["body"].read())["content"][0]["text"].strip().upper()
        verified = text.startswith("YES")
        logger.info(
            "cache_verify",
            verified=verified,
            incoming=incoming_question,
            cached=cached_question,
        )
        return verified
    except Exception as exc:  # fail closed
        logger.warning("cache_verify_error", error=str(exc))
        return False
