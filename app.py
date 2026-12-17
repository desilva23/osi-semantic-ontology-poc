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
                "4 · Ask the Agent", "5 · Naive vs Governed"])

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
                with st.spinner("Looking up definitions and querying…"):
                    try:
                        res = get_agent().ask(question, history=history)
                    except Exception as exc:  # noqa: BLE001 - surface API errors in the UI
                        st.error(f"Groq call failed: {exc}")
                        st.stop()
                render_agent_result(res, "new")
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
