"""Agent loop test with a scripted fake Groq client (no API key or network needed)."""

import json
from datetime import date
from types import SimpleNamespace as NS

import duckdb
import pytest

from osi_poc import DB_PATH, MODEL_PATH
from osi_poc.agent import GovernedAgent
from osi_poc.compiler import Compiler
from osi_poc.model import SemanticModel
from osi_poc.ontology import build_graph


def _call(i, name, args):
    return NS(id=f"call_{i}", function=NS(name=name, arguments=json.dumps(args)))


class FakeClient:
    """Replays a fixed sequence of assistant turns and records what the agent sent."""

    def __init__(self, turns):
        self.turns, self.sent = list(turns), []
        self.chat = NS(completions=NS(create=self._create))

    def _create(self, **kwargs):
        self.sent.append(kwargs["messages"])
        tool_calls, content = self.turns.pop(0)
        return NS(choices=[NS(message=NS(content=content, tool_calls=tool_calls))])


@pytest.fixture(scope="module")
def agent():
    if not DB_PATH.exists():
        pytest.skip("run `uv run python data/generate_data.py` first")
    model = SemanticModel.load(MODEL_PATH)
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    return GovernedAgent(model, Compiler(model), build_graph(model), conn, today=date(2026, 12, 18))


def test_agent_runs_tools_and_returns_answer(agent):
    client = FakeClient([
        ([_call(1, "search_glossary", {"term": "revenue"})], None),
        ([_call(2, "query_metrics", {"metrics": ["net_revenue"], "dimensions": ["customers.region"],
                                     "start_date": "2026-07-01", "end_date": "2026-09-30"})], None),
        (None, "Net revenue in Q3 2026 by region ..."),
    ])
    result = agent.ask("What was revenue by region last quarter?", client=client)
    assert result.answer.startswith("Net revenue")
    assert [s.tool for s in result.steps] == ["search_glossary", "query_metrics"]
    assert result.steps[0].result["matches"][0]["name"] == "net_revenue"
    assert result.steps[1].sql and "ds_orders" in result.steps[1].sql
    assert result.data is not None and set(result.data["region"]) == {"Americas", "APAC", "EMEA"}
    tool_msgs = [m for m in client.sent[-1] if m["role"] == "tool"]
    assert [m["tool_call_id"] for m in tool_msgs] == ["call_1", "call_2"]


def test_agent_reports_bad_metric_back_to_llm(agent):
    client = FakeClient([
        ([_call(1, "query_metrics", {"metrics": ["profit"]})], None),
        (None, "Profit is not a governed metric."),
    ])
    result = agent.ask("What is profit?", client=client)
    assert "Unknown metric" in result.steps[0].result["error"]
    assert "not a governed metric" in result.answer
