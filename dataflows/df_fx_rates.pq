// Dataflow Gen2: daily INR exchange rates from the Frankfurter API
// Low-code alternative to the API cell in notebooks/01_bronze_ingest.ipynb.
// In Fabric: New item > Dataflow Gen2 > Blank query > paste this,
// then set the data destination to the marketplace_lh Lakehouse, table bronze_fx_rates (Replace).
// Works the same in Power BI Desktop: Get data > Blank query > Advanced editor.
let
    StartDate = "2024-01-01",
    EndDate = "2026-06-30",
    Response = Json.Document(
        Web.Contents(
            "https://api.frankfurter.dev",
            [
                RelativePath = "v1/" & StartDate & ".." & EndDate,
                Query = [base = "INR", symbols = "USD,EUR"]
            ]
        )
    ),
    RatesTable = Record.ToTable(Response[rates]),
    Expanded = Table.ExpandRecordColumn(RatesTable, "Value", {"USD", "EUR"}, {"inr_to_usd", "inr_to_eur"}),
    Renamed = Table.RenameColumns(Expanded, {{"Name", "rate_date"}}),
    Typed = Table.TransformColumnTypes(
        Renamed,
        {{"rate_date", type date}, {"inr_to_usd", type number}, {"inr_to_eur", type number}},
        "en-US"
    ),
    NoEmptyRows = Table.SelectRows(Typed, each [inr_to_usd] <> null and [inr_to_eur] <> null)
in
    NoEmptyRows
