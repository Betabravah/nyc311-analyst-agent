"""Paths and limits shared by the MCP server, the agent and the eval suite."""
from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(os.environ.get("NYC311_PROJECT_ROOT", Path(__file__).resolve().parents[2]))

# The DuckDB file built by `dbt build`. The agent only ever opens it read-only.
DB_PATH = Path(os.environ.get("NYC311_DB_PATH", PROJECT_ROOT / "data" / "warehouse.duckdb"))

# dbt model documentation and the metrics glossary: the corpus search_docs searches.
MARTS_YML = PROJECT_ROOT / "warehouse" / "models" / "marts" / "_marts.yml"
GLOSSARY_MD = PROJECT_ROOT / "docs" / "metrics_glossary.md"

# The only schema the agent may read.
ANALYTICS_SCHEMA = "analytics"

# Guardrail limits.
MAX_SQL_CHARS = 8_000
MAX_ROWS_RETURNED = 200          # rows handed back to the model per query
QUERY_TIMEOUT_SECONDS = 20.0
# A join that could produce more intermediate rows than this needs a human to approve it.
APPROVAL_JOIN_ROWS = 50_000_000
