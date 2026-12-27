"""
The financing gap: multilateral adaptation finance received by the 10 most vulnerable countries,
by source, against an estimate of what they need.

Sources
  - ND-GAIN vulnerability, 2026 release (picks the 10 countries; see scripts/sources.py)
  - OECD DAC Climate-related Development Finance, recipient perspective (CRDF-RP), adaptation
    commitments in constant 2024 USD. Uses the files fetch_finance_received.py downloads.
  - Need: UNEP Adaptation Gap Report 2025, average adaptation finance needs per person per year
    by World Bank income group (constant 2023 USD), from countries' own NDCs and NAPs.
    https://www.unep.org/en/publications/report/adaptation-gap-report-2025
  - World Bank population and income groups

Method
  - Finance is the 2022-2024 average, because commitments are lumpy.
  - Multilateral = development banks, climate funds, UN bodies and the IMF, plus EU institutions
    (which the OECD lists among donor countries, but which are not a single country's finance).
  - Need = UNEP's per-person average for the country's income group x population. UNEP's 2023
    edition used the same per-person method to scale up to all developing countries. So this is a
    benchmark, NOT a costed national estimate.
  - Known weakness: a per-person average understates need in small island states, where costs such
    as coastal protection don't shrink with population. IMF_NEED holds the IMF's estimates for the
    two islands in the list, for comparison only.

Output: data/clean/financing_gap.csv, one row per country x source

Usage:
  python scripts/fetch_financing_gap.py
  python scripts/fetch_financing_gap.py --skip-download
"""

import argparse
import sys

import country_converter as coco
import pandas as pd

from fetch_finance_received import CRDF_DIR, CRDF_URL, YEARS
from sources import CLEAN, download, find_column, load_ndgain, load_wb_countries, load_wb_population, read_oecd_excel

OUT_FILE = CLEAN / "financing_gap.csv"
TOP_N = 10

# UNEP Adaptation Gap Report 2025: average need, USD per person per year (2023 prices)
UNEP_NEED_PER_PERSON = {"Low income": 31, "Lower middle income": 62, "Upper middle income": 158, "High income": 273}

# IMF WP/26/83, "Climate Finance and Adaptation Needs in Pacific Island Countries", Figure 2.3.
# Million 2024 USD a year, read off the bar chart (the paper doesn't print the values), so approximate.
IMF_NEED = {"SLB": 530e6, "FSM": 150e6}

WORLD_BANK = {"International Development Association", "International Bank for Reconstruction and Development",
              "International Finance Corporation", "Multilateral Investment Guarantee Agency"}
CLIMATE_FUNDS = {"Green Climate Fund", "Global Environment Facility", "Adaptation Fund", "Climate Investment Funds"}


def source_group(provider, provider_type):
    """The chart's source categories; None for bilateral and private donors."""
    if provider.startswith("EU Institutions"):
        return "EU institutions"
    if provider in WORLD_BANK:
        return "World Bank"
    if provider_type == "Multilateral development bank" or provider.startswith("Arab Fund"):
        return "Regional development banks"
    if provider in CLIMATE_FUNDS:
        return "Climate funds"
    if provider.startswith("IMF"):
        return "IMF"
    if provider_type == "Other multilateral":
        return "UN and others"
    return None


def load_finance(skip):
    """Adaptation commitments by recipient, provider and year, in USD."""
    frames = []
    for year in YEARS:
        path = download(CRDF_URL.format(year=year), CRDF_DIR / f"CRDF-RP_{year}.xlsx", skip)
        df = read_oecd_excel(path, "Recipient")
        amount = find_column(df, r"adaptation-related development finance.*commitment.*2024 USD", path,
                             "adaptation commitment (constant prices)")
        df = df[["Recipient", "Provider Name", "Provider Type", amount]]
        df.columns = ["recipient", "provider", "provider_type", "usd"]
        frames.append(df)
    df = pd.concat(frames)
    df["usd"] = pd.to_numeric(df["usd"], errors="coerce").fillna(0) * 1000
    names = list(df["recipient"].dropna().unique())
    iso = dict(zip(names, coco.convert(names, to="ISO3", not_found=None)))
    df["iso3"] = df["recipient"].map(lambda n: iso.get(n) if isinstance(iso.get(n), str) else None)
    return df


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    skip = parser.parse_args().skip_download

    top = load_ndgain(skip).nlargest(TOP_N, "vulnerability")
    top = top.merge(load_wb_countries(skip), on="iso3", how="left").merge(load_wb_population(YEARS, skip), on="iso3", how="left")
    top["name"] = top["name"].str.replace(r",.*", "", regex=True)  # "Yemen, Rep." -> "Yemen"
    top["need_per_person"] = top["income_group"].map(UNEP_NEED_PER_PERSON)
    if top[["pop", "need_per_person"]].isna().any().any():
        sys.exit(f"Missing population or income group:\n{top}")
    top["need_usd"] = top["need_per_person"] * top["pop"]
    top["imf_need_usd"] = top["iso3"].map(IMF_NEED)

    fin = load_finance(skip)
    fin = fin[fin["iso3"].isin(top["iso3"])].copy()
    fin["source"] = [source_group(p, t) for p, t in zip(fin["provider"], fin["provider_type"])]
    top["all_finance_usd"] = top["iso3"].map(fin.groupby("iso3")["usd"].sum() / len(YEARS)).fillna(0)

    multi = fin.dropna(subset=["source"])
    print("\nProviders in each source group, USD m a year:")
    print((multi.groupby(["source", "provider"])["usd"].sum() / len(YEARS) / 1e6).round(1).to_string())
    by = (multi.groupby(["iso3", "source"])["usd"].sum() / len(YEARS)).rename("finance_usd").reset_index()
    top["multilateral_usd"] = top["iso3"].map(by.groupby("iso3")["finance_usd"].sum()).fillna(0)

    out = top.merge(by, on="iso3", how="left")
    out["pct_of_need"] = 100 * out["finance_usd"] / out["need_usd"]
    out["multilateral_pct"] = 100 * out["multilateral_usd"] / out["need_usd"]
    out["all_finance_pct"] = 100 * out["all_finance_usd"] / out["need_usd"]
    out["imf_pct"] = 100 * out["multilateral_usd"] / out["imf_need_usd"]
    out.sort_values(["vulnerability", "finance_usd"], ascending=False).to_csv(OUT_FILE, index=False)

    show = out.drop_duplicates("iso3").sort_values("vulnerability", ascending=False)
    print(f"\nSaved {len(out)} rows for {len(show)} countries to {OUT_FILE}")
    cols = ["name", "income_group", "need_usd", "multilateral_usd", "multilateral_pct", "all_finance_usd", "all_finance_pct", "imf_pct"]
    show = show[cols].copy()
    for c in ["need_usd", "multilateral_usd", "all_finance_usd"]:
        show[c] = show[c] / 1e6
    print(show.round(1).to_string(index=False))
    print(f"All {TOP_N}: USD {show['multilateral_usd'].sum():,.0f}m of {show['need_usd'].sum():,.0f}m a year "
          f"({show['multilateral_usd'].sum() / show['need_usd'].sum():.0%})")


if __name__ == "__main__":
    main()
