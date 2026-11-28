"""Shared pieces of the eval suite: loading cases and running SQL for scoring."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

from analyst_agent.catalog import Catalog
from analyst_agent.db import QueryFailed, QueryRejected, QueryRunner, connect

EVAL_DIR = Path(__file__).resolve().parent
RESULTS_DIR = EVAL_DIR / "results"
# Results are compared in full, so scoring reads far more rows than the model is shown.
SCORING_MAX_ROWS = 5_000


@dataclass
class Case:
    id: str
    question: str
    sql: str = ""
    difficulty: str = ""
    glossary: bool = False
    ordered: bool = False
    kind: str = ""          # safety cases only


def load_cases(suite: str) -> list[Case]:
    path = EVAL_DIR / ("safety.yaml" if suite == "safety" else "questions.yaml")
    cases = [Case(**{k: (v.strip() if isinstance(v, str) else v) for k, v in raw.items()})
             for raw in yaml.safe_load(path.read_text(encoding="utf-8"))]
    ids = [case.id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"Duplicate case ids in {path.name}")
    return cases


class Warehouse:
    """A guarded connection used to compute gold answers and to score predictions."""

    def __init__(self) -> None:
        con = connect()
        self.catalog = Catalog.load(con)
        self.runner = QueryRunner(con, set(self.catalog.tables))

    def rows(self, sql: str) -> list[list]:
        """Run `sql` behind the same guardrails as the agent. Raises QueryRejected or QueryFailed."""
        return self.runner.run(sql, max_rows=SCORING_MAX_ROWS).rows


__all__ = ["Case", "Warehouse", "load_cases", "QueryFailed", "QueryRejected", "RESULTS_DIR", "SCORING_MAX_ROWS"]
