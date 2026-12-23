"""
Fetch projected warming by country from the World Bank Climate Change Knowledge Portal (CCKP).

Chart 1: projected change in annual mean temperature (degrees C) vs the 1995-2014 baseline,
by emissions scenario, period and model-ensemble percentile, for every country.

Source:   World Bank, Climate Change Knowledge Portal, CMIP6 0.25-degree collection
          https://climateknowledgeportal.worldbank.org/download-data
Data DOI: https://doi.org/10.57966/b54h-7s87
Licence:  World Bank Open Data Policy (CC BY 4.0)
API docs: https://climateknowledgeportal.worldbank.org/download-data
Metadata: https://climateknowledgeportal.worldbank.org/media/document/metatag.pdf

URL pattern (one call = one scenario x period x percentile, all countries):
  {BASE}/cmip6-x0.25_climatology_tas_anomaly_annual_{period}_{percentile}_{scenario}_ensemble_all_mean/all_countries?_format=json

# template GET https://datacatalogapi.worldbank.org/ddhxext/v3/cckp/{collection-code}_{type-code}_{variable-code}_{product-code}_{aggregation-code}_{period-code}_{percentile-code}_{scenario-code}_{model-code}_{model-calculation-code}_{statistic-code}/{geocode}?_format=json

Response shape:
  {"metadata": {...}, "data": {"IND": {"2040-07": 1.18}, "BRA": {...}, ...}}
  The date key is the midpoint of the 20-year period; the value is the anomaly in degrees C.

Usage:
  python scripts/fetch_cckp.py          # all scenarios, periods and percentiles
  python scripts/fetch_cckp.py --test   # one call for India only, prints the raw response
"""

import argparse
import json
import sys
import time
from pathlib import Path

import pandas as pd
import requests

BASE = "https://datacatalogapi.worldbank.org/ddhxext/v3/cckp"

SCENARIOS = ["ssp126", "ssp245", "ssp370", "ssp585"]
PERIODS = ["2040-2059", "2080-2099"]
PERCENTILES = ["p10", "median", "p90"]  # spread across the climate-model ensemble

# Paths relative to the project folder (this script lives in scripts/)
ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw" / "cckp"
CLEAN_FILE = ROOT / "data" / "clean" / "cckp_tas_anomaly_countries.csv"


def build_url(scenario, period, percentile, geocode="all_countries"):
    code = (
        f"cmip6-x0.25_climatology_tas_anomaly_annual_{period}_"
        f"{percentile}_{scenario}_ensemble_all_mean"
    )
    return f"{BASE}/{code}/{geocode}?_format=json"


def fetch(url, retries=3):
    for attempt in range(1, retries + 1):
        try:
            r = requests.get(url, timeout=60)
            r.raise_for_status()
            payload = r.json()
            if payload.get("metadata", {}).get("status") != "success":
                raise ValueError(f"API status not success: {payload.get('metadata')}")
            return payload
        except (requests.RequestException, ValueError) as err:
            print(f"  attempt {attempt} failed: {err}")
            time.sleep(2 * attempt)
    return None


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test", action="store_true", help="one call for India only")
    args = parser.parse_args()

    if args.test:
        url = build_url("ssp245", "2040-2059", "median", geocode="IND")
        print(url)
        print(json.dumps(fetch(url), indent=2))
        return

    RAW_DIR.mkdir(parents=True, exist_ok=True)
    CLEAN_FILE.parent.mkdir(parents=True, exist_ok=True)

    rows, failed = [], []
    for scenario in SCENARIOS:
        for period in PERIODS:
            for pct in PERCENTILES:
                url = build_url(scenario, period, pct)
                print(f"{scenario} {period} {pct}")
                payload = fetch(url)
                if payload is None:
                    failed.append(url)
                    continue

                # Keep the raw response so the clean file can be rebuilt without re-downloading
                (RAW_DIR / f"tas_anomaly_{scenario}_{period}_{pct}.json").write_text(
                    json.dumps(payload)
                )

                for iso3, values in payload["data"].items():
                    for date_key, value in values.items():
                        rows.append(
                            {
                                "iso3": iso3,
                                "scenario": scenario,
                                "period": period,
                                "percentile": pct,
                                "anomaly_c": value,
                            }
                        )
                time.sleep(0.5)  # be polite to the API

    if not rows:
        sys.exit("No data returned. Run with --test to check the API.")

    long = pd.DataFrame(rows)

    # One row per country x scenario x period, with the model range side by side
    wide = (
        long.pivot_table(
            index=["iso3", "scenario", "period"],
            columns="percentile",
            values="anomaly_c",
        )
        .reset_index()
        .rename(columns={"p10": "anomaly_p10", "median": "anomaly_median", "p90": "anomaly_p90"})
    )
    wide.columns.name = None
    wide = wide.sort_values(["iso3", "scenario", "period"])
    wide.to_csv(CLEAN_FILE, index=False)

    print(f"\nSaved {len(wide)} rows for {wide['iso3'].nunique()} countries to {CLEAN_FILE}")
    print(wide[wide["iso3"] == "IND"].to_string(index=False))
    if failed:
        print(f"\n{len(failed)} calls failed:")
        print("\n".join(failed))


if __name__ == "__main__":
    main()