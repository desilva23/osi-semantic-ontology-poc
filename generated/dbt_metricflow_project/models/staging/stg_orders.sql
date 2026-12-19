-- Generated from OSI dataset 'orders' (source RETAIL_DB.PUBLIC.ORDERS)
select
    order_id as order_id,
    customer_id as customer_id,
    product_id as product_id,
    status as status,
    channel as channel,
    currency as currency,
    status = 'completed' as is_completed,
    status = 'returned' as is_returned,
    order_date as order_date,
    quantity as quantity,
    gross_amount as gross_amount,
    discount_amount as discount_amount,
    CASE WHEN status = 'completed' THEN gross_amount - discount_amount ELSE 0 END as recognized_amount
from {{ source('raw', 'orders') }}
