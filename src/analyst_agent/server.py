"""MCP server that gives an AI model read-only access to the NYC 311 warehouse.

Run it over stdio (the default transport for local MCP servers):

    python -m analyst_agent.server

Any MCP client can connect to it - the agent in this repo, Claude Desktop, an
IDE, or the MCP Inspector. The tools are:

    list_tables      what tables exist
    describe_table   columns, types, meanings and allowed values of one table
    search_docs      keyword search over table docs and the metrics glossary
    run_query        run one read-only SELECT behind the guardrails
"""
import json
import os
from typing import Annotated

from mcp.server.mcpserver import Elicit, MCPServer, Resolve
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import BaseModel, Field

from . import config
from .catalog import Catalog
from .db import QueryFailed, QueryRejected, QueryRunner, connect

INSTRUCTIONS = (
    "Read-only access to an NYC 311 service-request warehouse (DuckDB, schema 'analytics'). "
    "Use search_docs to find the team's metric definitions before writing SQL, "
    "describe_table to see exact column names and values, and run_query to run a single SELECT."
)

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=False)


class Approval(BaseModel):
    approve: bool = Field(description="Run this expensive query?")


def _json(value) -> str:
    """Compact JSON: tool results are read by a model, and whitespace costs tokens."""
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False)


class State:
    """Loaded on first use so that importing this module does not need the database."""

    def __init__(self) -> None:
        self._catalog: Catalog | None = None
        self._runner: QueryRunner | None = None

    def _load(self) -> None:
        con = connect(os.environ.get("NYC311_DB_PATH", config.DB_PATH))
        self._catalog = Catalog.load(con)
        self._runner = QueryRunner(con, set(self._catalog.tables))

    @property
    def catalog(self) -> Catalog:
        if self._catalog is None:
            self._load()
        return self._catalog

    @property
    def runner(self) -> QueryRunner:
        if self._runner is None:
            self._load()
        return self._runner


def build_server(state: State | None = None) -> MCPServer:
    state = state or State()
    server = MCPServer("nyc311-warehouse", instructions=INSTRUCTIONS, log_level="WARNING")

    @server.tool(annotations=READ_ONLY)
    def list_tables() -> str:
        """List every table in the warehouse with its row count and a one-line description."""
        return _json(state.catalog.list_tables())

    @server.tool(annotations=READ_ONLY)
    def describe_table(table: str) -> str:
        """Describe one table: each column's name, type and meaning, plus the exact
        values of low-cardinality text columns (for example borough names).
        Call this before querying a table so that column names and spellings are right."""
        try:
            return _json(state.catalog.describe_table(table))
        except KeyError as exc:
            raise ToolError(str(exc.args[0])) from exc

    @server.tool(annotations=READ_ONLY)
    def search_docs(query: str, k: int = 5) -> str:
        """Search the data documentation and the metrics glossary by keyword.
        The glossary holds the team's definitions (what counts as a noise complaint,
        how closure rate, resolution time and per-capita rates are calculated, how to
        round, how to break ties). Search it whenever a question uses a business term."""
        return _json(state.catalog.search(query, max(1, min(k, 10))))

    def approval_for(sql: str) -> Approval | Elicit[Approval]:
        """Resolver for run_query: ask the human only when the query is expensive."""
        reason = state.runner.approval_reason(sql)
        if reason is None:
            return Approval(approve=False)  # nothing to approve; cheap queries do not need it
        return Elicit(f"{reason}\n\n{sql}\n\nRun it anyway?", Approval)

    @server.tool(annotations=READ_ONLY)
    def run_query(sql: str, approval: Annotated[Approval, Resolve(approval_for)]) -> str:
        """Run one read-only DuckDB SELECT against the analytics schema and return
        the columns and up to 200 rows as JSON. Writes, multiple statements, file
        access and tables outside the analytics schema are rejected. Queries that
        join without an equality condition need a human to approve them."""
        try:
            return _json(state.runner.run(sql, approved=approval.approve).to_dict())
        except QueryRejected as exc:
            raise ToolError(f"Rejected: {exc}") from exc
        except QueryFailed as exc:
            raise ToolError(f"Query error: {exc}") from exc

    return server


def main() -> None:
    build_server().run(transport="stdio")


if __name__ == "__main__":
    main()
