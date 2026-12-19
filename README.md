# OSI Semantic Ontology POC

**Define business meaning once, in an Open Semantic Interchange (OSI) file, and make every
consumer use it: SQL, a knowledge graph and an AI agent.**

OSI is a vendor-neutral, YAML-based standard for semantic models (datasets, relationships,
metrics, synonyms and AI context). It is now incubating at Apache as **Apache Ossie**
([github.com/apache/ossie](https://github.com/apache/ossie)).

## What the demo shows

| Tab | What it proves |
|---|---|
| **Overview** | Summing the raw `gross_amount` column overstates Q3 revenue about 100×. The governed `net_revenue` gives the right number. |
| **1 · OSI Semantic Model** | The model file, checked for valid structure and references, with every metric test-compiled against the database. |
| **2 · Ontology** | The same file turned into an RDF/OWL knowledge graph: business concepts, relationships, rule-defined subclasses (TestCustomer, ReturnedOrder…), what each metric excludes, a synonym glossary and SPARQL. |
| **3 · Metric Explorer** | Pick metrics and dimensions with no AI; the compiler writes correct SQL from the model. |
| **4 · Ask the Agent** | A Groq LLM that can only answer through the semantic layer, with every tool call and generated SQL shown. |
| **5 · Naive vs Governed** | The same LLM writing raw text-to-SQL vs answering through OSI, side by side. |
| **6 · Snowflake ↔ OSI** | A second model, written as a **Snowflake semantic view**, converted to OSI: the converted model is valid, all 7 metrics give identical numbers to the hand-written OSI model, Snowflake → OSI → Snowflake comes back with 0 differences, and the OSI model exports to Snowflake with every lossy point reported. |
| **7 · Snowflake → OSI → dbt** | **One semantic model to another:** the Snowflake semantic view becomes a dbt MetricFlow project via OSI, and the real dbt computes the same numbers (112/112). |

## From one semantic model to another: Snowflake → OSI → dbt MetricFlow

Tab 7 takes the Snowflake semantic view, converts it to OSI, and converts the OSI model into a
**dbt project with a MetricFlow semantic layer** (dbt 1.12 "latest" spec), with
`osi_poc/dbt_metricflow.py`.

The generated project is committed in `generated/dbt_metricflow_project/`. It was built and
queried with the **real dbt-core 1.12.8 + MetricFlow 0.16.0** on DuckDB:

* `dbt build`: 6 models, all pass
* `mf validate-configs`: 0 errors, 0 warnings
* `mf query`: all 7 metrics × 4 breakdowns, **112 / 112 values equal the OSI results**

The evidence is in `semantic/dbt_metricflow_verification.json`. To rerun it:

```bash
uv venv /tmp/dbtenv --python 3.12
```

```bash
uv pip install "dbt-metricflow[dbt-duckdb]" --python /tmp/dbtenv/bin/python
```

```bash
DBT_BIN=/tmp/dbtenv/bin uv run python scripts/verify_dbt_metricflow.py
```

What the conversion has to solve: a MetricFlow metric aggregates columns of **one** model, but
revenue uses `orders`, `fx_rates` and `customers`. The official Ossie dbt converter drops such
metrics. This one generates an `orders_enriched` dbt model that joins in exactly the columns the
metrics need (many-to-one only, so no double counting) and defines the metrics on it. Metrics
that combine aggregates become MetricFlow **ratio** metrics that reuse the simple ones.

| Snowflake | OSI | dbt MetricFlow |
|---|---|---|
| table + `base_table` | dataset + `source` | source + `stg_*` model |
| dimension / time_dimension | field (`is_time`) | column `dimension: categorical / time` |
| primary key, relationship | `primary_key`, relationship | column `entity: primary / foreign` |
| metric across tables | model-level metric | simple metric on generated `orders_enriched` |
| derived `a / b` metric | inlined expression | `ratio` metric |
| synonyms | `ai_context.synonyms` | `config.meta.synonyms` |

## Interchange: two semantic models

| File | Role |
|---|---|
| `semantic/retail.osi.yaml` | Hand-written OSI model (the governed source used by tabs 1–5) |
| `semantic/retail_snowflake_semantic_view.yaml` | The same definitions as a Snowflake semantic view (YAML form for `SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML`) |

`osi_poc/snowflake.py` converts in both directions:

| Snowflake semantic view | OSI |
|---|---|
| `tables[]`, `base_table` | `datasets[]`, `source` |
| `dimensions`, `time_dimensions`, `facts` | `fields` (`dimension.is_time`) |
| table-level `metrics` | model-level `metrics` |
| view-level derived metrics (`orders.net_revenue / orders.order_count`) | metrics with the referenced metrics **inlined**, since OSI metrics can't reference other metrics |
| `access_modifier: private_access` | `extended_metadata.hidden` |
| `relationships` `left_table`/`right_table` | `relationships` `from`/`to`, `ManyToOne` |
| `synonyms`, `module_custom_instructions` | `ai_context` |
| `sample_values`, `is_enum`, `filters`, `verified_queries`, exact `data_type`, fact vs dimension | `nonportable_extensions` with `vendor_name: SNOWFLAKE` |

Keeping the Snowflake-only details in `nonportable_extensions` makes Snowflake → OSI → Snowflake
lossless, while other OSI tools can ignore them. Going the other way, OSI → Snowflake reports what
Snowflake can't hold (column-level AI instructions, relationship `ai_context`, the ontology extension).

The mapping follows the official converter in
[apache/ossie-converters/snowflake](https://github.com/apache/ossie-converters/tree/main/snowflake)
(`uv run ossie-snowflake snowflake-to-ossie -i view.yaml -o model.yaml`). This POC has its own
copy so the demo runs anywhere without that checkout. The Snowflake YAML has not been loaded
into a live Snowflake account. For production, use the official converter and test there.

## Architecture

```
semantic/retail.osi.yaml  (OSI / Ossie 0.3.0.dev0)
        │
        ├── osi_poc/validate.py   structure + references + compile check
        ├── osi_poc/compiler.py   metric × dimension × filter  ──►  DuckDB SQL (parameterised)
        ├── osi_poc/ontology.py   RDF/OWL graph (rdflib) ──► glossary search, SPARQL
        └── osi_poc/agent.py      Groq tool-calling agent:
                                  search_glossary → describe_metric → query_metrics
```

The data is synthetic (`data/generate_data.py`) and contains deliberate traps:
* orders in **USD, EUR, GBP and INR** (they must be converted with `fx_rates`)
* **returned and cancelled** orders (they are not revenue)
* **discounts** (net vs gross)
* **QA test accounts** placing huge fake orders (they must be excluded)

The OSI model encodes all of these, so anything that reads it gets them right.

## Stack

| Layer | Tool |
|---|---|
| Semantic model | OSI / Apache Ossie YAML |
| Database | DuckDB |
| Ontology | rdflib (RDF, OWL, SKOS, SPARQL) |
| LLM | Groq (`openai/gpt-oss-120b` by default; set `GROQ_MODEL` to change) |
| UI | Streamlit + pyvis |

## Run it

Requires [uv](https://docs.astral.sh/uv/).

```bash
uv sync
```

```bash
uv run python data/generate_data.py
```

```bash
cp .env.example .env   # then paste your key from https://console.groq.com/keys
```

```bash
uv run streamlit run app.py
```

Tabs 1 to 3 work without a Groq key.

Other checks:

```bash
uv run python -m osi_poc.validate
```

```bash
uv run pytest
```

## 5-minute demo script

1. **Overview (30s).** "Ask three tools for revenue and you get three answers. Here, summing the
   raw column is about 100× off: INR amounts, returns, discounts and test accounts are all mixed in."
2. **OSI model (1 min).** Open `net_revenue` in the YAML: its definition, synonyms and AI context
   all sit in one vendor-neutral file. Point at the validation banner.
3. **Ontology (1 min).** The same file as a knowledge graph. Hover over *Net Revenue* and show the red
   *excludes* edges to TestCustomer, ReturnedOrder and CancelledOrder. Type "GMV" or "geography" in the
   glossary. Run the *impact analysis* SPARQL: "which metrics break if `orders.status` changes?"
4. **Naive vs Governed (2 min).** Ask *"What were total sales in Q3 2026?"*. The naive bot usually
   sums `gross_amount` across currencies. The governed agent resolves "sales" to `net_revenue`
   through the ontology and explains what it excluded. Expand the tool calls to show the SQL.
5. **Interchange (1 min).** Tab 6: the Snowflake team's semantic view converts to OSI and gives
   identical numbers (7/7), and converts back with 0 differences. Point out the derived metrics
   that had to be inlined and the details carried in `nonportable_extensions`.
6. **Snowflake → OSI → dbt (1 min).** Tab 7: three files side by side. Show `orders_enriched.sql`
   (why MetricFlow needs it) and the 112/112 proof from the real dbt run.
7. **Close (30s).** "Because OSI is an open standard, definitions move between Snowflake, dbt,
   Salesforce/Tableau and others instead of being rebuilt in each one."

## Notes and limits

* The model targets the Ossie **0.3.0.dev0** draft (the current main branch). The last released
  version is 0.1.1. Before taking this further, run the official validator
  (`uv run validation/validate.py <file>` in the Ossie repo) and pin a released version.
* `validate.py` checks the parts of the spec this POC uses. It does not replace the official
  JSON schema.
* Ontology semantics that the portable spec does not cover (business concept names, subclasses
  defined by rules, metric exclusions) live in `nonportable_extensions` under `ONTOLOGY_POC`.
  Other OSI tools can safely ignore them.
* The compiler supports model-scoped metrics over a many-to-one join graph. It always picks the
  fact table as the base so joins never double count.
* The naive bot runs model-written SQL on a **read-only** connection, allows only one
  `SELECT`/`WITH` statement, and caps results at 1,000 rows.
* Conversion to formats other than Snowflake (dbt, Databricks, Tableau…) uses the official
  converters in [apache/ossie-converters](https://github.com/apache/ossie-converters). They are
  not wired in here.
