"""
Shared settings for Dash agents.

Centralizes the database, model, knowledge bases, and learning config
so all agents share the same resources.
"""

from os import getenv
from typing import Any

from agno.learn import LearnedKnowledgeConfig, LearningMachine, LearningMode
from agno.models.utils import get_model as _agno_get_model

from db import create_knowledge, get_postgres_db

# Database
agent_db = get_postgres_db()

# Model — provider-prefixed ID resolved through Agno's factory.
# Override via DEFAULT_MODEL_ID=<provider>:<id> in .env, e.g.:
#   anthropic:claude-sonnet-4-6  (default)
#   anthropic:claude-haiku-4-5
#   openai:gpt-4o
#   google:gemini-2.0-flash
#   groq:llama-3.3-70b-versatile
#   ollama:llama3.3
DEFAULT_MODEL_ID = "anthropic:claude-sonnet-4-6"


def default_model() -> Any:
    """Fresh model instance per agent — avoids shared-state footguns when the
    same model object is reused across agents/teams."""
    return _agno_get_model(model=getenv("DEFAULT_MODEL_ID", DEFAULT_MODEL_ID))


# Slack
SLACK_TOKEN = getenv("SLACK_TOKEN", "")
SLACK_SIGNING_SECRET = getenv("SLACK_SIGNING_SECRET", "")

# Dual knowledge system
# KNOWLEDGE: Static, curated (table schemas, validated queries, business rules)
dash_knowledge = create_knowledge("Dash Knowledge", "dash_knowledge")
# LEARNINGS: Dynamic, discovered (error patterns, gotchas, user corrections)
dash_learnings = create_knowledge("Dash Learnings", "dash_learnings")

# Shared learning machine — single instance used by leader + all members.
dash_learning = LearningMachine(
    knowledge=dash_learnings,
    learned_knowledge=LearnedKnowledgeConfig(mode=LearningMode.AGENTIC),
)
