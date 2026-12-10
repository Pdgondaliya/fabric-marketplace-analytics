# Data Factory pipeline: `pl_marketplace_daily`

The pipeline pulls the raw CSV files straight from this GitHub repo over HTTP, drops them into the Lakehouse, then runs the three notebooks in order. One click (or the schedule) refreshes everything.

```
ForEach file ──> Copy data (HTTP -> Lakehouse Files/raw)
      │
      ▼
01_bronze_ingest ──> 02_silver_clean ──> 03_gold_model
```

## 1. Parameter and variable

On the pipeline canvas (click empty space) → **Parameters**:

| Name | Type | Default |
|---|---|---|
| `files` | Array | `["clients.csv","talents.csv","bookings.csv","payments.csv","security_user_city.csv"]` |

## 2. ForEach + Copy data

1. Add a **ForEach** activity. Settings → Items: `@pipeline().parameters.files`, tick **Sequential**.
2. Inside it, add **Copy data**:
   - **Source**: new connection → **HTTP**, base URL `https://raw.githubusercontent.com/Pdgondaliya/fabric-marketplace-analytics/main/data/raw/`, authentication Anonymous.
     Relative URL: `@item()`. File format: DelimitedText, first row as header.
   - **Destination**: the `marketplace_lh` Lakehouse → **Files**, folder `raw`, file name `@item()`.

## 3. Notebooks

After the ForEach, add three **Notebook** activities and link them with the green *On success* arrow:
`01_bronze_ingest` → `02_silver_clean` → `03_gold_model`.

## 4. Schedule

**Run** → **Schedule** → daily, 06:00 (India Standard Time). Turn it off once you have your screenshots so the trial capacity isn't used for nothing.

## 5. Check a run

**Monitor** (left bar) shows every run with the time each step took. Take a screenshot of a green run for the README.
