# OSI Semantic Ontology POC

**Define business meaning once, in an Open Semantic Interchange (OSI) file, and make every
consumer use it: SQL, a knowledge graph and an AI agent.**

OSI is a vendor-neutral, YAML-based standard for semantic models (datasets, relationships,
metrics, synonyms and AI context). It is now incubating at Apache as **Apache Ossie**
([github.com/apache/ossie](https://github.com/apache/ossie)).

## The app

A Next.js site with a Python API, deployed together on Vercel. Eight sheets tell the story in
order; **Demo mode** (top bar) adds presenter notes and ←/→ navigation, and **Show
construction** reveals the SQL and definitions behind every figure.

| Sheet | What it proves |
|---|---|
| **01 The problem** | Summing the raw `gross_amount` column overstates Q3 revenue about 109×. The governed `net_revenue` gives the right number. |
| **02 The OSI model** | The model file, validated, with each definition highlighted in the YAML. |
| **03 The ontology** | The same file as an RDF/OWL knowledge graph: concepts, relationships, rule-defined subsets (TestCustomer, ReturnedOrder…), what each metric leaves out, a synonym glossary and SPARQL. |
| **04 Metric explorer** | Pick a metric and a breakdown with no AI; the compiler writes correct SQL from the model. |
| **05 Ask the agent** | A Groq LLM that can only answer through the semantic layer; each step streams in live. |
| **06 Naive vs governed** | The same LLM writing raw text-to-SQL vs answering through OSI, with the traps each one handled. |
| **07 Snowflake ↔ OSI** | A **Snowflake semantic view** converted to OSI: valid, identical numbers (7/7), and a lossless round trip. |
| **08 Snowflake → OSI → dbt** | **One semantic model to another**: pick a definition and see it in all three formats at once. The real dbt computed the same numbers (112/112). |

```
src/                 Next.js UI (App Router, TypeScript, Tailwind)
api/index.py         FastAPI: a thin HTTP layer over osi_poc/ (one Vercel Python function)
osi_poc/             the tested logic: OSI model, compiler, ontology, agent, converters
semantic/            the OSI model, the Snowflake semantic view, dbt evidence
data/                synthetic data generator (the API builds the DuckDB file on first start)
```

### Run locally

```bash
uv sync && npm install
```

```bash
uv run uvicorn api.index:app --port 8000 --reload
```

```bash
npm run dev
```

Open http://localhost:3000. The dev server forwards `/api/*` to port 8000 (set `API_ORIGIN`
to change it). The AI sheets need `GROQ_API_KEY` in `.env`; everything else works without it.

### Deploy (Vercel)

Import the GitHub repo in Vercel (framework: Next.js) and add `GROQ_API_KEY` (and optionally
`GROQ_MODEL`) under Settings → Environment Variables. `vercel.json` routes `/api/*` to the
Python function. Vercel installs the Python packages from `requirements.txt`, kept lean on
purpose: Python functions are capped at 500 MB, and `.vercelignore` hides `pyproject.toml` so
the heavier development dependencies are never installed there.

The earlier Streamlit version (`app.py`) still works: `uv run streamlit run app.py`.

## From one semantic model to another: Snowflake → OSI → dbt MetricFlow

Sheet 08 takes the Snowflake semantic view, converts it to OSI, and converts the OSI model into a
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
| API | FastAPI (Python) |
| UI | Next.js 16, React Flow, Tailwind |

Checks:

```bash
uv run pytest
```

```bash
uv run python -m osi_poc.validate
```

## Demo script (about 6 minutes)

Turn on **Demo mode** in the top bar: each sheet shows its talking point, and ←/→ move between
sheets.

1. **01 The problem (30s).** Two answers to one question; the raw sum is about 109× off.
2. **02 The OSI model (1 min).** `net_revenue`: formula, other names, what it leaves out, all in one file.
3. **03 The ontology (1 min).** Click Net Revenue: it depends on Order, Customer and ExchangeRate and
   leaves out returned, cancelled and test orders. Look up "GMV" in the glossary.
4. **04 Explorer (30s).** Turn on Show construction to see the SQL the compiler writes.
5. **06 Naive vs governed (1 min).** "What were total sales in Q3 2026?" The raw-table side misses
   traps; the governed side cannot.
6. **08 Snowflake → OSI → dbt (1.5 min).** Click `net_revenue`, then `average_order_value`: the same
   definition in three formats and what changed. End on 112/112 from the real dbt.
7. **Close (30s).** "Define once, move between tools, same numbers."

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
