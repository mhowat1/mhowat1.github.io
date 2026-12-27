"""
What India's international adaptation finance pays for, by type of project.

Source
  - OECD DAC Climate-related Development Finance, recipient perspective (CRDF-RP), adaptation
    commitments in constant 2024 USD. Uses the files fetch_finance_received.py downloads.

Method
  - Yearly average, 2022-2024, all providers (countries, development banks, funds, private donors).
  - The OECD's sector and purpose codes are grouped into plainer categories by category() below.
  - HEAT_PROJECTS are the projects whose main aim is dealing with extreme heat. They were picked by
    searching titles and descriptions for heat and cooling terms, then reading each match and
    leaving out those that only mention heat as background. The money is ALSO counted in its normal
    category. Projects with very short descriptions could have been missed.

Output: data/clean/india_projects.csv, one row per category x split x group

Usage:
  python scripts/fetch_india_projects.py
  python scripts/fetch_india_projects.py --skip-download
"""

import argparse
import re
import sys

import pandas as pd

from fetch_finance_received import CRDF_DIR, CRDF_URL, YEARS
from fetch_financing_gap import source_group
from sources import CLEAN, download, find_column, read_oecd_excel

OUT_FILE = CLEAN / "india_projects.csv"
HEAT_ROW = "Extreme heat*"
HEAT_PROJECTS = [
    "PASSIVE COOLING FOR A LOW CARBON BUILT ENVIRONMENT (BECOOL)",
    "LIVING WITH HEAT: MEDICAL, SOCIAL AND CULTURAL CONTEXTS OF EXCESS HEAT IN INDIA",
    "WOMAN LEAD CLIMATE RESILIENT URBAN DEVELOPMENT IN INDIA",  # tree planting to reduce heat stress, plus water
    "EFFECTS OF HEAT STRESS ON MATERNAL LACTATION PERFORMANCE & INFANT GROWTH",
    "HEAT MITIGATION STRATEGY FOR TAMIL NADU",
]
HEAT_TERMS = r"\bheat\b|heatwave|heat-|extreme temp|cooling|cool roof"
# Capitalisation that tidy() can't work out for itself, and French titles put into English
FIXES = {"(i)": "(I)", "(ii)": "(II)", "Dfc": "DFC", "Phspp": "PHSPP", "(phase": "(Phase", "(becool)": "(BeCool)",
         "Financement Reduction Des Risques-réduction Des Risques De Catastrophes En Himachal Pradesh": "Disaster Risk Reduction in Himachal Pradesh",
         "Résilience Kerala": "Resilient Kerala"}
KEEP_UPPER = {"II", "III", "IV", "SME", "MSME", "CITIIS"}


def category(sector, purpose):
    if purpose == "Urban development and management":
        return "Cities"
    if sector.startswith("II.1."):
        return "Roads and transport"
    if sector.startswith("I.4."):
        return "Water and sanitation"
    if sector.startswith("IV.1.") or purpose.startswith("Forestry"):
        return "Nature and environment"
    if sector.startswith("III.1."):
        return "Farming and fishing"
    if sector.startswith(("I.2.", "I.3.")):
        return "Health"
    if sector.startswith(("III.2.", "II.4.", "II.5.")):
        return "Business and industry"
    if sector.startswith("II.3."):
        return "Energy"
    if sector.startswith("VIII.") or purpose == "Disaster Risk Reduction":
        return "Disaster preparedness"
    if sector.startswith(("I.5.", "I.1.", "I.6.")):
        return "Government, schools, welfare"
    return "Other"


def provider_group(provider, provider_type):
    group = source_group(provider, provider_type)
    if group in ("World Bank", "Regional development banks", "Climate funds"):
        return group
    if group is None and provider_type != "Private donor":
        return "Other countries"
    return "Others"


def instrument_group(instrument):
    if "loan" in instrument.lower():
        return "Loans"
    return "Grants" if "grant" in instrument.lower() else "Shares and other"


def tidy(title):
    """OECD titles are in capitals."""
    words = re.sub(r"\s+", " ", title).strip().split(" ")
    small = {"at", "and", "for", "of", "the", "in", "to", "a", "on"}
    out = [w if w.strip("()") in KEEP_UPPER else w.lower() if i and w.lower() in small else w.capitalize()
           for i, w in enumerate(words)]
    text = " ".join(out)
    for wrong, right in FIXES.items():
        text = text.replace(wrong, right)
    return text if len(text) <= 70 else text[:67].rsplit(" ", 1)[0] + "…"


def load_india(skip):
    frames = []
    for year in YEARS:
        path = download(CRDF_URL.format(year=year), CRDF_DIR / f"CRDF-RP_{year}.xlsx", skip)
        df = read_oecd_excel(path, "Recipient")
        amount = find_column(df, r"adaptation-related development finance.*commitment.*2024 USD", path,
                             "adaptation commitment (constant prices)")
        purpose = find_column(df, r"^pu(r)?pose code name", path, "purpose name")
        df = df[["Recipient", "Provider Name", "Provider Type", "Sector Name", purpose,
                 "Financial Instrument", "Project Title", "Long Description", amount]]
        df.columns = ["recipient", "provider", "provider_type", "sector", "purpose", "instrument", "title", "text", "usd"]
        frames.append(df[df["recipient"] == "India"])
    df = pd.concat(frames)
    df["usd"] = pd.to_numeric(df["usd"], errors="coerce").fillna(0) * 1000
    df = df[df["usd"] > 0].copy()
    text_cols = ["provider", "provider_type", "sector", "purpose", "instrument", "title", "text"]
    df[text_cols] = df[text_cols].fillna("").astype(str).apply(lambda s: s.str.strip())
    return df


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    df = load_india(parser.parse_args().skip_download)
    if df.empty:
        sys.exit("No projects found for India; check the recipient name in the OECD files.")

    df["category"] = [category(s, p) for s, p in zip(df["sector"], df["purpose"])]
    df["type"] = df["instrument"].map(instrument_group)
    df["provider_group"] = [provider_group(p, t) for p, t in zip(df["provider"], df["provider_type"])]
    n, total = len(YEARS), df["usd"].sum() / len(YEARS)

    is_heat = df["title"].isin(HEAT_PROJECTS)
    missing = set(HEAT_PROJECTS) - set(df["title"])
    if missing:
        print(f"WARNING: heat projects not found in the data: {missing}")
    mentions = (df["title"] + " " + df["text"]).str.contains(HEAT_TERMS, case=False, regex=True)
    print("\nMention heat but not counted as heat projects:", sorted(set(df.loc[mentions & ~is_heat, "title"])))

    df = pd.concat([df, df[is_heat].assign(category=HEAT_ROW)])
    rows = []
    for split, col in (("type", "type"), ("provider", "provider_group")):
        g = (df.groupby(["category", col])["usd"].sum() / n).rename("usd").reset_index()
        rows.append(g.rename(columns={col: "group"}).assign(split=split))
    out = pd.concat(rows)

    totals = df.groupby("category")["usd"].sum() / n
    out["category_usd"] = out["category"].map(totals)
    out["category_pct"] = 100 * out["category_usd"] / total
    projects = df.groupby(["category", "title"]).agg(usd=("usd", "sum"), provider=("provider", "first")).reset_index()
    projects = projects.sort_values("usd", ascending=False)
    short = {"International Bank for Reconstruction and Development": "World Bank"}
    for i in range(3):
        nth = projects.groupby("category").nth(i).set_index("category")
        label = nth.apply(lambda r: f"{tidy(r['title'])} ({short.get(r['provider'], r['provider'])}, ${r['usd'] / 1e6:,.1f}m)", axis=1)
        out[f"example_{i + 1}"] = out["category"].map(label)
    # The heat row always goes last; it overlaps with the others
    order = totals.drop([HEAT_ROW, "Other"]).sort_values(ascending=False).index.tolist() + ["Other", HEAT_ROW]
    out["order"] = out["category"].map({c: i for i, c in enumerate(order)})
    out.sort_values(["split", "order", "usd"], ascending=[True, True, False]).to_csv(OUT_FILE, index=False)

    print(f"\nSaved {len(out)} rows to {OUT_FILE}\nTotal: USD {total / 1e6:,.0f}m a year")
    print((totals.reindex(order) / 1e6).round(1).to_string())
    base = df[df["category"] != HEAT_ROW]
    for col in ("type", "provider_group"):
        print((100 * base.groupby(col)["usd"].sum() / n / total).round(1).to_string())


if __name__ == "__main__":
    main()
