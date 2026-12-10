"""
Data quality checks on the gold layer. Run after local/run_pipeline.py.
Exits with code 1 if any check fails, so CI turns red.

    python tests/check_gold.py
"""

import glob
import json
import os
import sys

import duckdb

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
GOLD = os.path.join(ROOT, "lakehouse", "gold").replace("\\", "/")
con = duckdb.connect()
for path in glob.glob(f"{GOLD}/*.parquet"):
    name = os.path.splitext(os.path.basename(path))[0]
    con.execute(f"CREATE VIEW {name} AS SELECT * FROM read_parquet('{path.replace(chr(92), '/')}')")

q = lambda sql: con.execute(sql).fetchone()[0]

CHECKS = [
    ("fact has one row per booking",
     "SELECT count(*) = count(DISTINCT booking_id) FROM fact_bookings"),
    ("no zero or negative booking amounts in fact",
     "SELECT count(*) = 0 FROM fact_bookings WHERE quoted_amount <= 0"),
    ("every booking has a known client",
     "SELECT count(*) = 0 FROM fact_bookings f ANTI JOIN dim_client c USING (client_id)"),
    ("every booking has a known talent",
     "SELECT count(*) = 0 FROM fact_bookings f ANTI JOIN dim_talent t USING (talent_id)"),
    ("every booking date is in dim_date",
     "SELECT count(*) = 0 FROM fact_bookings f ANTI JOIN dim_date d ON f.booking_date = d.date"),
    ("net value = gross - refunds",
     "SELECT count(*) = 0 FROM fact_bookings WHERE net_value <> gross_value - refund_amount"),
    ("refunds never exceed what was paid",
     "SELECT count(*) = 0 FROM fact_bookings WHERE refund_amount > gross_value"),
    ("every day has an exchange rate",
     "SELECT count(*) = 0 FROM dim_date WHERE inr_to_usd IS NULL OR inr_to_eur IS NULL"),
    ("exchange rates are in a sane range",
     "SELECT bool_and(inr_to_usd BETWEEN 0.005 AND 0.02 AND inr_to_eur BETWEEN 0.005 AND 0.02) FROM dim_date"),
    ("every client city has a manager in the security table",
     "SELECT count(*) = 0 FROM (SELECT DISTINCT city FROM dim_client WHERE city <> 'Unknown') c "
     "ANTI JOIN security_user_city s USING (city)"),
    ("security e-mails are lower case",
     "SELECT count(*) = 0 FROM security_user_city WHERE user_email <> lower(user_email)"),
]

failed = 0
for label, sql in CHECKS:
    ok = bool(q(sql))
    failed += not ok
    print(f"  {'PASS' if ok else 'FAIL'}  {label}")

# Notebooks must be valid JSON and their code cells must compile
for nb in sorted(glob.glob(os.path.join(ROOT, "notebooks", "*.ipynb"))):
    try:
        cells = json.load(open(nb, encoding="utf-8"))["cells"]
        for c in cells:
            if c["cell_type"] == "code":
                compile("".join(c["source"]), nb, "exec")
        print(f"  PASS  {os.path.basename(nb)} is valid")
    except Exception as exc:
        failed += 1
        print(f"  FAIL  {os.path.basename(nb)}: {exc}")

print(f"\n{failed} check(s) failed" if failed else "\nAll checks passed")
sys.exit(1 if failed else 0)
