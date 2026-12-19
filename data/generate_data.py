"""Generate a small synthetic retail dataset in DuckDB.

The data contains deliberate business-logic traps that a naive text-to-SQL
bot tends to fall into, and that the OSI semantic model handles explicitly:

* Orders are stored in local currency (USD, EUR, GBP, INR); revenue must be
  converted with the fx_rates table.
* Orders can be completed, returned or cancelled; only completed orders count
  as revenue.
* A handful of internal QA test accounts place large fake orders; they must be
  excluded from every business metric.
* Discounts must be subtracted to get net revenue.

Run:  uv run python data/generate_data.py
"""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import duckdb

DB_PATH = Path(__file__).resolve().parent / "retail.duckdb"
SEED = 42
START, END = date(2025, 1, 1), date(2026, 12, 15)
N_CUSTOMERS, N_TEST_ACCOUNTS, N_ORDERS = 500, 12, 12_000

REGION_CURRENCIES = {"Americas": ["USD"], "EMEA": ["EUR", "GBP"], "APAC": ["INR"]}
REGION_WEIGHTS = [0.40, 0.35, 0.25]
FX_TO_USD = {"USD": 1.0, "EUR": 1.08, "GBP": 1.27, "INR": 0.012}
SEGMENTS, SEGMENT_WEIGHTS = ["Consumer", "SMB", "Enterprise"], [0.70, 0.22, 0.08]
CHANNELS, CHANNEL_WEIGHTS = ["web", "mobile", "store"], [0.50, 0.35, 0.15]
STATUSES, STATUS_WEIGHTS = ["completed", "returned", "cancelled"], [0.80, 0.12, 0.08]
CATEGORIES = {
    "Electronics": ((80, 1200), ["Headphones", "Laptop", "Monitor", "Speaker", "Tablet"]),
    "Home": ((20, 400), ["Lamp", "Blender", "Rug", "Kettle", "Chair"]),
    "Apparel": ((15, 180), ["Jacket", "Sneakers", "Hoodie", "Jeans", "Scarf"]),
    "Grocery": ((3, 60), ["Coffee", "Tea", "Olive Oil", "Granola", "Honey"]),
}
ADJECTIVES = ["Classic", "Pro", "Eco", "Urban", "Premium", "Compact", "Everyday"]
FIRST = ["Aarav", "Maya", "Liam", "Sofia", "Kenji", "Amara", "Noah", "Priya", "Lucas", "Zara", "Omar", "Elena"]
LAST = ["Shah", "Garcia", "Smith", "Rossi", "Tanaka", "Okafor", "Müller", "Iyer", "Brown", "Dubois", "Khan", "Silva"]


def build(rng: random.Random):
    customers = []
    for cid in range(1, N_CUSTOMERS + 1):
        region = rng.choices(list(REGION_CURRENCIES), REGION_WEIGHTS)[0]
        customers.append((
            cid,
            f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            region,
            rng.choices(SEGMENTS, SEGMENT_WEIGHTS)[0],
            START - timedelta(days=rng.randint(0, 900)),
            False,
        ))
    for i in range(1, N_TEST_ACCOUNTS + 1):
        customers.append((
            N_CUSTOMERS + i,
            f"QA Test Account {i:02d}",
            "APAC" if i % 2 else "Americas",
            "Enterprise",
            date(2024, 6, 1),
            True,
        ))

    products = []
    pid = 1
    for category, ((lo, hi), nouns) in CATEGORIES.items():
        for noun in nouns:
            for adj in rng.sample(ADJECTIVES, 4):
                products.append((pid, f"{adj} {noun}", category, round(rng.uniform(lo, hi), 2)))
                pid += 1

    region_of = {c[0]: c[2] for c in customers}
    real_ids = [c[0] for c in customers if not c[5]]
    test_ids = [c[0] for c in customers if c[5]]
    electronics = [p for p in products if p[2] == "Electronics"]
    span = (END - START).days

    orders = []
    for oid in range(1, N_ORDERS + 1):
        is_test = rng.random() < 0.04
        cid = rng.choice(test_ids if is_test else real_ids)
        product = rng.choice(electronics if is_test else products)
        qty = rng.randint(20, 50) if is_test else rng.choices([1, 2, 3, 4], [0.6, 0.25, 0.1, 0.05])[0]
        # Skew towards later dates to give the business a growth trend.
        order_date = START + timedelta(days=int(span * (rng.random() ** 0.8)))
        currency = rng.choice(REGION_CURRENCIES[region_of[cid]])
        gross_local = product[3] * qty / FX_TO_USD[currency] * rng.uniform(0.97, 1.03)
        discount = 0.0 if rng.random() < 0.6 else gross_local * rng.uniform(0.05, 0.20)
        orders.append((
            oid,
            cid,
            product[0],
            order_date,
            rng.choices(STATUSES, STATUS_WEIGHTS)[0],
            rng.choices(CHANNELS, CHANNEL_WEIGHTS)[0],
            currency,
            qty,
            round(gross_local, 2),
            round(discount, 2),
        ))

    fx_rates = [(cur, rate) for cur, rate in FX_TO_USD.items()]
    return customers, products, orders, fx_rates


def main(path: str | Path | None = None) -> Path:
    """Build the database at `path` (default data/retail.duckdb). Deterministic: same seed, same data."""
    import pandas as pd

    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    customers, products, orders, fx_rates = build(random.Random(SEED))
    tmp = path.with_suffix(".building")
    tmp.unlink(missing_ok=True)
    con = duckdb.connect(str(tmp))
    con.execute("""
        CREATE TABLE customers (
            customer_id INTEGER PRIMARY KEY, full_name VARCHAR, region VARCHAR,
            segment VARCHAR, signup_date DATE, is_test BOOLEAN)""")
    con.execute("""
        CREATE TABLE products (
            product_id INTEGER PRIMARY KEY, product_name VARCHAR, category VARCHAR,
            list_price_usd DECIMAL(10,2))""")
    con.execute("CREATE TABLE fx_rates (currency VARCHAR PRIMARY KEY, usd_rate DECIMAL(10,4))")
    con.execute("""
        CREATE TABLE orders (
            order_id INTEGER PRIMARY KEY, customer_id INTEGER, product_id INTEGER,
            order_date DATE, status VARCHAR, channel VARCHAR, currency VARCHAR,
            quantity INTEGER, gross_amount DECIMAL(14,2), discount_amount DECIMAL(14,2))""")
    # Bulk-load through DataFrames: row-by-row inserts take ~15 s, too slow for a cold start.
    for table, rows in (("customers", customers), ("products", products),
                        ("fx_rates", fx_rates), ("orders", orders)):
        cols = [c[0] for c in con.execute(f"DESCRIBE {table}").fetchall()]
        frame = pd.DataFrame(rows, columns=cols)  # noqa: F841 - read by DuckDB below
        con.execute(f"INSERT INTO {table} SELECT * FROM frame")
    counts = {t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
              for t in ("customers", "products", "orders", "fx_rates")}
    con.close()
    tmp.replace(path)  # atomic: readers never see a half-built file
    print(f"Wrote {path} -> {counts}")
    return path


if __name__ == "__main__":
    main()
