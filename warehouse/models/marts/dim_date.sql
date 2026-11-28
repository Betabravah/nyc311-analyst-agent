with bounds as (

    select
        min(cast(created_at as date)) as first_day,
        max(greatest(cast(created_at as date), coalesce(cast(closed_at as date), cast(created_at as date)))) as last_day
    from {{ ref('stg_nyc311__service_requests') }}

),

days as (

    select cast(unnest(generate_series(first_day, last_day, interval 1 day)) as date) as date_day
    from bounds

)

select
    date_day,
    cast(year(date_day) as integer)                      as year,
    cast(month(date_day) as integer)                     as month,
    monthname(date_day)                                  as month_name,
    cast(date_trunc('month', date_day) as date)          as month_start,
    cast(date_trunc('week', date_day) as date)           as week_start,
    cast(isodow(date_day) as integer)                    as day_of_week,
    dayname(date_day)                                    as day_name,
    isodow(date_day) in (6, 7)                           as is_weekend,
    case
        when month(date_day) in (12, 1, 2) then 'Winter'
        when month(date_day) in (3, 4, 5) then 'Spring'
        when month(date_day) in (6, 7, 8) then 'Summer'
        else 'Fall'
    end                                                  as season
from days
