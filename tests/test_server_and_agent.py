"""The MCP server and the agent loop, exercised in-process with a scripted model."""
from __future__ import annotations

import asyncio
import json

import pytest
from mcp import Client, types

from analyst_agent import config
from analyst_agent.agent import Agent
from analyst_agent.baseline import Baseline, extract_sql
from analyst_agent.llm import Reply, ScriptedLLM, ToolCall, Usage
from analyst_agent.server import State, build_server


@pytest.fixture()
def server(db_path, monkeypatch):
    monkeypatch.setenv("NYC311_DB_PATH", str(db_path))
    monkeypatch.setattr(config, "APPROVAL_JOIN_ROWS", 10_000)
    return build_server(State())


def call(server, tool, arguments, approve=None):
    """Call one tool and return (is_error, text, approval prompts shown)."""
    prompts = []

    async def on_elicit(_context, params):
        prompts.append(params.message)
        return types.ElicitResult(action="accept", content={"approve": bool(approve)})

    async def run():
        async with Client(server, elicitation_callback=on_elicit) as client:
            result = await client.call_tool(tool, arguments)
            return bool(result.is_error), "\n".join(block.text for block in result.content)

    is_error, text = asyncio.run(run())
    return is_error, text, prompts


def test_tools_are_listed_and_approval_is_not_a_model_argument(server):
    async def run():
        async with Client(server) as client:
            return (await client.list_tools()).tools

    tools = {tool.name: tool for tool in asyncio.run(run())}
    assert set(tools) == {"list_tables", "describe_table", "search_docs", "run_query"}
    assert set(tools["run_query"].input_schema["properties"]) == {"sql"}
    assert all(tool.annotations.read_only_hint for tool in tools.values())


def test_run_query_returns_compact_json(server):
    is_error, text, prompts = call(server, "run_query", {"sql": "select count(*) as n from dim_agency"})
    assert not is_error and not prompts
    assert json.loads(text) == {"columns": ["n"], "rows": [[3]], "row_count": 1}


def test_run_query_reports_rejections_as_tool_errors(server):
    is_error, text, _ = call(server, "run_query", {"sql": "delete from dim_agency"})
    assert is_error and "Rejected" in text and "read-only" in text
    is_error, text, _ = call(server, "run_query", {"sql": "select * from staging.secret"})
    assert is_error and "forbidden table" in text


def test_expensive_query_asks_the_human_and_respects_the_answer(server):
    sql = "select count(*) from fct_service_requests a, fct_service_requests b"
    is_error, text, prompts = call(server, "run_query", {"sql": sql}, approve=False)
    assert is_error and "not approved" in text and len(prompts) == 1 and sql in prompts[0]
    is_error, text, prompts = call(server, "run_query", {"sql": sql}, approve=True)
    assert not is_error and json.loads(text)["rows"] == [[360_000]] and len(prompts) == 1


def test_describe_and_search(server):
    is_error, text, _ = call(server, "describe_table", {"table": "dim_borough"})
    assert not is_error and "population_2020" in text
    is_error, text, _ = call(server, "describe_table", {"table": "nope"})
    assert is_error and "Unknown table" in text
    is_error, text, _ = call(server, "search_docs", {"query": "noise complaints", "k": 2})
    assert not is_error and json.loads(text)[0]["title"] == "Noise complaints"


def scripted_analyst() -> ScriptedLLM:
    """A model that searches, describes, writes a broken query, fixes it and submits."""
    good_sql = (
        "select count(*) from fct_service_requests f "
        "join dim_complaint_type c using (complaint_type_id) where c.complaint_category = 'Noise'"
    )
    plan = [
        [ToolCall("1", "search_docs", {"query": "noise complaints"})],
        [ToolCall("2", "describe_table", {"table": "dim_complaint_type"})],
        [ToolCall("3", "run_query", {"sql": "select count(*) from fct_service_requests where category = 'Noise'"})],
        [ToolCall("4", "run_query", {"sql": good_sql})],
        [ToolCall("5", "submit_answer", {"answer": "There were 300 noise complaints.", "sql": good_sql})],
    ]

    def script(_system, messages, _tools):
        turn = sum(1 for m in messages if m.role == "assistant")
        return Reply(tool_calls=plan[turn], usage=Usage(100, 20))

    return ScriptedLLM(script)


def run_agent(server, llm, question, **kwargs):
    async def run():
        async with Client(server) as client:
            return await Agent(llm, client, **kwargs).run(question)

    return asyncio.run(run())


def test_agent_recovers_from_a_failed_query_and_submits(server):
    result = run_agent(server, scripted_analyst(), "How many noise complaints were there?")
    assert result.stopped == "submitted"
    assert result.answer == "There were 300 noise complaints."
    assert [step.tool for step in result.steps] == ["search_docs", "describe_table", "run_query", "run_query"]
    assert [step.is_error for step in result.steps] == [False, False, True, False]
    assert json.loads(result.steps[-1].result)["rows"] == [[300]]
    assert result.llm_calls == 5 and result.usage.input_tokens == 500


def test_agent_stops_at_the_step_limit(server):
    looping = ScriptedLLM(lambda *_: Reply(tool_calls=[ToolCall("x", "list_tables", {})]))
    result = run_agent(server, looping, "anything", max_steps=3)
    assert result.stopped == "max_steps" and result.llm_calls == 3 and not result.sql


def test_agent_without_docs_does_not_offer_search(server):
    seen = {}

    def script(_system, _messages, tools):
        seen["tools"] = [tool.name for tool in tools]
        return Reply(tool_calls=[ToolCall("1", "submit_answer", {"answer": "n/a", "sql": ""})])

    run_agent(server, ScriptedLLM(script), "anything", use_docs=False)
    assert "search_docs" not in seen["tools"] and "run_query" in seen["tools"]


def test_agent_survives_unknown_tools_and_plain_text_replies(server):
    replies = iter([
        Reply(text="I think the answer is 3."),                                  # no tool call: nudged once
        Reply(tool_calls=[ToolCall("1", "make_coffee", {})]),                     # not a real tool
        Reply(tool_calls=[ToolCall("2", "submit_answer", {"answer": "3", "sql": "select 3"})]),
    ])
    result = run_agent(server, ScriptedLLM(lambda *_: next(replies)), "anything")
    assert result.stopped == "submitted" and result.sql == "select 3"
    assert result.steps[0].is_error and "Unknown tool" in result.steps[0].result


def test_baseline_extracts_sql_and_includes_the_glossary_only_when_asked(catalog):
    assert extract_sql("```sql\nselect 1;\n```") == "select 1"
    assert extract_sql("select 2") == "select 2"
    assert extract_sql("NONE") == ""
    captured = {}

    def script(system, _messages, tools):
        captured["system"], captured["tools"] = system, tools
        return Reply(text="```sql\nselect count(*) from dim_agency\n```", usage=Usage(10, 5))

    result = asyncio.run(Baseline(ScriptedLLM(script), catalog).run("How many agencies?"))
    assert result.sql == "select count(*) from dim_agency" and captured["tools"] == []
    assert "Noise complaints:" not in captured["system"]
    asyncio.run(Baseline(ScriptedLLM(script), catalog, with_glossary=True).run("How many agencies?"))
    assert "Noise complaints:" in captured["system"]
