# Metrics glossary

Definitions the analytics team uses when answering questions about NYC 311
data. The analyst agent searches this file with its `search_docs` tool, so each
section is written to stand on its own.

Some of these are facts about the data. Others are conventions this project
chose so that a question has one right answer. Conventions are marked as such.

## Request volume
A "request", "service request", "complaint" and "311 call" all mean one row of
`fct_service_requests`. Request volume is `count(*)` of that table. A request is
assigned to a period by the date it was created (`created_date`), never by the
date it was closed, unless the question explicitly asks about closures.

## Data coverage
The warehouse holds requests created from May 1, 2026 through October 31, 2026.
Requests created late in the window may still be open. Do not assume data
exists outside this window.

## Closed and open requests
A request is closed when `is_closed` is true (its status is 'Closed'). Every
other status - 'In Progress', 'Open', 'Assigned', 'Pending', 'Started',
'Unspecified' - counts as open. "Open requests", "unresolved requests" and
"backlog" all mean `is_closed = false`. Do not filter on `status = 'Open'` for
these; that is only one of the open statuses.

## Closure rate
The percentage of requests that are closed: `100.0 * count(*) filter (where
is_closed) / count(*)`, over requests created in the period. Report it on a
0-100 scale rounded to one decimal place.

## Resolution time
How long a request took to close, in hours: the `resolution_hours` column. It is
only defined for closed requests. Rows where `resolution_hours` is null are left
out of resolution-time statistics; do not treat them as zero. "Average" means
the arithmetic mean. "Typical" or "median" means the median. To convert to days,
divide by 24. Round reported hours and days to one decimal place.

## Same-day closure
A request closed on the calendar day it was created: `is_closed` and
`closed_date = created_date`. The same-day closure rate is the percentage of all
requests created in the period that were closed the same day, on a 0-100 scale
rounded to one decimal place.

## Slow request
Convention: a slow request is a closed request that took more than 7 days,
`resolution_hours > 168`. The slow-request rate is the percentage of closed
requests with a known resolution time that were slow.

## Noise complaints
Convention: "noise complaints" means every complaint type in the 'Noise'
category of `dim_complaint_type` (`complaint_category = 'Noise'`). That covers
'Noise - Residential', 'Noise - Street/Sidewalk', 'Noise - Commercial',
'Noise - Vehicle', 'Noise - Park', 'Noise - Helicopter', 'Noise - House of
Worship' and the plain 'Noise' type handled by DEP. Filtering on
`complaint_type = 'Noise'` alone undercounts badly.

## Housing complaints
Convention: "housing complaints" means `complaint_category = 'Housing &
Buildings'`. "Heat complaints" or "heat and hot water complaints" means the
single complaint type 'HEAT/HOT WATER'.

## Parking complaints
Convention: "parking complaints" means the two complaint types 'Illegal
Parking' and 'Blocked Driveway'. The wider 'Vehicles & Parking' category also
includes abandoned vehicles and taxi complaints, and is used only when the
question says "vehicle" or names the category.

## Boroughs and the Unspecified borough
`dim_borough` has the five boroughs and an 'Unspecified' row for requests with
no borough recorded. Convention: comparisons and rankings of boroughs leave out
'Unspecified'. City-wide totals keep every request, including 'Unspecified'.

## Per-capita rate
Requests per 1,000 residents: `1000.0 * count(*) / population_2020`, using
`dim_borough.population_2020` (2020 Census). It is only defined for the five
boroughs. Round to one decimal place.

## Seasons and summer
Seasons are meteorological and come from `dim_date.season`: Summer is June,
July and August; Spring is March to May; Fall is September to November. "Last
summer" or "this summer" means June 1 to August 31, 2026.

## Weekends and weekdays
A request is a weekend request when its created date is a Saturday or Sunday:
`dim_date.is_weekend`. Weekdays are Monday to Friday. Weeks start on Monday
(`dim_date.week_start`).

## Night-time
Convention: night-time requests are those created from 10:00 PM up to but not
including 6:00 AM: `created_hour >= 22 or created_hour < 6`.

## Business hours
Convention: business hours are Monday to Friday, 9:00 AM up to but not
including 5:00 PM: a weekday created date and `created_hour between 9 and 16`.

## Digital channels
Convention: the digital channels are 'ONLINE' and 'MOBILE'. The digital share is
the percentage of all requests, including those with an 'UNKNOWN' channel, that
came through a digital channel, on a 0-100 scale rounded to one decimal place.

## Agencies
Refer to agencies by `dim_agency.agency_code` (for example 'NYPD', 'HPD',
'DSNY', 'DOT', 'DEP', 'DPR') unless the question asks for the full name, which
is `dim_agency.agency_name`.

## Rankings and ties
Convention: "top N" lists are ordered by the metric, largest first, and ties are
broken alphabetically by the name being ranked. A "top N" answer returns exactly
N rows.

## Percentages and rounding
Convention: percentages are reported on a 0-100 scale (37.4, not 0.374) and
rounded to one decimal place. Averages, medians and rates are rounded to one
decimal place. Counts are whole numbers.

## Months
When a question asks for results "by month", return the month name from
`dim_date.month_name` (for example 'July') in calendar order, unless it asks for
something else.
