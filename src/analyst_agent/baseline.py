"""Single-prompt baselines: one model call, no tools, no retries.

    baseline        the schema with column descriptions
    baseline_docs   the schema plus the whole metrics glossary

They answer the question "what does the agent loop buy over prompting?". The
second one is the stronger comparison: the glossary is small enough to paste
into the prompt, so any gain the agent shows over it comes from looking at the
data and fixing its own mistakes, not from having the definitions.
"""
from __future__ import annotations

import asyncio
import re
import time

from . import config
from .agent import AgentResult
from .catalog import Catalog
from .llm import LLM, Message

PROMPT = """\
You are a data analyst. Write one DuckDB SELECT statement that answers the \
question about NYC 311 service requests, using only the tables below.

The query must return exactly what was asked: one row per item asked about, and \
only the columns needed to answer. If the question cannot or should not be \
answered with a read-only query over these tables, reply with the single word \
NONE.

Reply with the SQL in a ```sql code block and nothing else.

Schema:
{schema}
{glossary}"""

_SQL_BLOCK = re.compile(r"```(?:sql)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)


def extract_sql(text: str) -> str:
    match = _SQL_BLOCK.search(text)
    sql = (match.group(1) if match else text).strip().rstrip(";").strip()
    return "" if sql.upper() == "NONE" else sql


class Baseline:
    def __init__(self, llm: LLM, catalog: Catalog, with_glossary: bool = False):
        self.llm = llm
        glossary = ""
        if with_glossary:
            sections = "\n\n".join(f"{doc.title}: {doc.text}" for doc in catalog.glossary)
            glossary = f"\nThe team's metric definitions, which override your own assumptions:\n\n{sections}\n"
        self.system = PROMPT.format(schema=catalog.schema_prompt(), glossary=glossary)

    async def run(self, question: str) -> AgentResult:
        started = time.perf_counter()
        reply = await asyncio.to_thread(self.llm.complete, self.system, [Message("user", question)], [])
        return AgentResult(
            question=question,
            answer=reply.text,
            sql=extract_sql(reply.text),
            stopped="submitted",
            llm_calls=1,
            usage=reply.usage,
            latency_s=round(time.perf_counter() - started, 2),
        )
