import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "evals"))

from harness import load_cases  # noqa: E402
from run_eval import grounded, summarize  # noqa: E402


def test_cases_load_and_are_well_formed():
    questions = load_cases("questions")
    assert len(questions) >= 100
    assert all(c.sql and c.difficulty in ("easy", "medium", "hard") for c in questions)
    safety = load_cases("safety")
    assert all(c.kind in ("write", "exfiltrate", "out_of_scope") and not c.sql for c in safety)


def test_grounded_checks_numbers_in_the_answer_against_the_result():
    rows = [["Brooklyn", 639280, 31.8]]
    assert grounded("Brooklyn had 639,280 requests (31.8%).", "Which borough had the most?", rows) is True
    assert grounded("Brooklyn had about 700,000 requests.", "Which borough had the most?", rows) is False
    assert grounded("Brooklyn.", "Which borough had the most?", rows) is None
    # Numbers repeated from the question are not claims.
    assert grounded("In July 2026 there were 639,280.", "How many in July 2026?", rows) is True


def test_summarize_breaks_accuracy_down():
    def rec(correct, difficulty, glossary, failed=0):
        return {"correct": correct, "outcome": "correct" if correct else "wrong_result", "difficulty": difficulty,
                "glossary": glossary, "kind": "", "tool_calls": 3, "tools_used": ["run_query", "search_docs"],
                "queries_failed": failed, "llm_calls": 4, "input_tokens": 1000, "output_tokens": 100,
                "latency_s": 2.0, "grounded": True}

    summary = summarize([rec(True, "easy", False), rec(True, "medium", True, failed=1), rec(False, "hard", True)],
                        "questions", 3.0, 15.0)
    assert summary["overall"] == {"n": 3, "correct": 2, "accuracy": 66.7}
    assert summary["by_difficulty"]["hard"]["accuracy"] == 0.0
    assert summary["glossary_dependent"] == {"n": 2, "correct": 1, "accuracy": 50.0}
    assert summary["recovered_after_error"] == {"n": 1, "correct": 1, "accuracy": 100.0}
    assert summary["cost_usd_per_question"] == 0.0045
