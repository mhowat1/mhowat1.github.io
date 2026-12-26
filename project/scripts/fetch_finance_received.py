"""
Who receives adaptation finance: vulnerability vs adaptation finance received per person.

Sources (download and citation details in scripts/sources.py, except CRDF below)
  - ND-GAIN vulnerability, 2026 release
  - OECD DAC Climate-related Development Finance, recipient perspective (CRDF-RP)
    https://webfs.oecd.org/climate/RecipientPerspective/
    One row per activity. Uses the column "Adaptation-related development finance -
    Commitment - <year> USD thousand" (constant prices), which already includes activities
    that target both adaptation and mitigation ("overlap").
  - World Bank population, regions and income groups

Method
  - Adaptation finance is averaged over YEARS (commitments are lumpy: one big loan can land
    in a single year), then divided by average population over the same years.
  - Regional and unallocated flows (e.g. "Africa, regional") can't be assigned to a country
    and are dropped. The script reports how much money that is.
  - Countries with no CRDF commitments are kept with 0 and crdf_recipient = False
    (mostly high-income countries, which are not eligible recipients).

Output: data/clean/finance_received.csv

Usage:
  python scripts/fetch_finance_received.py
  python scripts/fetch_finance_received.py --skip-download
"""

import argparse
import re
import sys

import country_converter as coco
import pandas as pd

from sources import CLEAN, RAW, download, find_column, read_oecd_excel, load_ndgain, load_wb_countries, load_wb_population

YEARS = [2022, 2023, 2024]
CRDF_URL = "https://webfs.oecd.org/climate/RecipientPerspective/CRDF-RP_{year}.xlsx"
CRDF_DIR = RAW / "crdf"
OUT_FILE = CLEAN / "finance_received.csv"


def read_crdf(path):
    """Read one CRDF file: year, recipient and adaptation commitments."""
    df = read_oecd_excel(path, "Recipient")
    adapt_col = find_column(
        # The files have the same amounts in current and in constant USD (e.g. "2024 USD thousand").
        # Use constant prices, so the years can be averaged without mixing in inflation.
        df, r"adaptation-related development finance.*commitment.*\d{4} USD", path,
        "adaptation commitment (constant prices)",
    )
    year_col = next((c for c in df.columns if c.strip().lower() == "year"), None) or find_column(
        df, r"\byear\b", path, "year"
    )
    out = df[[year_col, "Recipient", adapt_col]].copy()
    out.columns = ["year", "recipient", "adapt_usd_thousand"]
    out["adapt_usd_thousand"] = pd.to_numeric(out["adapt_usd_thousand"], errors="coerce").fillna(0)
    return out, adapt_col


def load_crdf(skip):
    frames, units = [], set()
    for year in YEARS:
        path = download(CRDF_URL.format(year=year), CRDF_DIR / f"CRDF-RP_{year}.xlsx", skip)
        df, col = read_crdf(path)
        units.add(re.sub(r".*Commitment\s*-\s*", "", col))
        frames.append(df)
    print(f"CRDF: amount units {units}")
    if len(units) > 1:
        print("WARNING: files use different price bases; amounts are not comparable across years.")

    crdf = pd.concat(frames)
    by_recipient = crdf.groupby(["recipient", "year"], as_index=False)["adapt_usd_thousand"].sum()

    # Match recipient names to ISO3. Regional and unallocated rows don't match and are dropped.
    names = by_recipient["recipient"].unique()
    iso = coco.convert(names=list(names), to="ISO3", not_found=None)
    # country_converter returns the input name when it finds no match; keep real codes only
    name_to_iso = {
        n: (i if isinstance(i, str) and re.fullmatch(r"[A-Z]{3}", i) else None)
        for n, i in zip(names, iso)
    }
    by_recipient["iso3"] = by_recipient["recipient"].map(name_to_iso)

    unmatched = by_recipient[by_recipient["iso3"].isna()]
    total = by_recipient["adapt_usd_thousand"].sum()
    dropped = unmatched["adapt_usd_thousand"].sum()
    print(
        f"CRDF: {dropped / total:.0%} of adaptation finance is regional or unallocated "
        "and can't be assigned to a country (dropped)."
    )
    print("CRDF: recipients not matched to a country:")
    for name, amt in unmatched.groupby("recipient")["adapt_usd_thousand"].sum().sort_values(ascending=False).items():
        print(f"    {name}: USD {amt / 1e3:,.0f}m")

    matched = by_recipient.dropna(subset=["iso3"])
    # Average per year; a year with no commitments counts as zero
    per_year = matched.pivot_table(index="iso3", columns="year", values="adapt_usd_thousand",
                                   aggfunc="sum", fill_value=0)
    per_year = per_year.reindex(columns=YEARS, fill_value=0)
    return (per_year.mean(axis=1) * 1000).rename("adapt_usd_avg").reset_index()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    skip = parser.parse_args().skip_download

    vuln = load_ndgain(skip)
    finance = load_crdf(skip)
    meta = load_wb_countries(skip)
    pop = load_wb_population(YEARS, skip)

    df = meta.merge(vuln, on="iso3", how="inner").merge(pop, on="iso3", how="left")
    df = df.merge(finance, on="iso3", how="left")
    df["crdf_recipient"] = df["adapt_usd_avg"].notna()
    df["adapt_usd_avg"] = df["adapt_usd_avg"].fillna(0)
    df["adapt_usd_per_capita"] = df["adapt_usd_avg"] / df["pop"]
    df["years"] = f"{YEARS[0]}-{YEARS[-1]}"
    df = df.sort_values("iso3")
    CLEAN.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_FILE, index=False)

    # ---- Report
    rec = df[df["crdf_recipient"]]
    print(f"\nSaved {len(df)} countries to {OUT_FILE}")
    print(f"  that received adaptation finance in {YEARS[0]}-{YEARS[-1]}: {len(rec)}")
    print(f"  missing population: {df['pop'].isna().sum()}")
    print("\nIndia:")
    print(df[df["iso3"] == "IND"].T.to_string(header=False))
    print("\nHighest adaptation finance per person (USD/year):")
    print(rec.nlargest(10, "adapt_usd_per_capita")[["name", "pop", "adapt_usd_per_capita"]].to_string(index=False))
    print("\nLowest (among recipients):")
    print(rec.nsmallest(10, "adapt_usd_per_capita")[["name", "pop", "adapt_usd_per_capita"]].to_string(index=False))
    corr = rec[["vulnerability", "adapt_usd_per_capita"]].corr(method="spearman").iloc[0, 1]
    print(f"\nRank correlation, vulnerability vs finance per person (recipients only): {corr:.2f}")
    missing_vuln = sorted(set(finance["iso3"]) - set(vuln["iso3"]))
    print(f"Recipients with no ND-GAIN vulnerability score (not in chart): {missing_vuln or 'none'}")


if __name__ == "__main__":
    main()
