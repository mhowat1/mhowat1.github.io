"""
Who emits vs who is affected: emissions and vulnerability by country (scatter chart).

Sources (download and citation details in scripts/sources.py)
  - Our World in Data CO2 and greenhouse gas emissions (Global Carbon Project; Jones et al.
    for each country's contribution to warming)   https://github.com/owid/co2-data
  - ND-GAIN vulnerability, 2026 release            https://gain.nd.edu/
  - World Bank country names, regions, income groups

Emissions measures (the chart's toggle)
  co2_per_capita            CO2 from fossil fuels and industry in the latest year, tonnes per person
  cumulative_co2_gt         all fossil and industry CO2 since the first year of data (1750), billion tonnes
  cumulative_co2_per_capita cumulative_co2 / today's population, tonnes per person
  warming_contribution_c    the country's contribution to global warming so far, in degrees C,
                            from CO2 (including land-use change), methane and nitrous oxide
  warming_from_ch4_c        the methane part of that, for the tooltip (blank where it rounds to 0)
  warming_share_pct         the country's share of total human-caused warming, %

Notes
  - The first three measures are CO2 only and exclude land-use change (e.g. deforestation).
    The warming measure includes all three main gases and land-use CO2, so it changes the
    picture for countries with large farming or deforestation emissions (India, Brazil).
  - Dividing cumulative emissions by today's population is a simplification: it ignores how
    population has changed over time.

Output: data/clean/emissions_vulnerability.csv

Usage:
  python scripts/fetch_emissions.py
  python scripts/fetch_emissions.py --skip-download
"""

import argparse

from sources import CLEAN, load_ndgain, load_owid, load_wb_countries

OUT_FILE = CLEAN / "emissions_vulnerability.csv"
MIN_COUNTRIES = 150  # a year counts as "available" once this many countries have data


def owid_world_warming(year, skip):
    """Total human-caused warming in OWID's 'World' row for that year, degrees C."""
    import pandas as pd
    from sources import OWID_FILE
    raw = pd.read_csv(OWID_FILE, usecols=["country", "year", "temperature_change_from_ghg"])
    return float(raw[(raw["country"] == "World") & (raw["year"] == year)]["temperature_change_from_ghg"].iloc[0])


def latest_full_year(df, col):
    counts = df.dropna(subset=[col]).groupby("year").size()
    return int(counts[counts >= MIN_COUNTRIES].index.max())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    skip = parser.parse_args().skip_download

    owid = load_owid(skip)
    # One year for every measure, so they are comparable: the latest year that has both
    # CO2 and warming-contribution data for most countries
    year = min(latest_full_year(owid, "co2_per_capita"),
               latest_full_year(owid, "temperature_change_from_ghg"))
    print(f"Our World in Data: using {year}")

    em = owid[owid["year"] == year][
        ["iso3", "population", "co2_per_capita", "cumulative_co2",
         "temperature_change_from_ghg", "temperature_change_from_ch4",
         "share_of_temperature_change_from_ghg"]
    ].copy()
    em["cumulative_co2_gt"] = em["cumulative_co2"] / 1000                      # million t -> billion t
    em["cumulative_co2_per_capita"] = em["cumulative_co2"] * 1e6 / em["population"]  # tonnes/person
    em = em.rename(columns={
        "temperature_change_from_ghg": "warming_contribution_c",
        "temperature_change_from_ch4": "warming_from_ch4_c",
        "share_of_temperature_change_from_ghg": "warming_share_pct",
    }).drop(columns="cumulative_co2")
    # OWID rounds warming to 0.001 C, which makes 70+ small countries exactly zero. The share
    # of global warming is stored more precisely, so rebuild the degrees from the share.
    world = owid_world_warming(year, skip)
    em["warming_contribution_c"] = em["warming_share_pct"] / 100 * world
    em["warming_from_ch4_c"] = em["warming_from_ch4_c"].where(em["warming_from_ch4_c"] > 0)
    em["emissions_year"] = year

    vuln = load_ndgain(skip)
    meta = load_wb_countries(skip)

    df = meta.merge(vuln, on="iso3", how="inner").merge(em, on="iso3", how="left")
    cols = ["iso3", "name", "region", "income_group", "population", "vulnerability",
            "co2_per_capita", "cumulative_co2_gt", "cumulative_co2_per_capita",
            "warming_contribution_c", "warming_from_ch4_c", "warming_share_pct",
            "vulnerability_year", "emissions_year"]
    df = df[cols].sort_values("iso3")
    CLEAN.mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT_FILE, index=False)

    # ---- Report
    measures = ["co2_per_capita", "cumulative_co2_gt", "cumulative_co2_per_capita", "warming_contribution_c"]
    print(f"\nSaved {len(df)} countries to {OUT_FILE}")
    for m in measures:
        print(f"  missing {m}: {df[m].isna().sum()}")
        zero = (df[m] <= 0).sum()
        if zero:
            print(f"    zero or negative (can't go on a log scale): {zero}")

    print("\nIndia:")
    print(df[df["iso3"] == "IND"].T.to_string(header=False))
    for m in measures:
        top = df.nlargest(5, m)[["name", m]]
        print(f"\nTop 5 by {m}:\n{top.to_string(index=False)}")

    print("\nRank correlation with vulnerability (negative = higher emitters are less vulnerable):")
    for m in measures:
        print(f"  {m}: {df[['vulnerability', m]].corr(method='spearman').iloc[0, 1]:.2f}")


if __name__ == "__main__":
    main()
