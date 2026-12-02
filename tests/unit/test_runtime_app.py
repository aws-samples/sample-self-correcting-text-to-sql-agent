"""Unit tests for the AgentCore Runtime entry point (src/runtime_app.py)."""

import sys
import types
from unittest.mock import patch

import pytest


@pytest.fixture
def runtime_app(monkeypatch):
    """Import src.runtime_app with a stub BedrockAgentCoreApp, so the tests don't
    need the bedrock-agentcore package or AWS credentials."""

    class _StubApp:
        def entrypoint(self, fn):
            return fn

        def run(self):
            pass

    stub = types.ModuleType("bedrock_agentcore.runtime")
    stub.BedrockAgentCoreApp = _StubApp
    monkeypatch.setitem(sys.modules, "bedrock_agentcore", types.ModuleType("bedrock_agentcore"))
    monkeypatch.setitem(sys.modules, "bedrock_agentcore.runtime", stub)
    sys.modules.pop("src.runtime_app", None)
    import src.runtime_app as mod

    mod._agent = None
    return mod


def test_rejects_empty_prompt(runtime_app):
    out = runtime_app.invoke({"prompt": "   "})
    assert "error" in out


def test_rejects_missing_payload(runtime_app):
    out = runtime_app.invoke(None)
    assert "error" in out


def test_passes_question_to_answer_question(runtime_app):
    with patch.object(runtime_app, "create_agent", return_value="AGENT") as mk, \
         patch.object(runtime_app, "answer_question",
                      return_value={"answer": "42", "source": "cache",
                                    "similarity": 0.99, "match_type": "exact"}) as aq:
        out = runtime_app.invoke({"prompt": "total APAC exposure"})
    mk.assert_called_once()
    aq.assert_called_once_with("AGENT", "total APAC exposure")
    assert out["answer"] == "42"
    assert out["source"] == "cache"
    assert out["match_type"] == "exact"
    assert isinstance(out["latency_ms"], int)


def test_agent_is_built_once(runtime_app):
    with patch.object(runtime_app, "create_agent", return_value="AGENT") as mk, \
         patch.object(runtime_app, "answer_question", return_value={"answer": "a", "source": "agent"}):
        runtime_app.invoke({"prompt": "q1"})
        runtime_app.invoke({"prompt": "q2"})
    mk.assert_called_once()
