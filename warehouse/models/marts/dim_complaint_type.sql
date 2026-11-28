with complaint_types as (

    select distinct complaint_type
    from {{ ref('stg_nyc311__service_requests') }}

),

categorized as (

    select
        complaint_type,
        case
            when complaint_type ilike 'Noise%'
                then 'Noise'
            when complaint_type in (
                    'Illegal Parking', 'Blocked Driveway', 'Abandoned Vehicle', 'Derelict Vehicles',
                    'Traffic', 'For Hire Vehicle Complaint', 'Taxi Complaint'
                 )
                then 'Vehicles & Parking'
            -- HPD and DOB spell the same type in different cases ('PLUMBING', 'Plumbing').
            when upper(complaint_type) in (
                    'HEAT/HOT WATER', 'PLUMBING', 'PAINT/PLASTER', 'UNSANITARY CONDITION', 'WATER LEAK',
                    'DOOR/WINDOW', 'ELECTRIC', 'FLOORING/STAIRS', 'APPLIANCE', 'GENERAL', 'SAFETY',
                    'ELEVATOR', 'GENERAL CONSTRUCTION/PLUMBING', 'BUILDING/USE', 'LEAD',
                    'INDOOR AIR QUALITY', 'MAINTENANCE OR FACILITY'
                 )
                then 'Housing & Buildings'
            when complaint_type in (
                    'Street Condition', 'Street Light Condition', 'Traffic Signal Condition',
                    'Sidewalk Condition', 'Curb Condition', 'Highway Condition', 'Obstruction',
                    'Root/Sewer/Sidewalk Condition'
                 )
                or complaint_type ilike 'Street Sign%'
                then 'Streets & Sidewalks'
            when complaint_type in (
                    'Dirty Condition', 'Missed Collection', 'Illegal Dumping', 'Rodent', 'Graffiti',
                    'Residential Disposal Complaint', 'Dead Animal', 'Street Sweeping Complaint',
                    'Litter Basket Request', 'Illegal Posting'
                 )
                then 'Sanitation & Pests'
            when complaint_type ilike 'Water %' or complaint_type ilike 'Sewer%' or complaint_type = 'Air Quality'
                then 'Water, Sewer & Air'
            when complaint_type ilike '%Tree%'
                or complaint_type in ('Violation of Park Rules', 'Animal in a Park')
                then 'Parks & Trees'
            when complaint_type in ('Encampment', 'Homeless Person Assistance', 'Panhandling')
                then 'Homelessness'
            else 'Other'
        end as complaint_category
    from complaint_types

)

select
    cast(row_number() over (order by complaint_type) as integer) as complaint_type_id,
    complaint_type,
    complaint_category
from categorized
