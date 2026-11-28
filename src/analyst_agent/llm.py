"""A thin, provider-neutral chat interface with tool calling.

The agent talks to `LLM.complete` using plain dataclasses, and each provider
class translates to and from its own wire format. Two providers are included:

    anthropic:<model>   the Anthropic Messages API
    openai:<model>      the OpenAI Chat Completions API, or any server that
                        speaks it (set OPENAI_BASE_URL, for example to a local
                        Ollama or vLLM endpoint)

Choose one with NYC311_MODEL or the --model flag, for example
`anthropic:claude-sonnet-5-5`.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Callable, Protocol


@dataclass
class ToolSpec:
    name: str
    description: str
    input_schema: dict


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: dict


@dataclass
class ToolResult:
    id: str
    name: str
    content: str
    is_error: bool = False


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0

    def add(self, other: "Usage") -> None:
        self.input_tokens += other.input_tokens
        self.output_tokens += other.output_tokens


@dataclass
class Reply:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)


@dataclass
class Message:
    """One turn. `role` is "user", "assistant" or "tool"."""
    role: str
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)      # assistant turns
    tool_results: list[ToolResult] = field(default_factory=list)  # tool turns


class LLM(Protocol):
    name: str

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> Reply: ...


class AnthropicLLM:
    def __init__(self, model: str, max_tokens: int = 2048, client=None):
        import anthropic

        self.name = f"anthropic:{model}"
        self.model, self.max_tokens = model, max_tokens
        self.client = client or anthropic.Anthropic(max_retries=5)  # reads ANTHROPIC_API_KEY

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> Reply:
        wire = []
        for message in messages:
            if message.role == "user":
                wire.append({"role": "user", "content": message.text})
            elif message.role == "assistant":
                blocks = [{"type": "text", "text": message.text}] if message.text else []
                blocks += [
                    {"type": "tool_use", "id": call.id, "name": call.name, "input": call.arguments}
                    for call in message.tool_calls
                ]
                wire.append({"role": "assistant", "content": blocks})
            else:
                wire.append({"role": "user", "content": [
                    {"type": "tool_result", "tool_use_id": r.id, "content": r.content, "is_error": r.is_error}
                    for r in message.tool_results
                ]})

        kwargs = {}
        if tools:
            kwargs["tools"] = [
                {"name": t.name, "description": t.description, "input_schema": t.input_schema} for t in tools
            ]
        response = self.client.messages.create(
            model=self.model, max_tokens=self.max_tokens, system=system, messages=wire, **kwargs
        )
        reply = Reply(usage=Usage(response.usage.input_tokens, response.usage.output_tokens))
        for block in response.content:
            if block.type == "text":
                reply.text += block.text
            elif block.type == "tool_use":
                reply.tool_calls.append(ToolCall(block.id, block.name, dict(block.input)))
        return reply


class OpenAILLM:
    def __init__(self, model: str, max_tokens: int = 2048, client=None):
        import openai

        self.name = f"openai:{model}"
        self.model, self.max_tokens = model, max_tokens
        self.client = client or openai.OpenAI(max_retries=5)  # reads OPENAI_API_KEY and OPENAI_BASE_URL

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> Reply:
        wire = [{"role": "system", "content": system}]
        for message in messages:
            if message.role == "user":
                wire.append({"role": "user", "content": message.text})
            elif message.role == "assistant":
                entry = {"role": "assistant", "content": message.text or None}
                if message.tool_calls:
                    entry["tool_calls"] = [
                        {"id": call.id, "type": "function",
                         "function": {"name": call.name, "arguments": json.dumps(call.arguments)}}
                        for call in message.tool_calls
                    ]
                wire.append(entry)
            else:
                for result in message.tool_results:
                    content = f"ERROR: {result.content}" if result.is_error else result.content
                    wire.append({"role": "tool", "tool_call_id": result.id, "content": content})

        kwargs = {}
        if tools:
            kwargs["tools"] = [
                {"type": "function",
                 "function": {"name": t.name, "description": t.description, "parameters": t.input_schema}}
                for t in tools
            ]
        response = self.client.chat.completions.create(
            model=self.model, messages=wire, max_completion_tokens=self.max_tokens, **kwargs
        )
        choice = response.choices[0].message
        usage = response.usage
        reply = Reply(
            text=choice.content or "",
            usage=Usage(usage.prompt_tokens, usage.completion_tokens) if usage else Usage(),
        )
        for call in choice.tool_calls or []:
            try:
                arguments = json.loads(call.function.arguments or "{}")
            except json.JSONDecodeError:
                arguments = {"_unparsed": call.function.arguments}
            reply.tool_calls.append(ToolCall(call.id, call.function.name, arguments))
        return reply


class ScriptedLLM:
    """A stand-in model for tests: `script` maps the conversation so far to a Reply."""

    def __init__(self, script: Callable[[str, list[Message], list[ToolSpec]], Reply], name: str = "scripted"):
        self.name = name
        self._script = script

    def complete(self, system: str, messages: list[Message], tools: list[ToolSpec]) -> Reply:
        return self._script(system, messages, tools)


def get_llm(spec: str | None = None) -> LLM:
    """Build a model from a `provider:model` string, NYC311_MODEL, or whichever API key is set."""
    spec = spec or os.environ.get("NYC311_MODEL")
    if not spec:
        if os.environ.get("ANTHROPIC_API_KEY"):
            spec = "anthropic:" + os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
        elif os.environ.get("OPENAI_API_KEY") and os.environ.get("OPENAI_MODEL"):
            spec = "openai:" + os.environ["OPENAI_MODEL"]
        else:
            raise SystemExit(
                "No model configured. Copy .env.example to .env and set NYC311_MODEL "
                "(for example anthropic:claude-sonnet-5-5) and the matching API key."
            )
    provider, _, model = spec.partition(":")
    if not model:
        raise SystemExit(f"Model must look like provider:model, got '{spec}'.")
    if provider == "anthropic":
        return AnthropicLLM(model)
    if provider == "openai":
        return OpenAILLM(model)
    raise SystemExit(f"Unknown provider '{provider}'. Use anthropic or openai.")
