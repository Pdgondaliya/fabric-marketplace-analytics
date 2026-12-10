"""
Downloads daily INR exchange rates (to USD and EUR) from the free Frankfurter
API, which publishes European Central Bank reference rates. No API key needed.

This is the "third-party API" source of the project. The Fabric bronze
notebook calls the same API live; this script saves a snapshot to
data/raw/fx_rates.csv so the local pipeline and CI can run offline.

Run:
    python data_generator/fetch_fx_rates.py
"""

import csv
import json
import os
import time
import urllib.request

API = "https://api.frankfurter.dev/v1/{start}..{end}?base=INR&symbols=USD,EUR"
START, END = "2024-01-01", "2026-06-30"   # covers every booking and event date
OUT = os.path.join(os.path.dirname(__file__), "..", "data", "raw", "fx_rates.csv")


def fetch(url, attempts=3):
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "marketplace-analytics-demo"})
            with urllib.request.urlopen(req, timeout=30) as resp:
                return json.load(resp)
        except Exception as exc:  # network hiccup: wait and retry
            if i == attempts - 1:
                raise
            print(f"retry {i + 1} after error: {exc}")
            time.sleep(2 ** i)


def main():
    data = fetch(API.format(start=START, end=END))
    rows = sorted(
        (day, rates["USD"], rates["EUR"])
        for day, rates in data["rates"].items()
        if "USD" in rates and "EUR" in rates
    )
    with open(OUT, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["rate_date", "inr_to_usd", "inr_to_eur"])
        w.writerows(rows)
    print(f"fx_rates.csv: {len(rows)} days, {rows[0][0]} to {rows[-1][0]}")


if __name__ == "__main__":
    main()
