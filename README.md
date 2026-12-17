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
5. **Close (30s).** "Because OSI is an open standard, this same file can feed Snowflake, dbt,
   Salesforce/Tableau and others through the Ossie converters instead of being rebuilt in each
   one."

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
* Portability to dbt and other tools uses the official converters in
  [apache/ossie-converters](https://github.com/apache/ossie-converters). They are not wired in here.
