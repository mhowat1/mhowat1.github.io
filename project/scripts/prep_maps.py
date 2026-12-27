"""
Prepare the data for the world map's three views: projected warming, extra warm-spell days,
and climate vulnerability.

Inputs:
  data/clean/cckp_tas_anomaly_countries.csv   made by scripts/fetch_cckp.py (World Bank CCKP)
  data/raw/countries-50m.json                 world-atlas v2 TopoJSON (downloaded here if missing)

Output:
  data/clean/map_warming.csv                  one row per country x scenario x period, with the
                                              numeric ISO code the map file uses (iso_num), a
                                              country name for tooltips, and join_key
                                              (iso_num|scenario|period) for the Vega-Lite lookup
  data/clean/map_vulnerability.csv            one row per country: ND-GAIN vulnerability and, where
                                              the ND-GAIN download has them, its three parts
  data/clean/map_warm_spells.csv              one row per country: projected extra warm-spell days
                                              per year, 2040-2070 vs 1960-1990 (from ND-GAIN)

Why this step is needed:
  CCKP identifies countries by ISO 3166 alpha-3 codes (IND). The world-atlas map identifies them by
  ISO 3166 numeric codes stored as 3-character strings ("356", "004"). This script adds the numeric
  code so Vega-Lite can join the two.

Map source: world-atlas v2, built from Natural Earth 1:50m boundaries (ISC licence)
  https://github.com/topojson/world-atlas
  Natural Earth draws de facto boundaries, including in disputed areas such as Kashmir.

Usage:
  python scripts/prep_maps.py
"""

import json
import sys
from pathlib import Path

import pandas as pd
import pycountry
import requests

from sources import load_ndgain_parts, load_ndgain_warm_spells

TOPO_URL = "https://cdn.jsdelivr.net/npm/world-atlas@2/countries-50m.json"

ROOT = Path(__file__).resolve().parent.parent
TOPO_FILE = ROOT / "data" / "raw" / "countries-50m.json"
CCKP_FILE = ROOT / "data" / "clean" / "cckp_tas_anomaly_countries.csv"
OUT_FILE = ROOT / "data" / "clean" / "map_warming.csv"
VULN_FILE = ROOT / "data" / "clean" / "map_vulnerability.csv"
WARM_SPELL_FILE = ROOT / "data" / "clean" / "map_warm_spells.csv"


def get_topojson():
    if not TOPO_FILE.exists():
        print(f"Downloading {TOPO_URL}")
        TOPO_FILE.parent.mkdir(parents=True, exist_ok=True)
        r = requests.get(TOPO_URL, timeout=60)
        r.raise_for_status()
        TOPO_FILE.write_bytes(r.content)
    return json.loads(TOPO_FILE.read_text())


def iso3_to_numeric(iso3):
    """Return the ISO numeric code as a 3-character string, or None if not found."""
    country = pycountry.countries.get(alpha_3=iso3)
    return country.numeric if country else None  # pycountry already zero-pads, e.g. "004"


def main():
    if not CCKP_FILE.exists():
        sys.exit(f"Missing {CCKP_FILE}. Run scripts/fetch_cckp.py first.")

    # Map file: numeric id -> country name
    topo = get_topojson()
    geoms = topo["objects"]["countries"]["geometries"]
    map_names = {g["id"]: g["properties"]["name"] for g in geoms if g.get("id")}
    map_no_id = sorted(g["properties"]["name"] for g in geoms if not g.get("id"))

    # Read iso codes as strings so nothing gets turned into a number
    df = pd.read_csv(CCKP_FILE, dtype={"iso3": str})

    # --- Checks on the CCKP data ---
    value_cols = ["anomaly_p10", "anomaly_median", "anomaly_p90"]
    missing = df[df[value_cols].isna().any(axis=1)]
    out_of_order = df[
        (df["anomaly_p10"] > df["anomaly_median"]) | (df["anomaly_median"] > df["anomaly_p90"])
    ]

    # --- Join codes ---
    codes = pd.DataFrame({"iso3": sorted(df["iso3"].unique())})
    codes["iso_num"] = codes["iso3"].map(iso3_to_numeric)
    codes["name"] = codes["iso_num"].map(map_names)

    # Country name: map file first, pycountry as a fallback
    def fallback_name(row):
        if pd.notna(row["name"]):
            return row["name"]
        c = pycountry.countries.get(alpha_3=row["iso3"])
        return c.name if c else row["iso3"]

    codes["name"] = codes.apply(fallback_name, axis=1)

    no_iso = codes[codes["iso_num"].isna()]["iso3"].tolist()
    not_on_map = codes[codes["iso_num"].notna() & ~codes["iso_num"].isin(map_names)]
    map_without_data = sorted(
        name for num, name in map_names.items() if num not in set(codes["iso_num"].dropna())
    )

    out = df.merge(codes, on="iso3", how="left")
    out = out[out["iso_num"].notna()]  # rows that can't be drawn are dropped (listed below)
    # Key the chart uses to join map shapes to the selected scenario and period.
    # Joining from shapes to data (not the other way round) means countries whose code
    # appears on more than one shape in the map file (e.g. Australia) are all coloured.
    out["join_key"] = out["iso_num"] + "|" + out["scenario"] + "|" + out["period"]
    out = out[["iso3", "iso_num", "name", "scenario", "period", "join_key"] + value_cols]
    out = out.sort_values(["iso3", "scenario", "period"])
    out.to_csv(OUT_FILE, index=False)

    # --- Report ---
    print(f"CCKP rows: {len(df)}, countries: {df['iso3'].nunique()}")
    print(f"Saved {len(out)} rows for {out['iso3'].nunique()} countries to {OUT_FILE}\n")
    print(f"Rows with missing values: {len(missing)}")
    print(f"Rows where p10 <= median <= p90 fails: {len(out_of_order)}")
    print(f"\nCCKP codes with no ISO numeric code (dropped): {no_iso or 'none'}")
    print(
        "CCKP countries not in the 50m map (dropped): "
        f"{not_on_map[['iso3', 'name']].values.tolist() or 'none'}"
    )
    print(f"Map shapes with no id (always grey): {map_no_id}")
    print(f"Map countries with no CCKP data (grey): {map_without_data or 'none'}")

    # --- Vulnerability map: one row per ND-GAIN country
    vuln = load_ndgain_parts(skip=True)
    vuln["iso_num"] = vuln["iso3"].map(iso3_to_numeric)
    vuln["name"] = vuln["iso_num"].map(map_names)
    vuln["name"] = vuln.apply(
        lambda r: r["name"] if pd.notna(r["name"])
        else (pycountry.countries.get(alpha_3=r["iso3"]).name if pycountry.countries.get(alpha_3=r["iso3"]) else r["iso3"]),
        axis=1,
    )
    parts = [c for c in ["exposure", "sensitivity", "capacity"] if c in vuln.columns]
    vuln = vuln[vuln["iso_num"].notna()][["iso3", "iso_num", "name", "vulnerability"] + parts + ["vulnerability_year"]]
    vuln.sort_values("iso3").to_csv(VULN_FILE, index=False)
    print(f"\nSaved {len(vuln)} countries to {VULN_FILE} (parts included: {parts or 'none'})")
    print(f"Vulnerability range: {vuln['vulnerability'].min():.2f} to {vuln['vulnerability'].max():.2f}")

    # --- Warm spells: one row per country
    spells = load_ndgain_warm_spells(skip=True)
    spells["iso_num"] = spells["iso3"].map(iso3_to_numeric)
    spells["name"] = spells["iso_num"].map(map_names)
    unmatched = spells[spells["name"].isna()]["iso3"].tolist()
    spells = spells.dropna(subset=["name"])[["iso3", "iso_num", "name", "warm_spell_days"]]
    spells.sort_values("iso3").to_csv(WARM_SPELL_FILE, index=False)
    print(f"\nSaved {len(spells)} countries to {WARM_SPELL_FILE} (not on the map: {unmatched or 'none'})")
    print(f"Extra warm-spell days: {spells['warm_spell_days'].min():.0f} to {spells['warm_spell_days'].max():.0f}")


if __name__ == "__main__":
    main()
