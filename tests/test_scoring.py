import datetime as dt
from decimal import Decimal

from analyst_agent.scoring import score


def test_identical_results_match():
    assert score([("Brooklyn", 10)], [("Brooklyn", 10)]).correct


def test_extra_predicted_columns_are_allowed():
    assert score([("Brooklyn",)], [("Brooklyn", 639280, 31.8)]).correct


def test_missing_columns_are_not():
    assert not score([("Brooklyn", 639280)], [("Brooklyn",)]).correct


def test_row_count_must_match():
    assert not score([("Brooklyn",)], [("Brooklyn",), ("Queens",)]).correct


def test_row_order_is_ignored_unless_asked_for():
    gold = [("A", 3), ("B", 2), ("C", 1)]
    shuffled = [("C", 1), ("A", 3), ("B", 2)]
    assert score(gold, shuffled).correct
    assert not score(gold, shuffled, ordered=True).correct
    assert score(gold, list(gold), ordered=True).correct


def test_column_order_is_ignored():
    assert score([("Bronx", 5), ("Queens", 7)], [(7, "Queens"), (5, "Bronx")]).correct


def test_values_must_line_up_row_by_row():
    # Same values in each column, attached to the wrong rows.
    assert not score([("Bronx", 5), ("Queens", 7)], [("Bronx", 7), ("Queens", 5)]).correct


def test_unrounded_numbers_match_rounded_gold():
    assert score([(37.4,)], [(37.4449,)]).correct
    assert score([(37.4,)], [(Decimal("37.40"),)]).correct
    assert not score([(37.4,)], [(37.6,)]).correct


def test_a_fraction_is_not_a_percentage():
    assert not score([(37.4,)], [(0.374,)]).correct


def test_counts_must_be_exact():
    assert not score([(1000,)], [(1001,)]).correct
    assert score([(1000,)], [(1000.0,)]).correct


def test_text_is_case_and_whitespace_insensitive():
    assert score([("HEAT/HOT WATER",)], [(" Heat/Hot Water ",)]).correct


def test_dates_match_across_types():
    day = dt.date(2026, 7, 4)
    assert score([(day,)], [(dt.datetime(2026, 7, 4),)]).correct
    assert score([(day,)], [("2026-07-04",)]).correct
    assert score([(dt.datetime(2026, 7, 4, 13, 5, 9),)], [("2026-07-04T13:05:09",)]).correct


def test_nulls_only_match_nulls():
    assert score([(None,)], [(None,)]).correct
    assert not score([(None,)], [(0,)]).correct


def test_empty_results():
    assert score([], []).correct
    assert not score([], [(1,)]).correct
