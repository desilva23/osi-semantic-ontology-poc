"""Prove Snowflake -> OSI -> dbt MetricFlow end to end with the real dbt and MetricFlow.

1. Convert the Snowflake semantic view to OSI, and OSI to a dbt project.
2. Write the project to generated/dbt_metricflow_project/.
3. Run `dbt build` and `mf validate-configs` on DuckDB.
4. Run every metric through `mf query` and through the OSI compiler, for several breakdowns,
   and compare the numbers.
5. Save the evidence to semantic/dbt_metricflow_verification.json (shown in the app).

dbt is not a dependency of the app. Install it separately, then point DBT_BIN at it:

    uv venv /tmp/dbtenv --python 3.12
    uv pip install "dbt-metricflow[dbt-duckdb]" --python /tmp/dbtenv/bin/python
    DBT_BIN=/tmp/dbtenv/bin uv run python scripts/verify_dbt_metricflow.py
"""

from __future__ import annotations

import csv
import json
import os
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from osi_poc import DB_PATH  # noqa: E402
from osi_poc.compiler import Compiler, Query, execute  # noqa: E402
from osi_poc.dbt_metricflow import osi_to_dbt  # noqa: E402
from osi_poc.interchange import load_all  # noqa: E402
from osi_poc.model import SemanticModel  # noqa: E402

PROJECT_DIR = ROOT / "generated" / "dbt_metricflow_project"
EVIDENCE = ROOT / "semantic" / "dbt_metricflow_verification.json"
METRICS = ["net_revenue", "gross_bookings", "order_count", "active_customers",
           "average_order_value", "return_rate", "units_sold"]
CHECKS = [  # (label, OSI dimensions, OSI time grain, MetricFlow group-by, start, end)
    ("Q3 2026 total", [], None, [], "2026-07-01", "2026-09-30"),
    ("2026 by region", ["customers.region"], None, ["customers__region"], "2026-01-01", "2026-12-31"),
    ("2026 by product category", ["products.category"], None, ["products__category"], "2026-01-01", "2026-12-31"),
    ("All time by quarter", ["orders.order_date"], "quarter", ["metric_time__quarter"], None, None),
]


def run(cmd: list[str], cwd: Path, env: dict) -> str:
    proc = subprocess.run(cmd, cwd=cwd, env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        sys.exit(f"FAILED: {' '.join(cmd)}\n{proc.stdout[-3000:]}\n{proc.stderr[-3000:]}")
    return proc.stdout


def main() -> int:
    bin_dir = Path(os.environ.get("DBT_BIN", ""))
    dbt, mf = bin_dir / "dbt", bin_dir / "mf"
    if not dbt.exists() or not mf.exists():
        sys.exit("Set DBT_BIN to the bin/ folder of an environment with dbt-metricflow[dbt-duckdb].")

    ix = load_all()
    project = osi_to_dbt(ix["osi_from_snowflake"])
    shutil.rmtree(PROJECT_DIR, ignore_errors=True)
    for rel, content in project.files.items():
        path = PROJECT_DIR / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        work = tmp / "project"
        shutil.copytree(PROJECT_DIR, work)
        shutil.copy(DB_PATH, tmp / "raw.duckdb")
        env = {**os.environ, "DBT_PROFILES_DIR": str(work), "RETAIL_RAW_DB": str(tmp / "raw.duckdb"),
               "DBT_DUCKDB_PATH": str(tmp / "semantic_layer.duckdb"), "NO_COLOR": "1"}
        run([str(dbt), "build", "--vars", "{source_database: raw, source_schema: main}"], work, env)
        validation = run([str(mf), "validate-configs"], work, env)
        versions = {"dbt": run([str(dbt), "--version"], work, env).split("installed:")[1].split()[0],
                    "metricflow": run([str(mf), "--version"], work, env).strip().split()[-1]}

        hand = Compiler(SemanticModel.load(ROOT / "semantic" / "retail.osi.yaml"))
        conn = duckdb.connect(str(DB_PATH), read_only=True)
        results, all_match = [], True
        for label, dims, grain, group_by, start, end in CHECKS:
            out_csv = tmp / "out.csv"
            cmd = [str(mf), "query", "--metrics", ",".join(METRICS), "--decimals", "8", "--csv", str(out_csv)]
            if group_by:
                cmd += ["--group-by", ",".join(group_by)]
            if start:
                cmd += ["--start-time", start, "--end-time", end]
            run(cmd, work, env)
            with out_csv.open() as fh:
                mf_rows = list(csv.DictReader(fh))
            osi_df = execute(conn, hand.compile(Query(metrics=METRICS, dimensions=dims, time_grain=grain,
                                                      start_date=start, end_date=end)))
            osi_rows = osi_df.astype(object).where(osi_df.notna(), None).to_dict("records")
            dim_cols = [c for c in osi_df.columns if c not in METRICS]
            mf_by_key = {tuple(str(r[g])[:10] for g in group_by): r for r in mf_rows}
            comparisons = []
            for row in osi_rows:
                key = tuple(str(row[c])[:10] for c in dim_cols)
                mf_row = mf_by_key.get(key)
                for metric in METRICS:
                    osi_v = float(row[metric]) if row[metric] is not None else None
                    mf_v = float(mf_row[metric]) if mf_row and mf_row.get(metric) not in (None, "") else None
                    ok = (osi_v is None and mf_v is None) or (
                        osi_v is not None and mf_v is not None and abs(osi_v - mf_v) <= 1e-6 * max(1, abs(osi_v)))
                    all_match &= ok
                    comparisons.append({"breakdown": ", ".join(key) or "total", "metric": metric,
                                        "osi": osi_v, "metricflow": mf_v, "match": ok})
            results.append({"check": label, "group_by": group_by, "start": start, "end": end,
                            "rows_osi": len(osi_rows), "rows_metricflow": len(mf_rows),
                            "all_match": all(c["match"] for c in comparisons), "comparisons": comparisons})
            print(f"{label:28} {len(comparisons):3} values  match={results[-1]['all_match']}")

    evidence = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "chain": "Snowflake semantic view -> OSI -> dbt MetricFlow",
        "versions": versions,
        "dbt_build": "PASS",
        "mf_validate_configs": "PASS (0 errors, 0 warnings)" if "ERRORS: 0" in validation else validation[-500:],
        "all_match": all_match,
        "checks": results,
    }
    EVIDENCE.write_text(json.dumps(evidence, indent=2) + "\n")
    print(f"\nAll values match: {all_match}. Evidence written to {EVIDENCE.relative_to(ROOT)}")
    return 0 if all_match else 1


if __name__ == "__main__":
    raise SystemExit(main())
