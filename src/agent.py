"""
Text-to-SQL Agent - Main Orchestration

Self-correcting agent that translates natural language questions into SQL,
executes against the configured database engine, and returns results.
"""

import structlog
from strands import Agent
from strands.models.bedrock import BedrockModel

from src.config import Settings
from src.tools.generate_sql import generate_sql
from src.tools.execute_sql import execute_sql
from src.tools.correct_sql import correct_sql
from src.tools.cache_lookup import cache_lookup, cache_write

logger = structlog.get_logger()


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
    with open("src/prompts/system_prompt.txt") as f:
        template = f.read()

    return template.format(
        database_engine=settings.database_engine,
        database_name=settings.database_name,
        database_schema=settings.database_schema,
        max_retries=settings.max_correction_retries,
    )


if __name__ == "__main__":
    agent = create_agent()
    logger.info("agent_ready", engine=Settings().database_engine)

    # Interactive mode
    while True:
        question = input("\n📊 Ask a question (or 'quit'): ")
        if question.lower() in ("quit", "exit", "q"):
            break
        result = agent(question)
        print(f"\n{result}")
