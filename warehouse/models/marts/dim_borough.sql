with boroughs as (

    select distinct borough_name
    from {{ ref('stg_nyc311__service_requests') }}

)

select
    cast(row_number() over (order by boroughs.borough_name) as integer) as borough_id,
    boroughs.borough_name,
    cast(population.population_2020 as bigint)                          as population_2020
from boroughs
left join {{ ref('borough_population') }} as population
    on boroughs.borough_name = population.borough_name
