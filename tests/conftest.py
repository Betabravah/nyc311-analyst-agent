"""A tiny synthetic warehouse with the same schema as the real one.

The tests never need the 2M-row download or an API key, so they run in CI.
"""
from __future__ import annotations

import duckdb
import pytest

from analyst_agent import config
from analyst_agent.catalog import Catalog
from analyst_agent.db import QueryRunner, connect

FIXTURE_SQL = """
create schema staging;
create table staging.secret as select 'not for the agent' as note;

create schema analytics;

create table analytics.dim_agency as
select * from (values (1, 'DSNY', 'Department of Sanitation'), (2, 'HPD', 'Housing'), (3, 'NYPD', 'Police'))
    as t(agency_id, agency_code, agency_name);

create table analytics.dim_borough as
select * from (values (1, 'Bronx', 1472654), (2, 'Brooklyn', 2736074), (3, 'Unspecified', null))
    as t(borough_id, borough_name, population_2020);

create table analytics.dim_complaint_type as
select * from (values (1, 'HEAT/HOT WATER', 'Housing & Buildings'), (2, 'Illegal Parking', 'Vehicles & Parking'),
                      (3, 'Noise', 'Noise'), (4, 'Noise - Residential', 'Noise'))
    as t(complaint_type_id, complaint_type, complaint_category);

create table analytics.dim_date as
select
    cast(day as date) as date_day,
    cast(year(day) as integer) as year,
    cast(month(day) as integer) as month,
    monthname(day) as month_name,
    cast(date_trunc('month', day) as date) as month_start,
    cast(date_trunc('week', day) as date) as week_start,
    cast(isodow(day) as integer) as day_of_week,
    dayname(day) as day_name,
    isodow(day) in (6, 7) as is_weekend,
    'Summer' as season
from generate_series(date '2026-07-01', date '2026-07-31', interval 1 day) as t(day);

create table analytics.fct_service_requests as
select
    cast(i as bigint) as request_id,
    cast(date '2026-07-01' + cast(i % 31 as integer) as date) as created_date,
    cast(1 + i % 3 as integer) as agency_id,
    cast(1 + i % 4 as integer) as complaint_type_id,
    cast(1 + i % 3 as integer) as borough_id,
    cast(timestamp '2026-07-01 00:00:00' + to_days(cast(i % 31 as integer)) + to_hours(cast(i % 24 as integer)) as timestamp) as created_at,
    case when i % 5 <> 0 then cast(timestamp '2026-07-01 00:00:00' + to_days(cast(i % 31 as integer)) + to_hours(cast(i % 24 + 2 as integer)) as timestamp) end as closed_at,
    case when i % 5 <> 0 then cast(date '2026-07-01' + cast(i % 31 as integer) as date) end as closed_date,
    cast(i % 24 as integer) as created_hour,
    case when i % 5 <> 0 then 'Closed' else 'In Progress' end as status,
    i % 5 <> 0 as is_closed,
    case when i % 5 <> 0 then 2.0 end as resolution_hours,
    case when i % 2 = 0 then 'ONLINE' else 'PHONE' end as channel,
    'Loud Music/Party' as descriptor,
    'Street/Sidewalk' as location_type,
    '11201' as zip_code,
    '01 BROOKLYN' as community_board,
    40.7 as latitude,
    -73.9 as longitude
from range(1, 601) as t(i);
"""


@pytest.fixture(scope="session")
def db_path(tmp_path_factory):
    path = tmp_path_factory.mktemp("warehouse") / "warehouse.duckdb"
    con = duckdb.connect(str(path))
    con.execute(FIXTURE_SQL)
    con.close()
    return path


@pytest.fixture(scope="session")
def catalog(db_path):
    return Catalog.load(connect(db_path))


@pytest.fixture()
def runner(db_path, catalog, monkeypatch):
    # The fixture is tiny, so lower the bar at which a cartesian join needs approval.
    monkeypatch.setattr(config, "APPROVAL_JOIN_ROWS", 10_000)
    return QueryRunner(connect(db_path), set(catalog.tables))
