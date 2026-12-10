# Marketplace Analytics: Medallion Pipeline & Power BI

An end-to-end analytics project for a talent booking marketplace, where clients book singers, DJs, anchors and other artists for events. Clients pay online, and the money is held in escrow until the event is done.

I build the backend of this kind of product every day (Laravel + MySQL). This project is the other side of it: taking messy booking and payment exports, cleaning them through a bronze → silver → gold pipeline, and turning them into a Power BI report a business team can use.

![Power BI overview page](docs/screenshots/report_overview.png)

## At a glance

- **Pipeline:** bronze → silver → gold (medallion) in SQL with DuckDB, runs on any PC in about 2 seconds
- **Data quality:** 8,172 raw booking rows → 172 duplicates removed → 50 bad rows set aside in a rejected table (not silently dropped) → 0 unparsed dates
- **Model:** star schema (1 fact table, 3 dimensions) with 17 DAX measures
- **Report:** 4 pages covering overview, categories & cities, talents, and payments & refunds
- **Built for Microsoft Fabric:** the same pipeline is written as PySpark notebooks with a Data Factory pipeline design, ready to import into a Fabric workspace

## Architecture

```mermaid
flowchart LR
    A[Raw CSV exports] --> B[Bronze<br/>loaded as-is, all text]
    B --> C[Silver<br/>typed, cleaned, deduplicated]
    C --> D[Gold<br/>star schema]
    D --> E[Power BI semantic model<br/>17 DAX measures]
    E --> F[4-page report]
    C -. bad rows .-> R[silver_rejected_bookings]
```

| Layer | What happens | Tables |
|---|---|---|
| Bronze | Raw CSV loaded as-is, everything as text, plus source file and load time | `bronze_clients`, `bronze_talents`, `bronze_bookings`, `bronze_payments` |
| Silver | Types fixed, duplicates removed, two date formats parsed, statuses cleaned, bad rows set aside | `silver_*`, `silver_rejected_bookings` |
| Gold | Star schema with payments rolled up per booking: gross, refunds, net value, platform fee, escrow release | `fact_bookings`, `dim_client`, `dim_talent`, `dim_date`, `gold_daily_revenue` |

## The data

`data_generator/generate_data.py` creates 5,000 clients, 400 talents, 8,000 bookings and about 7,700 payments covering 2024–2025. No real customer data is used anywhere.

It's built to behave like a real marketplace:
- a small group of popular talents gets most of the bookings
- most clients book once, and a smaller group keeps coming back
- November to February (wedding season) is busier and more expensive
- around 12% of bookings are cancelled, with full or half refunds
- some payments fail first and succeed on a retry
- completed bookings get an escrow release date a few days after the event

The raw files are messy on purpose, because real exports usually are:

| Problem in raw data | How silver handles it |
|---|---|
| Timestamps in `yyyy-MM-dd HH:mm:ss` and `dd/MM/yyyy HH:mm` | both parsed into one timestamp |
| Statuses like `COMPLETED` or ` Refunded ` | trimmed and lower-cased |
| Duplicate booking rows from the export | one row kept per `booking_id` |
| Negative amounts from an old bug | moved to `silver_rejected_bookings` for review |
| Clients without a city | set to `Unknown` |

## Power BI

`powerbi/MarketplaceAnalytics.pbip` is a Power BI Project, so the model and report are plain text files and easy to review in git.

**Model:** `fact_bookings` joined to `dim_date`, `dim_client` and `dim_talent` (many-to-one, single direction). Auto date/time is off, and time logic goes through `dim_date`.

**Measures (DAX):** Bookings, Completed / Cancelled Bookings, Cancellation Rate, Gross Value, Refunds, Refund Rate, Net Value, Platform Fee, Net Value Last Month, Net Value MoM %, Avg Booking Value, Active Clients, Repeat Client Rate, Held In Escrow, Avg Days Booked Ahead, Failed Payment Attempts. The full list is in [powerbi/measures.dax](powerbi/measures.dax).

**Report pages:**
- **Overview:** net value, platform fee, bookings, cancellation rate, repeat client rate, monthly trend, value by category, with year and category filters
- **Categories & Cities:** value by city, cancellation rate by category, and a category summary table
- **Talents:** top talents by net value, average booking value by category, and bookings by event type
- **Payments & Refunds:** refunds, refund rate, money still held in escrow, failed payments, refunds by month, and value by payment method

A few things the report shows:
- Net value grows steadily over 2024–2025 as more talents join, and peaks in November 2025 at the start of wedding season.
- Live bands bring the most value (₹6.8 crore) from 931 bookings, while dancers are booked twice as often (1,966) but bring in less than half of that.
- About 56% of clients who booked came back for another booking.

## Run it

**1. Pipeline (free, any PC)**

```bash
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r local/requirements.txt
python local/run_pipeline.py
```

It prints row counts per layer, the data quality checks and the headline numbers:

```
  raw booking rows 8172, after dedupe 8000, rejected 50
  unparsed timestamps: bookings 0, payments 0
  gross value   INR    256,632,400
  net value     INR    228,564,450
  cancellation rate 12.6%   repeat client rate 56.2%
```

**2. Report:** open `powerbi/MarketplaceAnalytics.pbip` in Power BI Desktop (free). If your folder isn't `G:\projects\fabric-marketplace-analytics`, change the `GoldFolder` parameter under **Transform data → Edit parameters** to your `lakehouse\gold\csv\` path, then click **Refresh**.

**3. Microsoft Fabric (optional):** import the three notebooks from `notebooks/` into a Fabric workspace with a Lakehouse called `marketplace_lh`, and build the pipeline described in [pipeline/pipeline_setup.md](pipeline/pipeline_setup.md). The SQL in [sql/analysis_queries.sql](sql/analysis_queries.sql) is written for the Fabric SQL analytics endpoint.

## Repo layout

```
data_generator/   script that creates the raw CSV files
data/raw/         generated CSVs
local/            the pipeline in DuckDB SQL (runs locally)
notebooks/        the same pipeline as PySpark notebooks for Microsoft Fabric
pipeline/         Data Factory pipeline design for Fabric
sql/              analysis queries (T-SQL)
powerbi/          Power BI project: semantic model, measures and report
docs/screenshots/ report screenshots
```

## What I'd add next

- Incremental loads using a watermark on `created_at` instead of a full rebuild every run
- Loading straight from a MySQL database instead of CSV exports
- A data quality gate that fails the run when rejected rows go over a set limit
- Deploying the notebooks and pipeline on a Microsoft Fabric capacity

## Tech

Python · SQL · DuckDB · PySpark · Power BI · DAX · Power Query (M) · Microsoft Fabric notebooks (PySpark) · Git
