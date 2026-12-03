"""
Text-to-SQL Agent - Main Orchestration

Self-correcting agent that translates natural language questions into SQL,
executes against the configured database engine, and returns results.

A high-confidence semantic-cache hit is served directly (see answer_question),
bypassing the LLM entirely. This is what makes the cache a latency/cost win:
returning a cached answer without re-invoking the model, rather than letting
the agent regenerate a full response on every turn.
"""

import structlog
from pathlib import Path
from strands import Agent
from strands.models.bedrock import BedrockModel

from src.config import Settings
from src.tools.generate_sql import generate_sql
from src.tools.execute_sql import execute_sql
from src.tools.correct_sql import correct_sql
from src.tools.cache_lookup import cache_lookup, cache_write
from src.tools.cache_lookup import _build_cache, _embed, _get_settings, _verified_lookup

logger = structlog.get_logger()

# Resolve the prompt relative to this file so the agent works no matter which
# directory the process starts in (local CLI, benchmark, or AgentCore Runtime).
_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "system_prompt.txt"


def create_agent() -> Agent:
    """Create and configure the Text-to-SQL agent."""
    settings = Settings()

    model = BedrockModel(
        model_id=settings.bedrock_model_id,
        region_name=settings.aws_region,
    )

    agent = Agent(
        model=model,
        system_prompt=_load_system_prompt(settings),
        tools=[generate_sql, execute_sql, correct_sql, cache_lookup, cache_write],
    )

    return agent


def _load_system_prompt(settings: Settings) -> str:
    """Load system prompt with injected configuration."""
    with open(_PROMPT_PATH, encoding="utf-8") as f:
        template = f.read()

    return template.format(
        database_engine=settings.database_engine,
        database_name=settings.database_name,
        database_schema=settings.database_schema,
        max_retries=settings.max_correction_retries,
    )


def answer_question(agent: Agent, question: str) -> dict:
    """Answer a question, serving high-confidence cache hits without the LLM.

    Flow:
      1. Two-stage cache check (no SQL-generation LLM): embedding recall
         retrieves the nearest cached question; a near-exact match is served
         immediately, and a looser paraphrase candidate is confirmed by a cheap
         LLM verification gate before being served.
      2. On a verified hit WITH a stored answer, return that answer immediately
         — the full SQL-generation pipeline (Claude Sonnet + correction loop) is
         never invoked. The only possible model call on this path is the small
         Haiku verification, and none at all for a near-exact repeat.
      3. On a miss (or a hit with no stored answer), run the full agent, then
         persist the final answer so the next similar question can short-circuit.

    Returns a dict: {"answer": str, "source": "cache" | "agent",
                     "similarity": float | None}.
    """
    settings = _get_settings()

    # --- Step 1 & 2: two-stage cache-first, bypass the SQL LLM on a verified hit ---
    try:
        cached = _verified_lookup(question, settings)
        if cached and cached.get("answer"):
            logger.info(
                "cache_shortcircuit_hit",
                similarity=cached.get("similarity"),
                match_type=cached.get("match_type"),
            )
            return {
                "answer": cached["answer"],
                "source": "cache",
                "similarity": cached.get("similarity"),
                "match_type": cached.get("match_type"),
            }
    except Exception as exc:
        # Cache problems must never block answering — fall through to the agent.
        logger.warning("cache_shortcircuit_error", error=str(exc))

    # --- Step 3: cache miss → run the agent, then persist the answer ---
    # Each question is answered independently. Clearing the conversation
    # history stops earlier questions from leaking into this one (for example,
    # a filter from a previous question) and keeps input tokens flat instead of
    # growing with every request that reuses the same agent.
    agent.messages.clear()
    result = agent(question)
    answer_text = str(result)
    try:
        cache = _build_cache(settings)
        embedding = _embed(question, settings)
        # Store the final NL answer so future hits can short-circuit. Only the
        # answer field is updated, so the SQL and rows that the agent's
        # cache_write tool saved during the run are kept.
        cache.store_answer(question=question, question_embedding=embedding,
                           answer=answer_text)
    except Exception as exc:
        logger.warning("cache_answer_store_error", error=str(exc))

    return {"answer": answer_text, "source": "agent", "similarity": None}


if __name__ == "__main__":
    agent = create_agent()
    logger.info("agent_ready", engine=Settings().database_engine)

    # Interactive mode
    while True:
        question = input("\n📊 Ask a question (or 'quit'): ")
        if question.lower() in ("quit", "exit", "q"):
            break
        out = answer_question(agent, question)
        tag = "⚡ cache" if out["source"] == "cache" else "🧠 agent"
        print(f"\n[{tag}] {out['answer']}")
