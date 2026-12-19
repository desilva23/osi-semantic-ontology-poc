"""Streamlit demo: one OSI semantic model -> SQL, ontology and a governed AI agent.

Run:  uv run streamlit run app.py
"""

from __future__ import annotations

import os
import runpy

import duckdb
import pandas as pd
import streamlit as st
import streamlit.components.v1 as components
import yaml

from osi_poc import DB_PATH, MODEL_PATH, ROOT

st.set_page_config(page_title="OSI Semantic Ontology POC", page_icon="🧭", layout="wide")

# On Streamlit Community Cloud the key comes from the app's Secrets; locally it comes from .env.
try:
    if "GROQ_API_KEY" in st.secrets and not os.getenv("GROQ_API_KEY"):
        os.environ["GROQ_API_KEY"] = st.secrets["GROQ_API_KEY"]
    if "GROQ_MODEL" in st.secrets and not os.getenv("GROQ_MODEL"):
        os.environ["GROQ_MODEL"] = st.secrets["GROQ_MODEL"]
except Exception:  # noqa: BLE001 - no secrets file configured
    pass

from osi_poc.agent import GovernedAgent  # noqa: E402
from osi_poc.compiler import GRAINS, Compiler, Query, QueryError, execute  # noqa: E402
from osi_poc.dbt_metricflow import osi_to_dbt  # noqa: E402
from osi_poc.interchange import compare, compilers, dump, load_all, local_replica  # noqa: E402
from osi_poc.llm import is_configured, model_name  # noqa: E402
from osi_poc.model import SemanticModel  # noqa: E402
from osi_poc.naive import ask_naive  # noqa: E402
from osi_poc.ontology import SAMPLE_QUERIES, build_graph, run_sparql, search_glossary  # noqa: E402
from osi_poc.validate import validate  # noqa: E402
from osi_poc.viz import ontology_html  # noqa: E402

EXAMPLE_QUESTIONS = [
    "What was our revenue by region last quarter?",
    "How many active customers did we have in 2026, by segment?",
    "Which product category has the highest AOV on mobile?",
    "Show the monthly return rate for 2026.",
    "What were total sales in Q3 2026?",
]


@st.cache_resource
def load():
    if not DB_PATH.exists():  # fresh checkout or cloud deploy: build the synthetic data (~2 s)
        with st.spinner("Generating the demo database…"):
            runpy.run_path(str(ROOT / "data" / "generate_data.py"), run_name="__main__")
    model = SemanticModel.load(MODEL_PATH)
    conn = duckdb.connect(str(DB_PATH), read_only=True)
    graph = build_graph(model)
    return model, Compiler(model), graph, conn


model, compiler, graph, conn = load()


def cursor():
    return conn.cursor()  # one cursor per use: Streamlit reruns scripts on several threads


def show_df(df: pd.DataFrame, key: str):
    fmt = {c: "{:,.2f}" for c in df.select_dtypes("number").columns}
    for c in df.columns:
        if "rate" in c:
            fmt[c] = "{:.2%}"
        elif c in ("order_count", "active_customers", "units_sold"):
            fmt[c] = "{:,.0f}"
    st.dataframe(df.style.format(fmt), use_container_width=True, hide_index=True, key=key)


def chart(df: pd.DataFrame):
    dims = [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]
    nums = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c])]
    if len(dims) == 1 and nums and len(df) > 1:
        data = df.set_index(dims[0])[nums[:1]]
        if pd.api.types.is_datetime64_any_dtype(df[dims[0]]) or dims[0].endswith(tuple(GRAINS)):
            st.line_chart(data)
        else:
            st.bar_chart(data)


# ----------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("🧭 OSI Semantic Ontology")
    st.caption(f"Model **{model.name}** · OSI spec `{model.version}`")
    st.metric("Datasets", len(model.datasets))
    st.metric("Metrics", len(model.metrics))
    st.metric("Ontology triples", len(graph))
    st.divider()
    if is_configured():
        st.success(f"Groq connected\n\n`{model_name()}`")
    else:
        st.warning("No GROQ_API_KEY. The AI tabs are disabled; everything else works.")
    st.caption("Data is synthetic. Today's date drives 'last quarter' style questions.")

tabs = st.tabs(["Overview", "1 · OSI Semantic Model", "2 · Ontology", "3 · Metric Explorer",
                "4 · Ask the Agent", "5 · Naive vs Governed", "6 · Snowflake ↔ OSI", "7 · Snowflake → OSI → dbt"])

# ---------------------------------------------------------------- overview
with tabs[0]:
    st.header("Define business meaning once, use it everywhere")
    st.markdown("""
**The problem.** "Revenue" means something different in every dashboard, notebook and AI chatbot.
LLMs that write SQL against raw tables guess at definitions and get them wrong.

**This POC.** One **Open Semantic Interchange (OSI / Apache Ossie)** YAML file holds the governed
definitions. Three consumers read it:
""")
    c1, c2, c3 = st.columns(3)
    c1.info("**SQL compiler**\n\nTurns *metric × dimension × filter* requests into correct, safe SQL with the right joins.")
    c2.info("**Ontology / knowledge graph**\n\nThe same file becomes RDF/OWL: concepts, relationships, rules and a business glossary you can query with SPARQL.")
    c3.info("**AI agent (Groq)**\n\nAn LLM that can only answer through the semantic layer, so every number uses the governed definition.")
    st.markdown("**Interchange (tab 6).** A second model, written as a **Snowflake semantic view**, is "
                "converted to OSI and back. Both models give identical numbers, and the round trip is lossless. "
                "**Tab 7** goes one tool further: Snowflake → OSI → **dbt MetricFlow**, checked with the real dbt.")
    st.markdown("""
```
retail.osi.yaml  ──►  validate  ──►  SQL compiler  ──►  DuckDB
        │                                  ▲
        └──►  RDF/OWL ontology  ──►  glossary / SPARQL
                                           ▲
                       Groq LLM agent ─────┘  (tools: search_glossary, describe_metric, query_metrics)
```
**The data traps** (what the semantic model handles and a naive bot misses):
orders in USD, EUR, GBP and INR · returned and cancelled orders · discounts · internal QA test accounts with huge fake orders.
""")
    raw_q3 = cursor().execute(
        "SELECT SUM(gross_amount) FROM orders WHERE order_date BETWEEN '2026-07-01' AND '2026-09-30'").fetchone()[0]
    gov_q3 = execute(cursor(), compiler.compile(Query(metrics=["net_revenue"], start_date="2026-07-01",
                                                      end_date="2026-09-30")))["net_revenue"][0]
    a, b, c = st.columns(3)
    a.metric("Q3 2026 · SUM(gross_amount) on raw table", f"{float(raw_q3):,.0f}")
    b.metric("Q3 2026 · governed net_revenue (USD)", f"${gov_q3:,.0f}")
    c.metric("Overstatement", f"{float(raw_q3) / gov_q3:,.0f}×")

# ------------------------------------------------------------ semantic model
with tabs[1]:
    st.header("The OSI semantic model")
    raw = yaml.safe_load(MODEL_PATH.read_text())
    issues = validate(raw, cursor())
    errors = [i for i in issues if i.level == "error"]
    if errors:
        st.error(f"{len(errors)} validation error(s)")
    else:
        st.success("Valid: structure, references and every metric compiles against the database.")
    for i in issues:
        (st.error if i.level == "error" else st.caption)(str(i))

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Metrics")
        st.dataframe(pd.DataFrame([{
            "metric": m.name, "label": m.display_name, "description": m.description,
            "synonyms": ", ".join(m.synonyms), "direction": m.direction} for m in model.metrics.values()]),
            use_container_width=True, hide_index=True)
        st.subheader("Datasets & fields")
        for ds in model.datasets.values():
            with st.expander(f"**{ds.name}** · `{ds.source}` · {len(ds.fields)} fields"):
                st.caption(ds.description)
                st.dataframe(pd.DataFrame([{
                    "field": f.name, "type": f.datatype, "time": f.is_time, "hidden": f.hidden,
                    "expression": f.sql, "description": f.description,
                    "synonyms": ", ".join(f.synonyms)} for f in ds.fields.values()]),
                    use_container_width=True, hide_index=True)
        st.subheader("Relationships")
        st.dataframe(pd.DataFrame([{
            "name": r.name, "from": r.from_ds, "to": r.to_ds, "cardinality": r.cardinality,
            "join": " AND ".join(f"{r.from_ds}.{a} = {r.to_ds}.{b}" for a, b in zip(r.from_columns, r.to_columns))}
            for r in model.relationships]), use_container_width=True, hide_index=True)
    with right:
        st.subheader("Source YAML")
        st.download_button("Download retail.osi.yaml", MODEL_PATH.read_text(), "retail.osi.yaml")
        st.code(MODEL_PATH.read_text(), language="yaml", height=900)

# ------------------------------------------------------------------ ontology
with tabs[2]:
    st.header("The same model as an ontology")
    st.caption("Blue: business concepts (owl:Class) · Orange: metrics · Purple: rule-defined subclasses · "
               "Red dashed: what a metric excludes. Drag nodes; hover for definitions.")
    show_fields = st.toggle("Show fields", value=False)
    components.html(ontology_html(model, show_fields=show_fields), height=640, scrolling=False)

    g1, g2 = st.columns(2)
    with g1:
        st.subheader("Business glossary lookup")
        term = st.text_input("Type any business word", "revenue")
        if term:
            hits = search_glossary(graph, term)
            st.dataframe(pd.DataFrame(hits) if hits else pd.DataFrame([{"result": "no match"}]),
                         use_container_width=True, hide_index=True)
    with g2:
        st.subheader("SPARQL")
        choice = st.selectbox("Example questions", list(SAMPLE_QUERIES))
        query = st.text_area("Query", SAMPLE_QUERIES[choice], height=200, key=f"sparql_{choice}")
        try:
            st.dataframe(pd.DataFrame(run_sparql(graph, query)), use_container_width=True, hide_index=True)
        except Exception as exc:  # noqa: BLE001 - show any parse error to the user
            st.error(f"SPARQL error: {exc}")
    st.download_button("Download ontology (Turtle)", graph.serialize(format="turtle"),
                       "retail_ontology.ttl", mime="text/turtle")

# ---------------------------------------------------------- metric explorer
with tabs[3]:
    st.header("Metric explorer (no AI)")
    st.caption("Pick governed metrics and dimensions. The compiler writes the SQL from the OSI model.")
    c1, c2 = st.columns(2)
    metrics = c1.multiselect("Metrics", list(model.metrics), default=["net_revenue", "order_count"])
    dims = c2.multiselect("Group by", [f.qualified for f in model.dimensions()], default=["customers.region"])
    c3, c4, c5 = st.columns(3)
    grain = c3.selectbox("Time grain (for date dimensions)", ["(none)", *GRAINS], index=3)
    start = c4.date_input("From", pd.Timestamp("2026-01-01"))
    end = c5.date_input("To", pd.Timestamp("2026-12-31"))
    with st.expander("Filters"):
        fcol, ocol, vcol = st.columns(3)
        ffield = fcol.selectbox("Field", ["(none)"] + [f.qualified for f in model.dimensions()])
        fop = ocol.selectbox("Operator", ["=", "!=", ">", ">=", "<", "<=", "in", "contains"])
        fval = vcol.text_input("Value (comma-separate for 'in')")
    if metrics:
        filters = []
        if ffield != "(none)" and fval:
            filters.append({"field": ffield, "op": fop,
                            "value": [v.strip() for v in fval.split(",")] if fop == "in" else fval})
        try:
            compiled = compiler.compile(Query(metrics=metrics, dimensions=dims, filters=filters,
                                              time_grain=None if grain == "(none)" else grain,
                                              start_date=str(start), end_date=str(end)))
            df = execute(cursor(), compiled)
            chart(df)
            show_df(df, "explorer")
            with st.expander("Generated SQL"):
                st.code(compiled.sql, language="sql")
                st.caption(f"Parameters: {compiled.params}")
        except QueryError as exc:
            st.error(str(exc))


# ------------------------------------------------------------- agent helpers
def render_agent_result(res, key: str):
    st.markdown(res.answer or "_(no answer)_")
    if res.data is not None and len(res.data):
        chart(res.data)
    with st.expander(f"How the agent got this · {len(res.steps)} tool call(s)"):
        for i, step in enumerate(res.steps, 1):
            st.markdown(f"**{i}. `{step.tool}`** `{step.arguments}`")
            if step.sql:
                st.code(step.sql, language="sql")
            st.json(step.result, expanded=False)


def get_agent() -> GovernedAgent:
    return GovernedAgent(model, compiler, graph, cursor())


# --------------------------------------------------------------------- agent
with tabs[4]:
    st.header("Ask the governed agent")
    st.caption(f"Groq `{model_name()}` with tools over the semantic layer: it never sees raw tables.")
    if not is_configured():
        st.warning("Add GROQ_API_KEY to .env and restart to use this tab.")
    else:
        st.session_state.setdefault("chat", [])
        cols = st.columns(len(EXAMPLE_QUESTIONS))
        preset = None
        for col, q in zip(cols, EXAMPLE_QUESTIONS):
            if col.button(q, use_container_width=True):
                preset = q
        if st.button("Clear chat"):
            st.session_state.chat = []
        for i, (q, res) in enumerate(st.session_state.chat):
            with st.chat_message("user"):
                st.write(q)
            with st.chat_message("assistant"):
                render_agent_result(res, f"hist{i}")
        question = st.chat_input("Ask a business question") or preset
        if question:
            with st.chat_message("user"):
                st.write(question)
            with st.chat_message("assistant"):
                history = []
                for q, r in st.session_state.chat[-3:]:
                    history += [{"role": "user", "content": q}, {"role": "assistant", "content": r.answer}]
                res = None
                with st.spinner("Looking up definitions and querying…"):
                    try:
                        res = get_agent().ask(question, history=history)
                    except Exception as exc:  # noqa: BLE001 - surface API errors in the UI
                        st.error(f"Groq call failed: {exc}")
                if res is not None:
                    render_agent_result(res, "new")
            if res is not None:
                st.session_state.chat.append((question, res))

# -------------------------------------------------------- naive vs governed
with tabs[5]:
    st.header("Naive text-to-SQL vs governed agent")
    st.caption("Same LLM, same question. Left: writes SQL from table names only. "
               "Right: answers through the OSI semantic layer.")
    if not is_configured():
        st.warning("Add GROQ_API_KEY to .env and restart to use this tab.")
    else:
        q = st.selectbox("Question", EXAMPLE_QUESTIONS, index=4)
        q = st.text_input("…or type your own", q)
        if st.button("Run both", type="primary"):
            left, right = st.columns(2)
            with left:
                st.subheader("❌ Naive text-to-SQL")
                with st.spinner("Generating SQL…"):
                    try:
                        naive = ask_naive(q, cursor())
                    except Exception as exc:  # noqa: BLE001
                        naive = None
                        st.error(f"Groq call failed: {exc}")
                if naive:
                    if naive.error:
                        st.error(naive.error)
                    st.markdown(naive.answer)
                    if naive.sql:
                        st.code(naive.sql, language="sql")
                    if naive.data is not None:
                        show_df(naive.data.head(50), "naive")
            with right:
                st.subheader("✅ Governed (OSI)")
                with st.spinner("Asking the governed agent…"):
                    try:
                        render_agent_result(get_agent().ask(q), "gov")
                    except Exception as exc:  # noqa: BLE001
                        st.error(f"Groq call failed: {exc}")
            st.info("Look for: amounts summed across currencies (INR inflates totals), returned/cancelled "
                    "orders counted as revenue, discounts ignored, and QA test accounts included.")

# ---------------------------------------------------------------- interchange
with tabs[6]:
    st.header("Interchange: Snowflake semantic view ↔ OSI")
    st.caption("The same business definitions, maintained by a Snowflake team as a semantic view, "
               "converted to OSI, checked for identical results, and converted back.")
    ix = load_all()
    hand_c, sf_c = compilers(ix["osi_from_snowflake"])
    sf_issues = [i for i in validate(ix["osi_from_snowflake"], cursor(), local_replica) if i.level == "error"]
    all_metrics = [m["name"] for m in ix["hand_osi"]["metrics"]]
    totals = compare(cursor(), hand_c, sf_c, all_metrics, start_date="2026-07-01", end_date="2026-09-30")

    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Snowflake tables → OSI datasets", f"{len(ix['snowflake']['tables'])} → "
              f"{len(ix['osi_from_snowflake']['datasets'])}")
    k2.metric("Converted OSI valid", "Yes" if not sf_issues else f"{len(sf_issues)} errors")
    k3.metric("Metrics with identical results", f"{int(totals['match'].sum())} / {len(totals)}")
    k4.metric("Round-trip differences", len(ix["round_trip_diff"]))

    st.subheader("① Snowflake semantic view → OSI")
    left, right = st.columns(2)
    with left:
        st.markdown("**Snowflake semantic view** (`retail_snowflake_semantic_view.yaml`)")
        st.code(dump(ix["snowflake"]), language="yaml", height=520)
    with right:
        st.markdown("**Converted OSI model**")
        st.code(dump(ix["osi_from_snowflake"]), language="yaml", height=520)
        st.download_button("Download converted OSI", dump(ix["osi_from_snowflake"]),
                           "retail_from_snowflake.osi.yaml")
    with st.expander("How the concepts map", expanded=True):
        st.dataframe(pd.DataFrame([
            ("tables[] + base_table", "datasets[] + source", "1:1"),
            ("dimensions / time_dimensions / facts", "fields (dimension.is_time)", "fact vs dimension kept as SNOWFLAKE extension"),
            ("synonyms, description", "ai_context.synonyms, description", "1:1"),
            ("table-level metrics", "model-level metrics", "home table kept as extension"),
            ("view-level derived metrics (orders.net_revenue / orders.order_count)",
             "metrics with references inlined", "OSI metrics can't reference other metrics; original kept as extension"),
            ("access_modifier: private_access", "extended_metadata.hidden", "1:1"),
            ("relationships left_table / right_table", "relationships from / to (ManyToOne)", "1:1"),
            ("module_custom_instructions", "ai_context.instructions", "full object kept as extension"),
            ("data_type NUMBER(14,2)", "datatype Decimal", "exact type kept as extension"),
            ("sample_values, is_enum, filters, verified_queries", "nonportable_extensions (SNOWFLAKE)",
             "no portable equivalent"),
        ], columns=["Snowflake", "OSI", "Notes"]), use_container_width=True, hide_index=True)
    for note in ix["import_notes"]:
        st.caption(f"• {note}")

    st.subheader("② Do both models give the same numbers?")
    st.caption("The converted model points at RETAIL_DB.PUBLIC.*; here it runs on the local DuckDB copy "
               "of those tables. Each metric is compiled from each model separately.")
    dim = st.selectbox("Break down by", ["(total)", "customers.region", "products.category",
                                         "orders.channel", "customers.segment"], key="ix_dim")
    c1, c2 = st.columns(2)
    ix_start = c1.date_input("From", pd.Timestamp("2026-07-01"), key="ix_start")
    ix_end = c2.date_input("To", pd.Timestamp("2026-09-30"), key="ix_end")
    result = compare(cursor(), hand_c, sf_c, all_metrics, [] if dim == "(total)" else [dim],
                     str(ix_start), str(ix_end))
    if result["match"].all():
        st.success(f"All {len(result)} results match between the hand-written OSI model and the "
                   "OSI converted from Snowflake.")
    else:
        st.error(f"{int((~result['match']).sum())} result(s) differ.")
    st.dataframe(result.style.format({"hand_written_osi": "{:,.4f}", "converted_from_snowflake": "{:,.4f}",
                                      "difference": "{:.2e}"}),
                 use_container_width=True, hide_index=True)

    st.subheader("③ Round trip: Snowflake → OSI → Snowflake")
    if not ix["round_trip_diff"]:
        st.success("Lossless: the Snowflake view comes back identical. Snowflake-only details travel "
                   "inside OSI's nonportable_extensions, which other OSI tools can ignore.")
    else:
        for d in ix["round_trip_diff"]:
            st.warning(d)
    with st.expander("Round-tripped Snowflake YAML"):
        st.code(dump(ix["round_trip"]), language="yaml")

    st.subheader("④ Export: hand-written OSI → Snowflake semantic view")
    st.caption("Publishing the OSI model to Snowflake. Anything Snowflake can't represent is reported.")
    e1, e2 = st.columns([3, 2])
    with e1:
        st.code(dump(ix["snowflake_from_hand"]), language="yaml", height=420)
        st.download_button("Download Snowflake semantic view YAML", dump(ix["snowflake_from_hand"]),
                           "retail_semantic_model_snowflake.yaml")
    with e2:
        st.markdown("**Conversion notes**")
        for note in ix["hand_export_notes"]:
            st.caption(f"• {note}")
        st.info("To create it in Snowflake:\n\n"
                "`CALL SYSTEM$CREATE_SEMANTIC_VIEW_FROM_YAML('RETAIL_DB.PUBLIC', $$<yaml>$$);`\n\n"
                "Not tested against a live Snowflake account in this POC.")

# ------------------------------------------------------- Snowflake -> OSI -> dbt
with tabs[7]:
    import io
    import json
    import zipfile

    st.header("From one semantic model to another: Snowflake → OSI → dbt MetricFlow")
    st.caption("A Snowflake semantic view is converted to OSI, and OSI is converted to a dbt project with a "
               "MetricFlow semantic layer. The dbt project was then built and queried with the real dbt.")
    ix7 = load_all()
    dbt_project = osi_to_dbt(ix7["osi_from_snowflake"])
    evidence_path = ROOT / "semantic" / "dbt_metricflow_verification.json"
    evidence = json.loads(evidence_path.read_text()) if evidence_path.exists() else None

    st.markdown("""
| ① Snowflake semantic view | → | ② OSI (open standard) | → | ③ dbt MetricFlow |
|:--:|:--:|:--:|:--:|:--:|
| `tables`, `facts`, `metrics` | | `datasets`, `fields`, `metrics` | | `models`, `semantic_model`, `metrics` |
""")
    sf_n = sum(len(t.get("metrics") or []) for t in ix7["snowflake"]["tables"]) + len(ix7["snowflake"].get("metrics") or [])
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Metrics carried across", f"{len(dbt_project.metrics)} / {sf_n}")
    if evidence:
        values = [c for chk in evidence["checks"] for c in chk["comparisons"]]
        k2.metric("dbt build + mf validate", "Pass" if evidence["dbt_build"] == "PASS" else "Fail")
        k3.metric(f"Numbers matching OSI (of {len(values)})", sum(c["match"] for c in values))
        k4.metric("dbt version used", evidence["versions"]["dbt"])
    if evidence and evidence["all_match"]:
        st.success(f"Every metric computed by the real dbt MetricFlow ({evidence['versions']['dbt']}, "
                   f"MetricFlow {evidence['versions']['metricflow']}) equals the OSI result, across "
                   f"{len(evidence['checks'])} breakdowns. Checked {evidence['generated_at'][:10]}.")

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown("**① Snowflake semantic view**")
        st.code(dump(ix7["snowflake"]), language="yaml", height=480)
    with c2:
        st.markdown("**② OSI model**")
        st.code(dump(ix7["osi_from_snowflake"]), language="yaml", height=480)
    with c3:
        st.markdown("**③ dbt project**")
        order = ["models/marts/_semantic_models.yml", "models/marts/_metrics.yml",
                 "models/marts/orders_enriched.sql"]
        files = order + sorted(f for f in dbt_project.files if f not in order)
        chosen = st.selectbox("File", files, label_visibility="collapsed")
        lang = "sql" if chosen.endswith(".sql") else "yaml" if chosen.endswith(".yml") else "markdown"
        st.code(dbt_project.files[chosen], language=lang, height=430)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
            for rel, content in dbt_project.files.items():
                zf.writestr(f"retail_semantic_layer/{rel}", content)
        st.download_button("Download dbt project (.zip)", buf.getvalue(), "retail_semantic_layer.zip")

    st.subheader("What had to change on the way")
    st.dataframe(pd.DataFrame([
        ("Table with base_table", "dataset with source", "dbt source + staging model (stg_*)"),
        ("dimension / time_dimension", "field (is_time)", "column with dimension: categorical / time"),
        ("primary key, relationship", "primary_key, relationship", "column with entity: primary / foreign"),
        ("Metric spanning tables, e.g. SUM(orders.x * fx_rates.rate) where NOT customers.is_test",
         "model-level metric (any datasets)",
         "MetricFlow aggregates one model at a time → generated orders_enriched model joins in "
         "customers.is_test and fx_rates.usd_rate; the metric becomes a simple metric on it"),
        ("Derived metric orders.net_revenue / orders.order_count", "inlined expression",
         "ratio metric (numerator / denominator) reusing the simple metrics"),
        ("private_access metric", "hidden metric", "metric with config.meta.hidden"),
        ("synonyms", "ai_context.synonyms", "config.meta.synonyms"),
    ], columns=["Snowflake", "OSI", "dbt MetricFlow"]), use_container_width=True, hide_index=True)
    for note in dbt_project.notes:
        st.caption(f"• {note}")

    if evidence:
        st.subheader("Proof: real dbt MetricFlow vs OSI")
        st.caption("From scripts/verify_dbt_metricflow.py, which runs `dbt build`, `mf validate-configs` and "
                   "`mf query` for every metric. dbt itself is not installed in this hosted app, so the "
                   "saved results are shown.")
        pick = st.selectbox("Breakdown", [c["check"] for c in evidence["checks"]], key="dbt_check")
        chk = next(c for c in evidence["checks"] if c["check"] == pick)
        st.code("mf query --metrics " + ",".join(sorted({c["metric"] for c in chk["comparisons"]}))
                + (f" --group-by {','.join(chk['group_by'])}" if chk["group_by"] else "")
                + (f" --start-time {chk['start']} --end-time {chk['end']}" if chk["start"] else ""), language="bash")
        df = pd.DataFrame(chk["comparisons"]).rename(columns={"osi": "OSI result", "metricflow": "dbt MetricFlow result"})
        st.dataframe(df.style.format({"OSI result": "{:,.4f}", "dbt MetricFlow result": "{:,.4f}"}),
                     use_container_width=True, hide_index=True)
