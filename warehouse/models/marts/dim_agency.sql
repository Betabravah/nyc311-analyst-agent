with agencies as (

    select
        agency_code,
        -- An agency code occasionally carries more than one spelling of its name.
        mode(agency_name) as agency_name
    from {{ ref('stg_nyc311__service_requests') }}
    group by agency_code

)

select
    cast(row_number() over (order by agency_code) as integer) as agency_id,
    agency_code,
    agency_name
from agencies
