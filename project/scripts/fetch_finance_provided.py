"""
Who gives: adaptation finance provided by each donor country vs its historical emissions.

Sources
  - OECD DAC Climate-related Development Finance, provider perspective (CRDF-PP)
    https://webfs.oecd.org/climate/ProviderPerspective/
    One row per activity. Uses "Adaptation-related development finance - Commitment -
    <year> USD thousand" (constant prices; includes activities that are both adaptation
    and mitigation).
  - Our World in Data CO2 and greenhouse gas emissions (details in scripts/sources.py)
  - World Bank country names and regions

Scope
  - BILATERAL finance only: money a country commits directly. Multilateral development banks
    and funds (World Bank, regional development banks, Green Climate Fund, EU institutions)
    report their own outflows, which can't be split back to the countries that fund them here.
    The script reports how much of the total that is. (The OECD's Imputed_multilateral_shares.xlsx
    would allow a fuller version later.)
  - Only countries that report to the OECD appear. Large emitters that don't report as
    providers (e.g. China, India) are listed in the output report, not in the chart data.

Method
  - Commitments averaged over YEARS, in constant USD.
  - "Share of responsibility" = each donor's share of the cumulative CO2 emitted by all
    donors in the chart, so it can be compared directly with its share of the finance.
    fair_share_ratio > 1 means a country gives more than its share of past emissions.

Output: data/clean/finance_provided.csv

Usage:
  python scripts/fetch_finance_provided.py
  python scripts/fetch_finance_provided.py --skip-download
"""

import argparse
import re
import sys

import country_converter as coco
import pandas as pd

from sources import CLEAN, RAW, download, find_column, read_oecd_excel, load_owid, load_wb_countries

YEARS = [2022, 2023, 2024]
CRDF_PP_URL = "https://webfs.oecd.org/climate/ProviderPerspective/CRDF-PP_{year}.xlsx"
CRDF_PP_DIR = RAW / "crdf_provider"
OUT_FILE = CLEAN / "finance_provided.csv"

# Names that are institutions, not countries, even if a country name appears in them
INSTITUTION = re.compile(
    r"bank|fund|institution|facility|organi[sz]ation|programme|program|agency|foundation|"
    r"group|initiative|union|council|corporation|alliance|partnership|ifad|gavi|unicef|undp|unep",
    re.I,
)


def read_crdf_pp(path):
    """Read one CRDF file: year, provider and adaptation commitments."""
    df = read_oecd_excel(path, "Provider")
    adapt_col = find_column(
        # The files have the same amounts in current and in constant USD (e.g. "2024 USD thousand").
        # Use constant prices, so the years can be averaged without mixing in inflation.
        df, r"adaptation-related development finance.*commitment.*\d{4} USD", path,
        "adaptation commitment (constant prices)",
    )
    year_col = next((c for c in df.columns if c.strip().lower() == "year"), None) or find_column(
        df, r"\byear\b", path, "year"
    )
    out = df[[year_col, "Provider", adapt_col]].copy()
    out.columns = ["year", "provider", "adapt_usd_thousand"]
    out["adapt_usd_thousand"] = pd.to_numeric(out["adapt_usd_thousand"], errors="coerce").fillna(0)
    return out, adapt_col


def load_finance(skip):
    frames, units = [], set()
    for year in YEARS:
        path = download(CRDF_PP_URL.format(year=year), CRDF_PP_DIR / f"CRDF-PP_{year}.xlsx", skip)
        df, col = read_crdf_pp(path)
        units.add(re.sub(r".*Commitment\s*-\s*", "", col))
        frames.append(df)
    print(f"CRDF-PP: amount units {units}")
    if len(units) > 1:
        print("WARNING: files use different price bases; amounts are not comparable across years.")

    by = pd.concat(frames).groupby(["provider", "year"], as_index=False)["adapt_usd_thousand"].sum()

    names = list(by["provider"].unique())
    country_like = [n for n in names if not INSTITUTION.search(n)]
    iso = coco.convert(names=country_like, to="ISO3", not_found=None)
    name_to_iso = {
        n: (i if isinstance(i, str) and re.fullmatch(r"[A-Z]{3}", i) else None)
        for n, i in zip(country_like, iso)
    }
    by["iso3"] = by["provider"].map(name_to_iso)

    total = by["adapt_usd_thousand"].sum()
    other = by[by["iso3"].isna()]
    print(f"CRDF-PP: {other['adapt_usd_thousand'].sum() / total:.0%} of adaptation finance comes from "
          "multilateral institutions or other non-country providers (not in the chart):")
    for name, amt in other.groupby("provider")["adapt_usd_thousand"].sum().sort_values(ascending=False).head(15).items():
        print(f"    {name}: USD {amt / len(YEARS) / 1e3:,.0f}m a year")

    countries = by.dropna(subset=["iso3"])
    per_year = countries.pivot_table(index="iso3", columns="year", values="adapt_usd_thousand",
                                     aggfunc="sum", fill_value=0).reindex(columns=YEARS, fill_value=0)
    return (per_year.mean(axis=1) * 1000).rename("finance_usd_avg").reset_index()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    skip = parser.parse_args().skip_download

    finance = load_finance(skip)
    finance = finance[finance["finance_usd_avg"] > 0]
    if finance.empty:
        sys.exit("No donor countries found in the CRDF files, so nothing was saved. "
                 "Check which column was used for the provider name (printed above).")

    owid = load_owid(skip)
    year = int(owid.dropna(subset=["cumulative_co2"]).groupby("year").size().loc[lambda s: s >= 150].index.max())
    em = owid[owid["year"] == year][["iso3", "population", "cumulative_co2", "share_of_temperature_change_from_ghg"]]
    em = em.rename(columns={"share_of_temperature_change_from_ghg": "warming_share_pct"})
    em["cumulative_co2_gt"] = em["cumulative_co2"] / 1000
    em = em.drop(columns="cumulative_co2")

    meta = load_wb_countries(skip)
    df = finance.merge(em, on="iso3", how="left").merge(meta[["iso3", "name", "region", "income_group"]], on="iso3", how="left")
    missing_em = df[df["cumulative_co2_gt"].isna()]["iso3"].tolist()
    df = df.dropna(subset=["cumulative_co2_gt"])

    df["finance_usd_per_capita"] = df["finance_usd_avg"] / df["population"]
    df["share_of_finance_pct"] = 100 * df["finance_usd_avg"] / df["finance_usd_avg"].sum()
    df["share_of_responsibility_pct"] = 100 * df["cumulative_co2_gt"] / df["cumulative_co2_gt"].sum()
    df["fair_share_ratio"] = df["share_of_finance_pct"] / df["share_of_responsibility_pct"]
    df["years"] = f"{YEARS[0]}-{YEARS[-1]}"
    df["emissions_year"] = year
    df = df.sort_values("finance_usd_avg", ascending=False)
    CLEAN.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_FILE, index=False)

    # ---- Report
    print(f"\nSaved {len(df)} donor countries to {OUT_FILE}")
    print(f"Total bilateral adaptation finance from these countries: USD {df['finance_usd_avg'].sum() / 1e9:,.1f}bn a year")
    if missing_em:
        print(f"Donors with no Our World in Data emissions (dropped): {missing_em}")
    cols = ["name", "finance_usd_avg", "share_of_finance_pct", "share_of_responsibility_pct", "fair_share_ratio"]
    show = df[cols].copy()
    show["finance_usd_avg"] = (show["finance_usd_avg"] / 1e6).round(0)
    show = show.rename(columns={"finance_usd_avg": "USD m/yr"})
    print("\nTop 10 donors:")
    print(show.head(10).round(2).to_string(index=False))
    print("\nGiving most relative to emissions:")
    print(show.nlargest(5, "fair_share_ratio").round(2).to_string(index=False))
    print("\nGiving least relative to emissions:")
    print(show.nsmallest(5, "fair_share_ratio").round(2).to_string(index=False))

    top_emitters = em.nlargest(15, "cumulative_co2_gt").merge(meta[["iso3", "name"]], on="iso3")
    absent = top_emitters[~top_emitters["iso3"].isin(df["iso3"])]
    print("\nTop-15 historical emitters with no bilateral adaptation finance reported to the OECD:")
    print(absent[["name", "cumulative_co2_gt"]].round(1).to_string(index=False))


if __name__ == "__main__":
    main()
