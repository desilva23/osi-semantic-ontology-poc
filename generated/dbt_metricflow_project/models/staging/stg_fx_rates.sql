-- Generated from OSI dataset 'fx_rates' (source RETAIL_DB.PUBLIC.FX_RATES)
select
    currency as currency,
    usd_rate as usd_rate
from {{ source('raw', 'fx_rates') }}
