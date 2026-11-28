with source as (

    select * from {{ source('nyc_open_data', 'service_requests') }}

),

deduplicated as (

    -- The API can return a request twice if it is updated between page fetches.
    select *
    from source
    qualify row_number() over (partition by unique_key order by closed_date desc nulls last) = 1

),

renamed as (

    select
        cast(unique_key as bigint)                          as request_id,
        cast(created_date as timestamp)                     as created_at,
        cast(closed_date as timestamp)                      as closed_at,

        upper(trim(agency))                                 as agency_code,
        trim(agency_name)                                   as agency_name,

        trim(complaint_type)                                as complaint_type,
        nullif(trim(descriptor), '')                        as descriptor,
        nullif(trim(location_type), '')                     as location_type,
        coalesce(nullif(trim(status), ''), 'Unspecified')   as status,

        case upper(trim(borough))
            when 'BRONX' then 'Bronx'
            when 'BROOKLYN' then 'Brooklyn'
            when 'MANHATTAN' then 'Manhattan'
            when 'QUEENS' then 'Queens'
            when 'STATEN ISLAND' then 'Staten Island'
            else 'Unspecified'
        end                                                 as borough_name,

        case
            when regexp_matches(trim(incident_zip), '^\d{5}$') then trim(incident_zip)
        end                                                 as zip_code,

        -- Real community boards look like "12 MANHATTAN". Placeholders such as
        -- "0 Unspecified" and "Unspecified BRONX" become null.
        case
            when regexp_matches(trim(community_board), '^[0-9]{2} [A-Z ]+$')
                 and trim(community_board) not like '00 %'
            then trim(community_board)
        end                                                 as community_board,

        case
            when upper(trim(open_data_channel_type)) in ('ONLINE', 'PHONE', 'MOBILE', 'OTHER')
            then upper(trim(open_data_channel_type))
            else 'UNKNOWN'
        end                                                 as channel,

        try_cast(latitude as double)                        as latitude,
        try_cast(longitude as double)                       as longitude

    from deduplicated

)

select * from renamed
