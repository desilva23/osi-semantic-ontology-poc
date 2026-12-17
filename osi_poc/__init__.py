"""OSI semantic ontology POC."""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MODEL_PATH = ROOT / "semantic" / "retail.osi.yaml"
DB_PATH = ROOT / "data" / "retail.duckdb"
