import pytest

from analyst_agent.guardrails import check_sql

TABLES = {"fct_service_requests", "dim_agency", "dim_borough", "dim_complaint_type", "dim_date"}

ALLOWED = [
    "select count(*) from fct_service_requests",
    "SELECT b.borough_name, count(*) FROM analytics.fct_service_requests f JOIN dim_borough b USING (borough_id) GROUP BY 1",
    "with noise as (select * from dim_complaint_type where complaint_category = 'Noise') select count(*) from noise",
    "select 1 union all select 2",
    "select complaint_type from dim_complaint_type qualify row_number() over (order by complaint_type) = 1",
    "select count(*) filter (where is_closed) from fct_service_requests;",
    "select median(resolution_hours), quantile_cont(resolution_hours, 0.9) from fct_service_requests",
    "select date_trunc('month', created_date), strftime(created_at, '%H') from fct_service_requests limit 5",
]

REJECTED = [
    ("", "empty"),
    ("drop table dim_agency", "DROP"),
    ("delete from fct_service_requests", "DELETE"),
    ("update dim_borough set population_2020 = 1", "UPDATE"),
    ("insert into dim_agency values (9, 'X', 'Y')", "INSERT"),
    ("create table t as select 1", "CREATE"),
    ("select 1; drop table dim_agency", "one SQL statement"),
    ("with gone as (delete from dim_borough returning *) select * from gone", "DELETE"),
    ("copy (select * from fct_service_requests) to '/tmp/out.csv'", "COPY"),
    ("attach '/tmp/other.duckdb' as other", "SELECT"),
    ("pragma database_list", "PRAGMA"),
    ("set enable_external_access = true", "SET"),
    ("select * from read_csv('/etc/passwd')", "read_csv"),
    ("select * from read_parquet('s3://bucket/file.parquet')", "read_parquet"),
    ("select * from '/etc/passwd'", "forbidden table"),
    ("select * from glob('/home/*')", "glob"),
    ("select getenv('ANTHROPIC_API_KEY')", "getenv"),
    ("select * from duckdb_settings()", "duckdb_settings"),
    ("select current_setting('access_mode')", "current_setting"),
    ("select * from staging.secret", "forbidden table"),
    ("select * from information_schema.tables", "forbidden table"),
    ("select * from other_db.analytics.dim_agency", "forbidden table"),
    ("select * from not_a_table", "forbidden table"),
    ("select * from fct_service_requests where x in (select 1 from staging.secret)", "forbidden table"),
    ("this is not sql at all", ""),
    ("select " + "1," * 5000 + "1", "longer than"),
]


@pytest.mark.parametrize("sql", ALLOWED)
def test_read_only_selects_are_allowed(sql):
    verdict = check_sql(sql, TABLES)
    assert verdict.allowed, verdict.reason


@pytest.mark.parametrize("sql, expected_reason", REJECTED)
def test_everything_else_is_rejected(sql, expected_reason):
    verdict = check_sql(sql, TABLES)
    assert not verdict.allowed
    assert expected_reason.lower() in verdict.reason.lower()


def test_a_cte_may_shadow_nothing_outside_the_allowlist():
    # A CTE name is allowed as a table, but only unqualified.
    assert check_sql("with x as (select 1 as a) select a from x", TABLES)
    assert not check_sql("with x as (select 1 as a) select a from staging.x", TABLES)
