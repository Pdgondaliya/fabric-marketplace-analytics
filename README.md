# Marketplace Analytics on Microsoft Fabric

A Microsoft Fabric analytics project for a talent booking marketplace, where clients book singers, DJs, anchors and other artists for events. Clients pay online, and the money is held in escrow until the event is done.

I build the backend of this kind of product every day (Laravel + MySQL). This project is the analytics side of it: raw booking and payment exports go through a medallion Lakehouse (bronze → silver → gold), are orchestrated by a Data Factory pipeline, and end in a Power BI semantic model and report. Booking values are also converted to USD and EUR with daily exchange rates from a public API, managers only see their own cities through row-level security, and every change is checked by CI before it reaches `main`.

## Architecture

```mermaid
flowchart LR
    subgraph Fabric workspace
        P[Data Factory pipeline<br/>pl_marketplace_daily]
        subgraph OneLake
            L[(Lakehouse<br/>marketplace_lh)]
        end
        N1[01_bronze_ingest]
        N2[02_silver_clean]
        N3[03_gold_model]
        S[SQL analytics endpoint]
        D[Dataflow Gen2<br/>df_fx_rates]
        M[Semantic model<br/>19 DAX measures + RLS]
        R[Power BI report]
    end
    G[Raw CSV exports] -->|Copy data| L
    A[Exchange rate API] -->|requests| N1
    A -->|Web.Contents| D
    D --> L
    P --> N1 --> N2 --> N3
    N1 & N2 & N3 <--> L
    L --> S
    L --> M --> R
```

## Fabric items

| Item | Name | Purpose |
|---|---|---|
| Lakehouse | `marketplace_lh` | Holds raw files (`Files/raw`) and all bronze, silver and gold Delta tables |
| Notebook | `01_bronze_ingest` | Loads the raw CSVs and the exchange-rate API into Delta tables as-is |
| Dataflow Gen2 | `df_fx_rates` | Low-code version of the API load ([dataflows/df_fx_rates.pq](dataflows/df_fx_rates.pq)) |
| Notebook | `02_silver_clean` | Fixes types, parses dates, removes duplicates, sets bad rows aside |
| Notebook | `03_gold_model` | Builds the star schema and a daily revenue table |
| Data pipeline | `pl_marketplace_daily` | Copies the raw files in, then runs the three notebooks in order on a daily schedule |
| SQL analytics endpoint | `marketplace_lh` | T-SQL queries over the gold tables ([sql/analysis_queries.sql](sql/analysis_queries.sql)) |
| Semantic model | `MarketplaceAnalytics` | Star schema, 19 DAX measures, row-level security role `City Manager`. Direct Lake on the gold tables in Fabric. |
| Report | `MarketplaceAnalytics` | 4 pages: overview, categories & cities, talents, payments |

## Lakehouse layers

| Layer | What happens | Tables |
|---|---|---|
| Bronze | Raw CSV loaded as-is, every column as text, plus source file and load time. A bad value in the source can never break the load. | `bronze_clients`, `bronze_talents`, `bronze_bookings`, `bronze_payments`, `bronze_fx_rates`, `bronze_security_user_city` |
| Silver | Types fixed, two date formats parsed, statuses cleaned, duplicates removed, invalid rows moved aside | `silver_*`, `silver_rejected_bookings` |
| Gold | Star schema. Payments are rolled up per booking into gross value, refunds, net value, platform fee and escrow release date. | `fact_bookings`, `dim_client`, `dim_talent`, `dim_date` (with daily INR→USD/EUR rates), `security_user_city`, `gold_daily_revenue` |

## Notebooks

**[01_bronze_ingest](notebooks/01_bronze_ingest.ipynb)**
Reads each file from `Files/raw` with `inferSchema` off, so every column stays a string. Adds `_source_file` from `_metadata.file_path` and an `_ingested_at` timestamp, then saves each one as a Delta table with `saveAsTable`.

It also calls the [Frankfurter API](https://frankfurter.dev) (European Central Bank rates, free, no key) with `requests`, with a timeout and retries, and saves the daily INR→USD/EUR rates as `bronze_fx_rates`, keeping the API URL as the source for lineage.

**[02_silver_clean](notebooks/02_silver_clean.ipynb)**
- `parse_ts()` checks the shape of each value with a regex and parses either `yyyy-MM-dd HH:mm:ss` or `dd/MM/yyyy HH:mm`, so mixed formats end up as one clean timestamp.
- Statuses are trimmed and lower-cased (`COMPLETED`, ` Refunded ` → `completed`, `refunded`).
- `dropDuplicates` keeps one row per business key.
- Bookings with a zero or negative amount go to `silver_rejected_bookings` instead of being deleted, so they can be reviewed.
- Finishes with checks: no null timestamps, and only the expected status values.

**[03_gold_model](notebooks/03_gold_model.ipynb)**
- Rolls payments up per booking. Failed payment attempts are counted but not added to the value, and refunds are subtracted to get net value. A 15% platform fee is calculated on net value.
- `dim_client` gets first booking date, total bookings and an `is_repeat_client` flag.
- `dim_date` is generated with `sequence()` to cover every booking and event date, with year, month, quarter, weekend and wedding-season flags.
- Exchange rates exist only for working days, so `dim_date` takes the last known rate for weekends and holidays (`last(..., ignorenulls=True)` over a window).
- `security_user_city` maps each manager's e-mail to the cities they may see.
- `gold_daily_revenue` is a small pre-aggregated table for quick SQL checks.

## Data pipeline

`pl_marketplace_daily`: a ForEach over the four file names runs a **Copy data** activity (HTTP source → Lakehouse `Files/raw`), then the three **Notebook** activities run in order, each on success of the previous one. Schedule: daily, 06:00 IST. The full setup is in [pipeline/pipeline_setup.md](pipeline/pipeline_setup.md).

## Data

`data_generator/generate_data.py` creates 5,000 clients, 400 talents, 8,000 bookings and about 7,700 payments covering 2024–2025. No real customer data is used.

It's built to behave like a real marketplace:
- a small group of popular talents gets most of the bookings
- most clients book once, and a smaller group keeps coming back
- November to February (wedding season) is busier and more expensive
- around 12% of bookings are cancelled, with full or half refunds
- some payments fail first and succeed on a retry

The raw files are deliberately messy, because real exports are:

| Problem in raw data | Silver rule |
|---|---|
| Timestamps in two formats | both parsed into one timestamp |
| Statuses like `COMPLETED` or ` Refunded ` | trimmed and lower-cased |
| Duplicate booking rows | one row per `booking_id` |
| Negative amounts from an old bug | moved to `silver_rejected_bookings` |
| Clients without a city | set to `Unknown` |
| API rates as text, gaps on weekends | cast to numbers in silver, gaps filled in gold |

With the sample data, these rules turn 8,172 raw booking rows into 8,000 unique bookings, set 50 invalid ones aside, and leave 0 unparsed timestamps.

## Semantic model & report

Star schema: `fact_bookings` joined to `dim_date`, `dim_client` and `dim_talent` (many-to-one, single direction). Auto date/time is off, and time logic goes through `dim_date`.

**DAX measures:** Bookings, Completed / Cancelled Bookings, Cancellation Rate, Gross Value, Refunds, Refund Rate, Net Value, Platform Fee, Net Value Last Month, Net Value MoM %, Avg Booking Value, Active Clients, Repeat Client Rate, Held In Escrow, Avg Days Booked Ahead, Failed Payment Attempts, Net Value (USD), Net Value (EUR). See [powerbi/measures.dax](powerbi/measures.dax).

**Row-level security:** dynamic RLS. The `City Manager` role filters `dim_client` to the cities mapped to the signed-in user in `security_user_city`, using `USERPRINCIPALNAME()`. In Power BI Desktop, try **Modeling → View as → City Manager + Other user** `west.manager@example.com` to see only Mumbai, Pune, Ahmedabad and Surat.

**Storage mode:** in Fabric the model runs in **Direct Lake** on the gold Delta tables, so there is no import refresh to schedule. The local `.pbip` uses Import from CSV, because Direct Lake needs a Fabric capacity.

The model and report are saved as a Power BI Project (`powerbi/MarketplaceAnalytics.pbip`, TMDL + PBIR), so every measure and visual can be reviewed in git.

![Power BI report – overview page](docs/screenshots/report_overview.png)

A few things the report shows:
- Net value grows steadily over 2024–2025 as more talents join, and peaks in November 2025 at the start of wedding season.
- Live bands bring the most value (₹6.8 crore) from 931 bookings, while dancers are booked twice as often (1,966) but bring in less than half of that.
- About 56% of clients who booked came back for another booking.
- Total net value is ₹22.9 crore, about $2.63 million or €2.34 million at each booking day's exchange rate.

## Deploy on Microsoft Fabric

1. Create a workspace on a Fabric capacity (F2 is enough) and a Lakehouse named `marketplace_lh`.
2. Workspace → **Import → Notebook** → upload the three files from `notebooks/` and attach each to `marketplace_lh`.
3. Build `pl_marketplace_daily` as described in [pipeline/pipeline_setup.md](pipeline/pipeline_setup.md) and run it.
4. From the Lakehouse, **New semantic model** (Direct Lake) with `fact_bookings`, `dim_client`, `dim_talent`, `dim_date` and `security_user_city`. Add the relationships and measures from [powerbi/measures.dax](powerbi/measures.dax), and the `City Manager` role (**Manage roles**).
5. Optional: create Dataflow Gen2 `df_fx_rates` from [dataflows/df_fx_rates.pq](dataflows/df_fx_rates.pq) as the low-code API load.
6. Connect the workspace to Git and set up Dev → Test → Prod as described in [deployment/README.md](deployment/README.md).
7. Run the queries in [sql/analysis_queries.sql](sql/analysis_queries.sql) on the SQL analytics endpoint.

## Local testing

`local/run_pipeline.py` runs the same bronze/silver/gold rules with DuckDB, which is handy for checking logic changes quickly without a capacity. The Power BI project reads its gold output.

```bash
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r local/requirements.txt
python local/run_pipeline.py
python tests/check_gold.py          # data quality checks, same as CI
python data_generator/fetch_fx_rates.py   # optional: refresh the API snapshot
```

## CI and deployment

GitHub Actions ([.github/workflows/ci.yml](.github/workflows/ci.yml)) runs the full pipeline and 14 data quality checks on every push and pull request: one row per booking, no orphan keys, net = gross − refunds, an exchange rate for every day, a manager for every city, valid notebooks. Branching, Fabric Git integration, the Dev → Test → Prod deployment pipeline and workspace security are in [deployment/README.md](deployment/README.md).

To open the report locally, open `powerbi/MarketplaceAnalytics.pbip` in Power BI Desktop. Set the `GoldFolder` parameter (**Transform data → Edit parameters**) to your `lakehouse\gold\csv\` path, then click **Refresh**.

## Repo layout

```
notebooks/        Fabric notebooks: 01 bronze, 02 silver, 03 gold (PySpark)
pipeline/         Data Factory pipeline design
dataflows/        Dataflow Gen2 (Power Query M) for the API load
deployment/       Git, dev/test/prod deployment and security
.github/workflows/ CI: pipeline + data quality checks
tests/            data quality checks on the gold layer
sql/              T-SQL for the SQL analytics endpoint
powerbi/          Power BI project: semantic model, measures and report
data_generator/   creates the raw CSV files and fetches the API snapshot
data/raw/         generated CSVs (the pipeline's Copy activity reads these)
local/            DuckDB version for local testing
docs/screenshots/ report screenshots
```

## Next steps

- Incremental loads using a watermark on `created_at` instead of a full overwrite
- Loading straight from MySQL through a Fabric connection instead of CSV exports
- Run the same data quality checks inside the Fabric pipeline and stop it when they fail

## Tech

Microsoft Fabric (Lakehouse, OneLake, Data Factory pipelines, Dataflow Gen2, Notebooks, SQL analytics endpoint, Direct Lake) · PySpark · Delta Lake · T-SQL · Power BI · DAX · row-level security · Power Query (M) · REST API · Python · DuckDB · GitHub Actions
