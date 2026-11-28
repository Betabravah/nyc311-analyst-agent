"""The provider adapters, checked against canned HTTP responses.

No request leaves the machine: each SDK client is given a mock transport. These
tests pin the request shape the adapters send and the response shape they parse.
"""
from __future__ import annotations

import json

try:  # recent SDK releases use httpx2; older ones use httpx
    import httpx2 as httpx
except ImportError:
    import httpx

from analyst_agent.llm import AnthropicLLM, Message, OpenAILLM, ToolCall, ToolResult, ToolSpec

TOOLS = [ToolSpec("run_query", "Run SQL.", {"type": "object", "properties": {"sql": {"type": "string"}}})]
CONVERSATION = [
    Message("user", "How many agencies?"),
    Message("assistant", "Let me check.", tool_calls=[ToolCall("call_1", "run_query", {"sql": "select 1"})]),
    Message("tool", tool_results=[ToolResult("call_1", "run_query", '{"rows":[[14]]}')]),
]


def mock_client(sdk_class, response_body: dict, sent: dict):
    def handler(request: httpx.Request) -> httpx.Response:
        sent["path"] = request.url.path
        sent["body"] = json.loads(request.content)
        return httpx.Response(200, json=response_body)

    return sdk_class(api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handler)))


def test_anthropic_adapter_round_trip():
    import anthropic

    sent: dict = {}
    response = {
        "id": "msg_1", "type": "message", "role": "assistant", "model": "test-model",
        "content": [
            {"type": "text", "text": "Running it."},
            {"type": "tool_use", "id": "toolu_1", "name": "run_query", "input": {"sql": "select 2"}},
        ],
        "stop_reason": "tool_use", "stop_sequence": None,
        "usage": {"input_tokens": 120, "output_tokens": 30},
    }
    llm = AnthropicLLM("test-model", client=mock_client(anthropic.Anthropic, response, sent))
    reply = llm.complete("You are an analyst.", CONVERSATION, TOOLS)

    assert sent["path"].endswith("/v1/messages")
    body = sent["body"]
    assert body["system"] == "You are an analyst." and body["model"] == "test-model"
    assert body["tools"] == [{"name": "run_query", "description": "Run SQL.", "input_schema": TOOLS[0].input_schema}]
    assert [m["role"] for m in body["messages"]] == ["user", "assistant", "user"]
    assert body["messages"][1]["content"][1] == {
        "type": "tool_use", "id": "call_1", "name": "run_query", "input": {"sql": "select 1"}
    }
    assert body["messages"][2]["content"][0] == {
        "type": "tool_result", "tool_use_id": "call_1", "content": '{"rows":[[14]]}', "is_error": False
    }

    assert reply.text == "Running it."
    assert reply.tool_calls == [ToolCall("toolu_1", "run_query", {"sql": "select 2"})]
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (120, 30)


def test_openai_adapter_round_trip():
    import openai

    sent: dict = {}
    response = {
        "id": "chatcmpl_1", "object": "chat.completion", "created": 0, "model": "test-model",
        "choices": [{
            "index": 0, "finish_reason": "tool_calls",
            "message": {
                "role": "assistant", "content": None,
                "tool_calls": [{"id": "call_9", "type": "function",
                                "function": {"name": "run_query", "arguments": '{"sql": "select 2"}'}}],
            },
        }],
        "usage": {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
    }
    llm = OpenAILLM("test-model", client=mock_client(openai.OpenAI, response, sent))
    reply = llm.complete("You are an analyst.", CONVERSATION, TOOLS)

    assert sent["path"].endswith("/chat/completions")
    body = sent["body"]
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "tool"]
    assert body["messages"][2]["tool_calls"][0]["function"] == {"name": "run_query", "arguments": '{"sql": "select 1"}'}
    assert body["messages"][3] == {"role": "tool", "tool_call_id": "call_1", "content": '{"rows":[[14]]}'}
    assert body["tools"][0]["function"]["parameters"] == TOOLS[0].input_schema

    assert reply.text == ""
    assert reply.tool_calls == [ToolCall("call_9", "run_query", {"sql": "select 2"})]
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (120, 30)
