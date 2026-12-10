"""
Runs the whole bronze -> silver -> gold pipeline on your own PC, for free.

It follows the same steps as the three Fabric notebooks, but uses DuckDB
(SQL) instead of Spark, and writes Parquet files into a local "lakehouse"
folder instead of OneLake. The gold tables are also saved as CSV so Power BI
Desktop can load them directly.

Setup (once):
    python -m venv .venv
    .venv\\Scripts\\activate          (Windows)   |   source .venv/bin/activate   (Mac/Linux)
    pip install -r local/requirements.txt

Run:
    python local/run_pipeline.py

Output:
    lakehouse/bronze/*.parquet
    lakehouse/silver/*.parquet
    lakehouse/gold/*.parquet  +  lakehouse/gold/csv/*.csv  (for Power BI Desktop)
"""

import os
import duckdb

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
RAW = os.path.join(ROOT, "data", "raw")
LAKE = os.path.join(ROOT, "lakehouse")
PLATFORM_FEE_RATE = 0.15

con = duckdb.connect()


def p(*parts):
    # DuckDB is happy with forward slashes on every OS
    return os.path.join(*parts).replace("\\", "/")


def save(layer, name, sql, csv=False):
    os.makedirs(p(LAKE, layer), exist_ok=True)
    con.execute(f"CREATE OR REPLACE TABLE {name} AS {sql}")
    con.execute(f"COPY {name} TO '{p(LAKE, layer, name + '.parquet')}' (FORMAT parquet)")
    if csv:
        os.makedirs(p(LAKE, layer, "csv"), exist_ok=True)
        con.execute(f"COPY {name} TO '{p(LAKE, layer, 'csv', name + '.csv')}' (HEADER)")
    rows = con.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
    print(f"  {name:<26} {rows:>6} rows")


# Same parsing rule as the silver notebook: two timestamp formats in the raw files
con.execute(r"""
CREATE MACRO parse_ts(s) AS
    CASE
        WHEN regexp_matches(trim(s), '^\d{4}-\d{2}-\d{2}') THEN try_strptime(trim(s), '%Y-%m-%d %H:%M:%S')
        WHEN regexp_matches(trim(s), '^\d{2}/\d{2}/\d{4}') THEN try_strptime(trim(s), '%d/%m/%Y %H:%M')
    END
""")


def bronze():
    print("Bronze: raw files loaded as text")
    # fx_rates.csv is a snapshot of the exchange-rate API (data_generator/fetch_fx_rates.py);
    # the Fabric notebook calls the API live instead
    for name in ["clients", "talents", "bookings", "payments", "fx_rates", "security_user_city"]:
        save("bronze", f"bronze_{name}", f"""
            SELECT *, filename AS _source_file, now() AS _ingested_at
            FROM read_csv('{p(RAW, name + '.csv')}', header = true, all_varchar = true, filename = true)
        """)


def silver():
    print("Silver: cleaned and typed")
    save("silver", "silver_clients", """
        SELECT DISTINCT ON (client_id)
            client_id,
            trim(full_name) AS full_name,
            coalesce(nullif(trim(city), ''), 'Unknown') AS city,
            parse_ts(signed_up_at) AS signed_up_at
        FROM bronze_clients
    """)
    save("silver", "silver_talents", """
        SELECT DISTINCT ON (talent_id)
            talent_id,
            trim(full_name) AS full_name,
            trim(category) AS category,
            trim(city) AS city,
            CAST(base_price AS INTEGER) AS base_price,
            CAST(rating AS DOUBLE) AS rating,
            parse_ts(joined_at) AS joined_at
        FROM bronze_talents
    """)
    con.execute("""
        CREATE OR REPLACE TEMP TABLE _bookings AS
        SELECT DISTINCT ON (booking_id)
            booking_id, client_id, talent_id,
            trim(category) AS category,
            trim(city) AS city,
            trim(event_type) AS event_type,
            CAST(event_date AS DATE) AS event_date,
            CAST(amount AS INTEGER) AS amount,
            lower(trim(status)) AS status,
            parse_ts(created_at) AS created_at
        FROM bronze_bookings
    """)
    save("silver", "silver_rejected_bookings", "SELECT * FROM _bookings WHERE amount <= 0")
    save("silver", "silver_bookings", "SELECT * FROM _bookings WHERE amount > 0")
    save("silver", "silver_payments", """
        SELECT DISTINCT ON (payment_id)
            payment_id, booking_id,
            CAST(amount AS INTEGER) AS amount,
            trim(method) AS method,
            lower(trim(status)) AS status,
            parse_ts(paid_at) AS paid_at,
            CAST(refund_amount AS INTEGER) AS refund_amount,
            parse_ts(escrow_released_at) AS escrow_released_at
        FROM bronze_payments
    """)
    save("silver", "silver_fx_rates", """
        SELECT DISTINCT ON (rate_date)
            CAST(rate_date AS DATE) AS rate_date,
            CAST(inr_to_usd AS DOUBLE) AS inr_to_usd,
            CAST(inr_to_eur AS DOUBLE) AS inr_to_eur
        FROM bronze_fx_rates
        WHERE inr_to_usd IS NOT NULL AND inr_to_eur IS NOT NULL
    """)
    save("silver", "silver_security_user_city", """
        SELECT DISTINCT lower(trim(user_email)) AS user_email, trim(city) AS city
        FROM bronze_security_user_city
    """)


def gold():
    print("Gold: star schema")
    save("gold", "fact_bookings", f"""
        WITH pay AS (
            SELECT
                booking_id,
                sum(CASE WHEN status <> 'failed' THEN amount ELSE 0 END) AS gross_value,
                sum(coalesce(refund_amount, 0)) AS refund_amount,
                sum(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) AS failed_attempts,
                max(CASE WHEN status <> 'failed' THEN method END) AS payment_method,
                max(escrow_released_at) AS escrow_released_at
            FROM silver_payments
            GROUP BY booking_id
        )
        SELECT
            b.booking_id, b.client_id, b.talent_id, b.category, b.city, b.event_type, b.status,
            CAST(b.created_at AS DATE) AS booking_date,
            b.event_date,
            datediff('day', CAST(b.created_at AS DATE), b.event_date) AS days_booked_ahead,
            b.amount AS quoted_amount,
            coalesce(p.gross_value, 0) AS gross_value,
            coalesce(p.refund_amount, 0) AS refund_amount,
            coalesce(p.gross_value, 0) - coalesce(p.refund_amount, 0) AS net_value,
            round((coalesce(p.gross_value, 0) - coalesce(p.refund_amount, 0)) * {PLATFORM_FEE_RATE}, 2) AS platform_fee,
            coalesce(p.failed_attempts, 0) AS failed_payment_attempts,
            p.payment_method,
            CAST(p.escrow_released_at AS DATE) AS escrow_released_date
        FROM silver_bookings b
        LEFT JOIN pay p USING (booking_id)
    """, csv=True)
    save("gold", "dim_client", """
        SELECT
            c.client_id, c.full_name, c.city,
            CAST(c.signed_up_at AS DATE) AS signed_up_date,
            s.first_booking_date,
            coalesce(s.total_bookings, 0) AS total_bookings,
            coalesce(s.total_bookings, 0) > 1 AS is_repeat_client
        FROM silver_clients c
        LEFT JOIN (
            SELECT client_id, min(booking_date) AS first_booking_date, count(*) AS total_bookings
            FROM fact_bookings GROUP BY client_id
        ) s USING (client_id)
    """, csv=True)
    save("gold", "dim_talent", """
        SELECT talent_id, full_name, category, city, base_price, rating, CAST(joined_at AS DATE) AS joined_date
        FROM silver_talents
    """, csv=True)
    save("gold", "dim_date", """
        WITH bounds AS (
            SELECT least(min(booking_date), min(event_date)) AS lo,
                   greatest(max(booking_date), max(event_date)) AS hi
            FROM fact_bookings
        )
        , days AS (
            SELECT CAST(d AS DATE) AS d FROM bounds, generate_series(bounds.lo, bounds.hi, INTERVAL 1 DAY) AS t(d)
        )
        SELECT
            CAST(d AS DATE) AS date,
            year(d) AS year,
            month(d) AS month_no,
            strftime(d, '%b') AS month,
            strftime(d, '%Y-%m') AS year_month,
            'Q' || quarter(d) AS quarter,
            strftime(d, '%a') AS weekday,
            dayofweek(d) IN (0, 6) AS is_weekend,
            month(d) IN (11, 12, 1, 2) AS is_wedding_season,
            -- rates exist only for working days: take the last known rate on or before the day
            fx.inr_to_usd,
            fx.inr_to_eur
        FROM days
        ASOF LEFT JOIN silver_fx_rates fx ON days.d >= fx.rate_date
        ORDER BY date
    """, csv=True)
    save("gold", "security_user_city", "SELECT * FROM silver_security_user_city ORDER BY user_email, city", csv=True)
    save("gold", "gold_daily_revenue", """
        SELECT
            booking_date,
            count(*) AS bookings,
            sum(CASE WHEN status = 'cancelled' THEN 1 ELSE 0 END) AS cancellations,
            sum(gross_value) AS gross_value,
            sum(refund_amount) AS refunds,
            sum(net_value) AS net_value,
            sum(platform_fee) AS platform_fee
        FROM fact_bookings
        GROUP BY booking_date
        ORDER BY booking_date
    """, csv=True)


def checks():
    print("\nChecks")
    q = lambda sql: con.execute(sql).fetchone()[0]
    print(f"  raw booking rows {q('SELECT count(*) FROM bronze_bookings')}, "
          f"after dedupe {q('SELECT count(*) FROM _bookings')}, "
          f"rejected {q('SELECT count(*) FROM silver_rejected_bookings')}")
    print(f"  unparsed timestamps: bookings {q('SELECT count(*) FROM silver_bookings WHERE created_at IS NULL')}, "
          f"payments {q('SELECT count(*) FROM silver_payments WHERE paid_at IS NULL')}")
    print("  booking statuses:", dict(con.execute(
        "SELECT status, count(*) FROM silver_bookings GROUP BY 1 ORDER BY 1").fetchall()))
    print("  payment statuses:", dict(con.execute(
        "SELECT status, count(*) FROM silver_payments GROUP BY 1 ORDER BY 1").fetchall()))

    print("\nHeadline numbers")
    gross, refunds, net, fee, cancel = con.execute("""
        SELECT sum(gross_value), sum(refund_amount), sum(net_value), sum(platform_fee),
               avg(CASE WHEN status = 'cancelled' THEN 1.0 ELSE 0 END)
        FROM fact_bookings
    """).fetchone()
    repeat = q("SELECT avg(CASE WHEN is_repeat_client THEN 1.0 ELSE 0 END) FROM dim_client WHERE total_bookings > 0")
    print(f"  gross value   INR {gross:>14,.0f}")
    print(f"  refunds       INR {refunds:>14,.0f}")
    print(f"  net value     INR {net:>14,.0f}")
    print(f"  platform fee  INR {fee:>14,.0f}")
    print(f"  cancellation rate {cancel:.1%}   repeat client rate {repeat:.1%}")


if __name__ == "__main__":
    bronze()
    silver()
    gold()
    checks()
    print(f"\nDone. Power BI Desktop: Get data > Text/CSV > {p(LAKE, 'gold', 'csv')}")
