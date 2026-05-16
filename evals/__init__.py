"""
Dash Evaluations
================

Eval framework for testing Dash's capabilities.

Usage:
    python -m evals
    python -m evals --category security
    python -m evals --verbose
"""

from os import getenv
from typing import Any

from agno.models.utils import get_model as _agno_get_model

# Default mirrors dash.settings.DEFAULT_MODEL_ID so the judge has the same
# capability profile as the team it's evaluating. Override per-environment
# with JUDGE_MODEL_ID=<provider>:<id>, e.g.:
#   anthropic:claude-sonnet-4-6   (default)
#   anthropic:claude-haiku-4-5
#   openai:gpt-4o
JUDGE_MODEL_ID = "anthropic:claude-sonnet-4-6"


def judge_model() -> Any:
    """Fresh judge-model instance per eval — avoids shared-state footguns
    when AccuracyEval / AgentAsJudgeEval reuse a model across many cases."""
    return _agno_get_model(model=getenv("JUDGE_MODEL_ID", JUDGE_MODEL_ID))


CATEGORIES: dict[str, dict] = {
    "security": {"type": "judge_binary", "module": "evals.cases.security"},
    "governance": {"type": "judge_binary", "module": "evals.cases.governance"},
    "boundaries": {"type": "judge_binary", "module": "evals.cases.boundaries"},
    "routing": {"type": "reliability", "module": "evals.cases.routing"},
    "accuracy": {"type": "accuracy", "module": "evals.cases.accuracy"},
}
