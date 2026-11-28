-- resolution_hours must be non-negative and present only on closed requests.
select request_id
from {{ ref('fct_service_requests') }}
where resolution_hours < 0
   or (resolution_hours is not null and not is_closed)
