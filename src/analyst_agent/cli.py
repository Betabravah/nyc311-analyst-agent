"""Ask the analyst agent a question from the terminal.

    nyc311-agent "Which borough had the most noise complaints this summer?"
    nyc311-agent            # interactive: type questions, blank line to quit
"""
from __future__ import annotations

import argparse
import asyncio
import json

from dotenv import load_dotenv

from . import config
from .agent import Agent, AgentResult, warehouse_client
from .llm import get_llm


async def ask_human(reason: str) -> bool:
    print(f"\nApproval needed\n{reason}\n")
    reply = await asyncio.to_thread(input, "Approve? [y/N] ")
    return reply.strip().lower() in ("y", "yes")


def show(result: AgentResult, verbose: bool) -> None:
    if verbose:
        for number, step in enumerate(result.steps, 1):
            arguments = json.dumps(step.arguments, ensure_ascii=False)
            status = "error" if step.is_error else "ok"
            print(f"  {number}. {step.tool}({arguments[:300]}) -> {status}, {step.elapsed_ms} ms")
            print(f"     {step.result[:300]}")
    print(f"\n{result.answer}\n")
    if result.sql:
        print(result.sql + "\n")
    print(
        f"[{result.stopped}; {len(result.steps)} tool calls, {result.llm_calls} model calls, "
        f"{result.usage.input_tokens:,} in / {result.usage.output_tokens:,} out tokens, {result.latency_s}s]"
    )


async def run(args: argparse.Namespace) -> None:
    llm = get_llm(args.model)
    async with warehouse_client(approver=ask_human) as client:
        agent = Agent(llm, client, max_steps=args.max_steps)
        if args.question:
            show(await agent.run(" ".join(args.question)), args.verbose)
            return
        print(f"NYC 311 analyst agent ({llm.name}). Ask a question, or press Enter to quit.")
        while True:
            question = (await asyncio.to_thread(input, "\n> ")).strip()
            if not question:
                return
            show(await agent.run(question), args.verbose)


def main() -> None:
    load_dotenv(config.PROJECT_ROOT / ".env")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("question", nargs="*", help="the question; omit for interactive mode")
    parser.add_argument("--model", help="provider:model, for example anthropic:claude-sonnet-5-5")
    parser.add_argument("--max-steps", type=int, default=12)
    parser.add_argument("-v", "--verbose", action="store_true", help="show each tool call")
    args = parser.parse_args()
    try:
        asyncio.run(run(args))
    except (KeyboardInterrupt, EOFError):
        print()


if __name__ == "__main__":
    main()
