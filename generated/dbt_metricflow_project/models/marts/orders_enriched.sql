-- Generated: orders plus the columns its OSI metrics read from related datasets
select
    orders.*,
    customers.is_test as customers_is_test,
    fx_rates.usd_rate as fx_rates_usd_rate
from {{ ref('stg_orders') }} as orders
left join {{ ref('stg_customers') }} as customers on orders.customer_id = customers.customer_id
left join {{ ref('stg_fx_rates') }} as fx_rates on orders.currency = fx_rates.currency
