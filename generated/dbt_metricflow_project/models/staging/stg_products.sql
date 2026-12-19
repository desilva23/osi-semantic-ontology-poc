-- Generated from OSI dataset 'products' (source RETAIL_DB.PUBLIC.PRODUCTS)
select
    product_id as product_id,
    product_name as product_name,
    category as category,
    list_price_usd as list_price_usd
from {{ source('raw', 'products') }}
