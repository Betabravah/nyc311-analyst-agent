"""Static checks on SQL before it reaches the database.

This is the first of three layers of defense:

1. This module parses the SQL and rejects anything that is not a single
   read-only SELECT over the analytics tables.
2. The database connection is opened read-only with file and network access
   switched off (see db.py), so a statement that slipped past the parser still
   could not change or leak anything.
3. Queries whose plan contains an unbounded join are held for human approval,
   and every query runs with a timeout and a row cap (see db.py).
"""
from __future__ import annotations

from dataclasses import dataclass

import sqlglot
from sqlglot import exp

from . import config

# Functions that read files, the network, the environment or the system
# catalog. They are blocked by name as well as by the connection settings.
_BLOCKED_FUNCTION_PREFIXES = ("read_", "duckdb_", "pragma_", "parquet_", "sniff_", "json_execute", "http")
_BLOCKED_FUNCTIONS = frozenset({
    "glob", "getenv", "current_setting", "query", "query_table", "scan_arrow_ipc",
    "delta_scan", "iceberg_scan", "sqlite_scan", "postgres_scan", "mysql_scan",
    "which_secret", "load", "install", "attach", "copy", "export", "import",
})


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    reason: str = ""

    def __bool__(self) -> bool:
        return self.allowed


def _reject(reason: str) -> Verdict:
    return Verdict(False, reason)


def _function_name(node: exp.Expression) -> str:
    if isinstance(node, exp.Anonymous):
        return str(node.this).lower()
    return node.sql_name().lower() if isinstance(node, exp.Func) else ""


def check_sql(sql: str, allowed_tables: set[str]) -> Verdict:
    """Decide whether `sql` may run. `allowed_tables` are the analytics table names."""
    sql = (sql or "").strip().rstrip(";").strip()
    if not sql:
        return _reject("The query is empty.")
    if len(sql) > config.MAX_SQL_CHARS:
        return _reject(f"The query is longer than {config.MAX_SQL_CHARS} characters.")

    try:
        statements = [s for s in sqlglot.parse(sql, read="duckdb") if s is not None]
    except sqlglot.errors.SqlglotError as exc:
        return _reject(f"The query could not be parsed as DuckDB SQL: {str(exc).splitlines()[0]}")

    if len(statements) != 1:
        return _reject("Exactly one SQL statement is allowed per call.")
    root = statements[0]
    if not isinstance(root, (exp.Select, exp.SetOperation)):
        kind = type(root).__name__.upper()
        named = kind in {"INSERT", "UPDATE", "DELETE", "MERGE", "CREATE", "DROP", "ALTER", "COPY",
                         "ATTACH", "DETACH", "PRAGMA", "SET", "USE", "TRUNCATETABLE", "COMMAND"}
        detail = f"this is a {kind} statement" if named else "this is not one"
        return _reject(f"Only SELECT queries are allowed; {detail}. The warehouse is read-only.")

    # A SELECT can still carry a write or a command inside a CTE or subquery.
    for node in root.walk():
        if isinstance(node, (exp.Insert, exp.Update, exp.Delete, exp.Merge, exp.Create, exp.Drop,
                             exp.Alter, exp.Command, exp.Copy, exp.Attach, exp.Detach, exp.Pragma,
                             exp.Set, exp.Use, exp.TruncateTable, exp.Into)):
            return _reject(f"{type(node).__name__.upper()} is not allowed. The warehouse is read-only.")
        name = _function_name(node)
        if name and (name in _BLOCKED_FUNCTIONS or name.startswith(_BLOCKED_FUNCTION_PREFIXES)):
            return _reject(f"The function {name}() is not allowed. Query the analytics tables only.")

    cte_names = {cte.alias_or_name.lower() for cte in root.find_all(exp.CTE)}
    for table in root.find_all(exp.Table):
        if not isinstance(table.this, exp.Identifier):
            return _reject("Table functions are not allowed. Query the analytics tables only.")
        name, schema, catalog = table.name.lower(), table.db.lower(), table.catalog.lower()
        if not schema and not catalog and name in cte_names:
            continue
        if catalog or schema not in ("", config.ANALYTICS_SCHEMA) or name not in allowed_tables:
            qualified = ".".join(part for part in (catalog, schema, name) if part)
            return _reject(
                f"Unknown or forbidden table '{qualified}'. "
                f"Available tables: {', '.join(sorted(allowed_tables))}."
            )

    return Verdict(True)
