"""Execution-accuracy scoring: does the predicted SQL return the gold result?

The comparison is on result sets, not SQL text, so any query that produces the
right answer counts. It is deliberately tolerant about presentation and strict
about content:

- Column names are ignored, and extra columns in the prediction are allowed, as
  long as every gold column is matched by some predicted column.
- Row order is ignored unless the question asks for an order (`ordered`).
- Numbers match within a small tolerance, so 37.4 equals 37.44 (the gold SQL
  rounds to one decimal place; a prediction that did not round is still right).
- Text is compared case-insensitively after trimming.
- The number of rows must match exactly. Returning all five boroughs when asked
  for the top one is wrong.
"""
from __future__ import annotations

import datetime as dt
import decimal
import itertools
import math
from dataclasses import dataclass

NUMERIC_TOLERANCE = 0.051
MAX_COLUMN_MAPPINGS = 500


@dataclass(frozen=True)
class Score:
    correct: bool
    reason: str


def normalize(value):
    """Map a database value to None, a float, or a comparable string."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float, decimal.Decimal)):
        number = float(value)
        return None if math.isnan(number) else number
    if isinstance(value, dt.datetime):
        if value.time() == dt.time(0, 0):
            return value.date().isoformat()
        return value.replace(microsecond=0).isoformat(sep=" ")
    if isinstance(value, (dt.date, dt.time)):
        return value.isoformat()
    text = str(value).strip().casefold()
    # A timestamp returned as text should equal the same timestamp returned as a value.
    if len(text) >= 19 and text[10:11] in ("t", " ") and text[4:5] == "-":
        text = text[:10] if text[11:19] == "00:00:00" else f"{text[:10]} {text[11:19]}"
    return text


def cells_equal(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    if isinstance(a, float) and isinstance(b, float):
        if a.is_integer() and b.is_integer():
            return a == b
        return abs(a - b) <= max(NUMERIC_TOLERANCE, 1e-6 * abs(b))
    return a == b


def _sort_key(cell):
    if cell is None:
        return (0, 0.0, "")
    if isinstance(cell, float):
        return (1, cell, "")
    return (2, 0.0, cell)


def _columns_match(gold_column: list, predicted_column: list) -> bool:
    return all(
        cells_equal(g, p)
        for g, p in zip(sorted(gold_column, key=_sort_key), sorted(predicted_column, key=_sort_key))
    )


def _rows_match(gold_rows: list[tuple], predicted_rows: list[tuple], ordered: bool) -> bool:
    def same(g: tuple, p: tuple) -> bool:
        return all(cells_equal(a, b) for a, b in zip(g, p))

    if ordered:
        return all(same(g, p) for g, p in zip(gold_rows, predicted_rows))
    remaining = list(predicted_rows)
    for gold_row in gold_rows:
        for index, predicted_row in enumerate(remaining):
            if same(gold_row, predicted_row):
                del remaining[index]
                break
        else:
            return False
    return True


def score(gold_rows: list, predicted_rows: list, ordered: bool = False) -> Score:
    gold = [tuple(normalize(v) for v in row) for row in gold_rows]
    predicted = [tuple(normalize(v) for v in row) for row in predicted_rows]

    if len(gold) != len(predicted):
        return Score(False, f"expected {len(gold)} rows, got {len(predicted)}")
    if not gold:
        return Score(True, "both results are empty")

    gold_width, predicted_width = len(gold[0]), len(predicted[0])
    if predicted_width < gold_width:
        return Score(False, f"expected at least {gold_width} columns, got {predicted_width}")

    gold_columns = [[row[j] for row in gold] for j in range(gold_width)]
    predicted_columns = [[row[k] for row in predicted] for k in range(predicted_width)]
    candidates = [
        [k for k in range(predicted_width) if _columns_match(gold_columns[j], predicted_columns[k])]
        for j in range(gold_width)
    ]
    if any(not options for options in candidates):
        missing = [j + 1 for j, options in enumerate(candidates) if not options]
        return Score(False, f"no predicted column has the values of gold column(s) {missing}")

    # Every gold column has at least one look-alike. Check that some assignment
    # of distinct predicted columns lines the values up row by row as well.
    mappings = itertools.islice(itertools.product(*candidates), MAX_COLUMN_MAPPINGS)
    for mapping in mappings:
        if len(set(mapping)) < gold_width:
            continue
        projected = [tuple(row[k] for k in mapping) for row in predicted]
        if _rows_match(gold, projected, ordered):
            return Score(True, "match")
    if ordered:
        return Score(False, "the values are right but the rows are in the wrong order or misaligned")
    return Score(False, "the column values are right but they do not line up row by row")
