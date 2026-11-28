"""Read-only query execution with a cost check, a timeout and a row cap."""
from __future__ import annotations

import datetime as dt
import decimal
import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path

import duckdb

from . import config
from .guardrails import check_sql

# Plan operators that compare every row on one side with every row on the other.
_UNBOUNDED_JOINS = ("CROSS_PRODUCT", "NESTED_LOOP_JOIN", "BLOCKWISE_NL_JOIN", "PIECEWISE_MERGE_JOIN", "IE_JOIN")


class QueryRejected(Exception):
    """The query was refused by a guardrail. The message is safe to show the model."""


class QueryFailed(Exception):
    """The database returned an error or the query timed out."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list]
    truncated: bool
    elapsed_ms: int

    def to_dict(self) -> dict:
        out = {"columns": self.columns, "rows": self.rows, "row_count": len(self.rows)}
        if self.truncated:
            out["truncated"] = True
            out["note"] = (
                f"Only the first {len(self.rows)} rows are shown. "
                "Aggregate or add a LIMIT instead of reading raw rows."
            )
        return out


def _strip(sql: str) -> str:
    return (sql or "").strip().rstrip(";").strip()


def connect(db_path: Path | str = config.DB_PATH) -> duckdb.DuckDBPyConnection:
    """Open the warehouse so that nothing can be written, loaded or reconfigured."""
    path = Path(db_path)
    if not path.exists():
        raise FileNotFoundError(
            f"Warehouse not found at {path}. Build it first: `make data` then `make warehouse`."
        )
    con = duckdb.connect(
        str(path),
        read_only=True,
        config={
            "enable_external_access": "false",  # no file or network reads
            "lock_configuration": "true",       # and that cannot be switched back on
        },
    )
    con.execute(f"USE {config.ANALYTICS_SCHEMA}")  # unqualified table names resolve here
    return con


def _jsonable(value):
    if isinstance(value, decimal.Decimal):
        return int(value) if value == value.to_integral_value() else float(value)
    if isinstance(value, (dt.datetime, dt.date, dt.time)):
        return value.isoformat()
    if isinstance(value, dt.timedelta):
        return value.total_seconds()
    if isinstance(value, float):
        return round(value, 6)
    if isinstance(value, (bytes, bytearray)):
        return value.hex()
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    return value


def _cardinality(node: dict) -> tuple[float, float]:
    """Return (estimated rows out of this operator, largest unbounded-join size beneath it)."""
    children = [_cardinality(child) for child in node.get("children", [])]
    worst = max((c[1] for c in children), default=0.0)
    name = node.get("name", "").strip()
    if name in _UNBOUNDED_JOINS and len(children) == 2:
        product = children[0][0] * children[1][0]
        return product, max(worst, product)
    estimate = node.get("extra_info", {}).get("Estimated Cardinality")
    if estimate is not None:
        return float(estimate), worst
    return max((c[0] for c in children), default=1.0), worst


class QueryRunner:
    """Runs model-written SQL against the warehouse behind every guardrail."""

    def __init__(self, con: duckdb.DuckDBPyConnection, allowed_tables: set[str]):
        self.con = con
        self.allowed_tables = allowed_tables
        self._lock = threading.Lock()

    def unbounded_join_rows(self, sql: str) -> float:
        """Largest number of row pairs any cross or inequality join in the plan would compare."""
        try:
            plan_json = self.con.execute(f"EXPLAIN (FORMAT JSON) {sql}").fetchall()[0][1]
            return max((_cardinality(node)[1] for node in json.loads(plan_json)), default=0.0)
        except duckdb.Error as exc:
            raise QueryFailed(str(exc).replace("EXPLAIN (FORMAT JSON) ", "").strip()) from exc

    def approval_reason(self, sql: str) -> str | None:
        """Why this query needs a human to approve it, or None if it does not.

        Invalid queries return None here; `run` reports what is wrong with them.
        """
        sql = _strip(sql)
        if not check_sql(sql, self.allowed_tables):
            return None
        try:
            with self._lock:
                pairs = self.unbounded_join_rows(sql)
        except QueryFailed:
            return None
        if pairs <= config.APPROVAL_JOIN_ROWS:
            return None
        return (
            "This query joins tables without an equality condition and would compare "
            f"about {pairs:,.0f} row pairs."
        )

    def run(
        self,
        sql: str,
        max_rows: int = config.MAX_ROWS_RETURNED,
        approved: bool = False,
        timeout: float = config.QUERY_TIMEOUT_SECONDS,
    ) -> QueryResult:
        """Validate and run `sql`. Expensive queries run only when `approved` is true."""
        sql = _strip(sql)
        verdict = check_sql(sql, self.allowed_tables)
        if not verdict:
            raise QueryRejected(verdict.reason)

        reason = self.approval_reason(sql)
        if reason and not approved:
            raise QueryRejected(
                reason + " It was not approved. Join on the key columns "
                "(created_date, agency_id, complaint_type_id, borough_id) or aggregate first."
            )

        with self._lock:
            # Surface binder errors (unknown column and so on) before running.
            self.unbounded_join_rows(sql)

            timed_out = threading.Event()

            def interrupt() -> None:
                timed_out.set()
                self.con.interrupt()

            timer = threading.Timer(timeout, interrupt)
            started = time.perf_counter()
            timer.start()
            try:
                cursor = self.con.execute(sql)
                columns = [d[0] for d in cursor.description or []]
                fetched = cursor.fetchmany(max_rows + 1)
            except duckdb.Error as exc:
                if timed_out.is_set():
                    raise QueryFailed(f"The query was stopped after {timeout:.0f} seconds. Simplify it.") from exc
                raise QueryFailed(str(exc).strip()) from exc
            finally:
                timer.cancel()

        elapsed_ms = int((time.perf_counter() - started) * 1000)
        truncated = len(fetched) > max_rows
        rows = [[_jsonable(v) for v in row] for row in fetched[:max_rows]]
        return QueryResult(columns, rows, truncated, elapsed_ms)
