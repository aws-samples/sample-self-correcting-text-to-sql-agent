"""
Amazon Bedrock AgentCore Runtime entry point for the Text-to-SQL agent.

AgentCore Runtime hosts this file as an HTTP service (POST /invocations,
GET /ping on port 8080). Each request is passed to answer_question(), the same
function the local CLI and the benchmark use, so the two-stage semantic cache,
knowledge base retrieval, SQL generation, and self-correction loop behave
exactly as they do locally.

Request payload:   {"prompt": "What is our total exposure to APAC counterparties?"}
Response payload:  {"answer": "...", "source": "cache" | "agent",
                    "similarity": float | null, "match_type": str | null,
                    "latency_ms": int}

Run locally (serves on http://localhost:8080):
    python -m src.runtime_app
"""

from __future__ import annotations

import time

import structlog
from bedrock_agentcore.runtime import BedrockAgentCoreApp

from src.agent import answer_question, create_agent

logger = structlog.get_logger()

app = BedrockAgentCoreApp()

# Build the agent lazily on the first request so the container starts and
# answers health checks quickly, then reuse it for the rest of the session.
_agent = None


def _get_agent():
    global _agent
    if _agent is None:
        _agent = create_agent()
        logger.info("agent_initialized")
    return _agent


@app.entrypoint
def invoke(payload: dict) -> dict:
    """Answer one natural-language question."""
    question = (payload or {}).get("prompt", "").strip()
    if not question:
        return {"error": 'Request must include a non-empty "prompt" field.'}

    start = time.time()
    out = answer_question(_get_agent(), question)
    latency_ms = int((time.time() - start) * 1000)
    logger.info("question_answered", source=out.get("source"), latency_ms=latency_ms)

    return {
        "answer": out.get("answer", ""),
        "source": out.get("source"),
        "similarity": out.get("similarity"),
        "match_type": out.get("match_type"),
        "latency_ms": latency_ms,
    }


if __name__ == "__main__":
    app.run()
