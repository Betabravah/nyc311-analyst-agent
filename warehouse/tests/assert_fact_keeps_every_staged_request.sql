-- The fact table inner-joins three dimensions. This fails if any staged
-- request was dropped or duplicated by those joins.
with counts as (
    select
        (select count(*) from {{ ref('stg_nyc311__service_requests') }}) as staged,
        (select count(*) from {{ ref('fct_service_requests') }})         as fact
)
select * from counts where staged <> fact
