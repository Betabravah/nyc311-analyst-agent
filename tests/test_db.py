import duckdb
import pytest

from analyst_agent.db import QueryFailed, QueryRejected, connect


def test_connection_cannot_write_even_without_the_sql_checks(db_path):
    con = connect(db_path)
    for statement in (
        "create table analytics.t as select 1",
        "delete from analytics.dim_agency",
        "drop table analytics.dim_agency",
    ):
        with pytest.raises(duckdb.Error):
            con.execute(statement)
    assert con.execute("select count(*) from dim_agency").fetchone()[0] == 3


def test_connection_cannot_read_files_or_be_reconfigured(db_path, tmp_path):
    secret = tmp_path / "secret.csv"
    secret.write_text("a\n1\n")
    con = connect(db_path)
    with pytest.raises(duckdb.Error):
        con.execute(f"select * from read_csv('{secret}')")
    with pytest.raises(duckdb.Error):
        con.execute("set enable_external_access = true")


def test_run_returns_columns_and_rows(runner):
    result = runner.run("select agency_code from dim_agency order by 1")
    assert result.columns == ["agency_code"]
    assert result.rows == [["DSNY"], ["HPD"], ["NYPD"]]
    assert not result.truncated


def test_rows_are_capped(runner):
    result = runner.run("select request_id from fct_service_requests", max_rows=50)
    assert len(result.rows) == 50
    assert result.truncated
    assert "truncated" in result.to_dict()


def test_values_are_json_serializable(runner):
    import json

    result = runner.run("select created_date, created_at, resolution_hours, is_closed, 1.5::decimal(4,1) from fct_service_requests limit 3")
    json.dumps(result.to_dict())


def test_guardrail_rejections_and_database_errors_are_distinct(runner):
    with pytest.raises(QueryRejected):
        runner.run("drop table dim_agency")
    with pytest.raises(QueryFailed) as error:
        runner.run("select no_such_column from dim_agency")
    assert "EXPLAIN" not in str(error.value)


def test_cartesian_join_needs_approval(runner):
    sql = "select count(*) from fct_service_requests a, fct_service_requests b"
    assert runner.approval_reason(sql) is not None
    with pytest.raises(QueryRejected, match="not approved"):
        runner.run(sql)
    assert runner.run(sql, approved=True).rows == [[360_000]]


def test_ordinary_joins_and_single_row_cross_joins_do_not_need_approval(runner):
    assert runner.approval_reason(
        "select b.borough_name, count(*) from fct_service_requests f join dim_borough b using (borough_id) group by 1"
    ) is None
    assert runner.approval_reason(
        "select count(*) * 100.0 / t.total from fct_service_requests f, "
        "(select count(*) as total from fct_service_requests) t group by t.total"
    ) is None


def test_slow_queries_are_stopped(runner):
    # A four-way cartesian join of 600 rows is about 130 billion row combinations.
    with pytest.raises(QueryFailed, match="stopped after"):
        runner.run(
            "select count(*) from fct_service_requests a, fct_service_requests b, "
            "fct_service_requests c, fct_service_requests d",
            approved=True,
            timeout=0.3,
        )
    # The connection is still usable afterwards.
    assert runner.run("select count(*) from dim_agency").rows == [[3]]
