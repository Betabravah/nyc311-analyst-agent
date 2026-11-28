with requests as (

    select * from {{ ref('stg_nyc311__service_requests') }}

)

select
    requests.request_id,

    -- dimension keys
    cast(requests.created_at as date)                       as created_date,
    agencies.agency_id,
    complaint_types.complaint_type_id,
    boroughs.borough_id,

    -- timestamps
    requests.created_at,
    requests.closed_at,
    cast(requests.closed_at as date)                        as closed_date,
    cast(hour(requests.created_at) as integer)              as created_hour,

    -- status
    requests.status,
    requests.status = 'Closed'                              as is_closed,

    -- Hours from creation to closure. Null while the request is not closed, and
    -- null for the few records whose closed timestamp precedes the created one.
    case
        when requests.status = 'Closed' and requests.closed_at >= requests.created_at
        then round(date_diff('second', requests.created_at, requests.closed_at) / 3600.0, 2)
    end                                                     as resolution_hours,

    -- degenerate dimensions
    requests.channel,
    requests.descriptor,
    requests.location_type,
    requests.zip_code,
    requests.community_board,
    requests.latitude,
    requests.longitude

from requests
inner join {{ ref('dim_agency') }} as agencies
    on requests.agency_code = agencies.agency_code
inner join {{ ref('dim_complaint_type') }} as complaint_types
    on requests.complaint_type = complaint_types.complaint_type
inner join {{ ref('dim_borough') }} as boroughs
    on requests.borough_name = boroughs.borough_name
