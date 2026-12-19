-- Generated from OSI dataset 'customers' (source RETAIL_DB.PUBLIC.CUSTOMERS)
select
    customer_id as customer_id,
    full_name as customer_name,
    region as region,
    segment as segment,
    is_test as is_test,
    signup_date as signup_date
from {{ source('raw', 'customers') }}
