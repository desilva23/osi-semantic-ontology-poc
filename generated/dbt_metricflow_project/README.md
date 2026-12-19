# retail_semantic_layer

Generated from the OSI model `retail_semantic_view` by osi_poc/dbt_metricflow.py.

Local run (DuckDB):

```bash
export RETAIL_RAW_DB=/path/to/retail.duckdb DBT_PROFILES_DIR=.
dbt build --vars '{source_database: raw, source_schema: main}'
mf query --metrics net_revenue --group-by customers__region
```

For Snowflake, point profiles.yml at Snowflake and drop the vars (sources default to RETAIL_DB.PUBLIC). The time spine SQL uses DuckDB's range(); swap it for dbt.date_spine on other warehouses.
