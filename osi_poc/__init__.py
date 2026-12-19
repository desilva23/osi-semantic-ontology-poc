"""OSI semantic ontology POC."""

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = ROOT / "semantic" / "retail.osi.yaml"
# On read-only hosts (Vercel) the database is built at OSI_DB_PATH, e.g. /tmp/retail.duckdb.
DB_PATH = Path(os.getenv("OSI_DB_PATH") or ROOT / "data" / "retail.duckdb")
