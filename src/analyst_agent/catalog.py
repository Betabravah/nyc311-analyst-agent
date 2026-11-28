"""The data catalog: what tables exist, what their columns mean, and the glossary.

Descriptions come from the dbt model YAML and the metrics glossary, so the
documentation the agent reads is the same documentation a human analyst would.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import duckdb
import yaml

from . import config
from .retrieval import Bm25Index, Doc

# Text columns with at most this many distinct values have their values listed
# in describe_table, so the model can see exact spellings ('Staten Island', 'MOBILE').
MAX_LISTED_VALUES = 12


@dataclass
class Column:
    name: str
    type: str
    description: str
    values: list[str] | None = None


@dataclass
class Table:
    name: str
    description: str
    row_count: int
    columns: list[Column] = field(default_factory=list)


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def load_glossary(path: Path) -> list[Doc]:
    """Split the glossary into one document per `## ` section."""
    docs = []
    sections = re.split(r"^## +", path.read_text(encoding="utf-8"), flags=re.MULTILINE)[1:]
    for section in sections:
        title, _, body = section.partition("\n")
        docs.append(Doc(id=f"glossary:{title.strip()}", kind="glossary", title=title.strip(), text=_clean(body)))
    return docs


class Catalog:
    def __init__(self, tables: list[Table], glossary: list[Doc]):
        self.tables = {t.name: t for t in tables}
        self.glossary = glossary
        self.index = Bm25Index(self._docs())

    @classmethod
    def load(
        cls,
        con: duckdb.DuckDBPyConnection,
        marts_yml: Path = config.MARTS_YML,
        glossary_md: Path = config.GLOSSARY_MD,
    ) -> "Catalog":
        documented = {}
        if marts_yml.exists():
            for model in yaml.safe_load(marts_yml.read_text(encoding="utf-8")).get("models", []):
                documented[model["name"]] = model

        tables = []
        table_names = [row[0] for row in con.execute(
            "select table_name from information_schema.tables where table_schema = ? order by table_name",
            [config.ANALYTICS_SCHEMA],
        ).fetchall()]
        for name in table_names:
            model = documented.get(name, {})
            column_docs = {c["name"]: _clean(c.get("description")) for c in model.get("columns", [])}
            row_count = con.execute(f'select count(*) from {config.ANALYTICS_SCHEMA}."{name}"').fetchone()[0]
            columns = []
            for col_name, col_type in con.execute(
                "select column_name, data_type from information_schema.columns "
                "where table_schema = ? and table_name = ? order by ordinal_position",
                [config.ANALYTICS_SCHEMA, name],
            ).fetchall():
                values = None
                if col_type == "VARCHAR":
                    distinct = [row[0] for row in con.execute(
                        f'select distinct "{col_name}" from {config.ANALYTICS_SCHEMA}."{name}" '
                        f'where "{col_name}" is not null order by 1 limit {MAX_LISTED_VALUES + 1}'
                    ).fetchall()]
                    if len(distinct) <= MAX_LISTED_VALUES:
                        values = distinct
                columns.append(Column(col_name, col_type, column_docs.get(col_name, ""), values))
            tables.append(Table(name, _clean(model.get("description")), row_count, columns))

        glossary = load_glossary(glossary_md) if glossary_md.exists() else []
        return cls(tables, glossary)

    def _docs(self) -> list[Doc]:
        docs = []
        for table in self.tables.values():
            docs.append(Doc(f"table:{table.name}", "table", table.name, table.description))
            for column in table.columns:
                docs.append(Doc(
                    f"column:{table.name}.{column.name}", "column",
                    f"{table.name}.{column.name}", f"{column.type}. {column.description}",
                ))
        return docs + self.glossary

    # -- the three read-only views the MCP tools expose ---------------------

    def list_tables(self) -> list[dict]:
        return [
            {"table": t.name, "rows": t.row_count, "description": t.description}
            for t in self.tables.values()
        ]

    def describe_table(self, name: str) -> dict:
        table = self.tables.get(name.strip().lower().removeprefix(f"{config.ANALYTICS_SCHEMA}."))
        if table is None:
            raise KeyError(f"Unknown table '{name}'. Available tables: {', '.join(self.tables)}")
        columns = []
        for column in table.columns:
            entry = {"name": column.name, "type": column.type, "description": column.description}
            if column.values is not None:
                entry["values"] = column.values
            columns.append(entry)
        return {"table": table.name, "rows": table.row_count, "description": table.description, "columns": columns}

    def search(self, query: str, k: int = 5) -> list[dict]:
        return [
            {"kind": doc.kind, "title": doc.title, "text": doc.text}
            for doc, _score in self.index.search(query, k)
        ]

    def schema_prompt(self) -> str:
        """Every table and column as plain text. Used by the single-prompt baseline."""
        lines = []
        for table in self.tables.values():
            lines.append(f"Table {config.ANALYTICS_SCHEMA}.{table.name} ({table.row_count:,} rows): {table.description}")
            for column in table.columns:
                values = f" Values: {', '.join(column.values)}." if column.values is not None else ""
                lines.append(f"  - {column.name} {column.type}: {column.description}{values}")
            lines.append("")
        return "\n".join(lines).strip()
