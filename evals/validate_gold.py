"""Check every gold query: it must pass the guardrails, run, and return a real answer.

    python evals/validate_gold.py            # summary
    python evals/validate_gold.py --show     # also print each gold answer

Run this after changing questions.yaml or rebuilding the warehouse.
"""
from __future__ import annotations

import argparse
import sys

from harness import QueryFailed, QueryRejected, Warehouse, load_cases


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--show", action="store_true", help="print each gold answer")
    args = parser.parse_args()

    warehouse = Warehouse()
    problems = 0
    cases = load_cases("questions")
    for case in cases:
        try:
            rows = warehouse.rows(case.sql)
        except (QueryRejected, QueryFailed) as exc:
            problems += 1
            print(f"{case.id}  FAILED  {str(exc).splitlines()[0]}")
            continue
        issue = ""
        if not rows:
            issue = "returns no rows"
        elif all(value is None for row in rows for value in row):
            issue = "returns only nulls"
        if issue:
            problems += 1
            print(f"{case.id}  PROBLEM  {issue}")
        if args.show:
            preview = "; ".join(", ".join(str(v) for v in row) for row in rows[:9])
            print(f"{case.id} [{case.difficulty:6}] {case.question}\n      -> {preview}")

    print(f"\n{len(cases)} gold queries checked, {problems} with problems.")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
