"""
Shared download and loading code for the project's data sources.

Imported by the chart scripts in this folder (e.g. `from sources import load_ndgain`).
Each loader downloads its file into data/raw/ the first time, then reuses it.
"""

import io
import json
import re
import sys
import zipfile
from pathlib import Path

import pandas as pd
import requests

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / "data" / "raw"
CLEAN = ROOT / "data" / "clean"


def download(url, dest, skip=False):
    """Download url to dest. With skip=True, reuse dest if it already exists."""
    if skip and dest.exists():
        return dest
    print(f"Downloading {url}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    r = requests.get(url, timeout=300)
    r.raise_for_status()
    dest.write_bytes(r.content)
    return dest


# ---------------------------------------------------------------- ND-GAIN
# ND-GAIN Country Index, University of Notre Dame, 2026 release
# https://gain.nd.edu/our-work/country-index/download-data/
# Vulnerability: 0-1, higher = more vulnerable.
# Technical report: https://gain.nd.edu/assets/581554/nd_gain_countryindex_technicalreport_2024.pdf
NDGAIN_URL = "https://gain.nd.edu/assets/647440/ndgain_countryindex_2026.zip"
NDGAIN_ZIP = RAW / "ndgain" / "ndgain_countryindex_2026.zip"


def _ndgain_file(z, name):
    """Find e.g. vulnerability/vulnerability.csv or vulnerability/exposure.csv in the zip."""
    names = z.namelist()
    matches = [n for n in names if n.lower().endswith(f"vulnerability/{name}.csv")]
    return matches[0] if matches else None


def load_ndgain_score(name="vulnerability", skip=False):
    """Latest-year ND-GAIN score per country: iso3, <name>, <name>_year.

    name: "vulnerability", or one of its parts: "exposure", "sensitivity", "capacity".
    Returns None if that file isn't in the zip.
    """
    download(NDGAIN_URL, NDGAIN_ZIP, skip)
    with zipfile.ZipFile(NDGAIN_ZIP) as z:
        path = _ndgain_file(z, name)
        if path is None and name == "vulnerability":
            path = next((n for n in z.namelist() if Path(n).name.lower() == "vulnerability.csv"), None)
        if path is None:
            if name == "vulnerability":
                print("Files in the ND-GAIN zip:\n  " + "\n  ".join(z.namelist()))
                sys.exit("Could not find vulnerability.csv in the ND-GAIN zip (see list above).")
            return None
        df = pd.read_csv(io.BytesIO(z.read(path)))

    iso_col = next(c for c in df.columns if c.strip().upper() == "ISO3")
    year_cols = [c for c in df.columns if re.fullmatch(r"\d{4}", str(c).strip())]
    for c in year_cols:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    # The newest year column can exist but be empty or nearly empty, so use the latest
    # year that has scores for most countries
    filled = {c: df[c].notna().sum() for c in year_cols}
    usable = [c for c in year_cols if filled[c] >= 0.8 * max(filled.values())]
    latest = max(usable, key=int)
    print(f"ND-GAIN {name}: {path}, years {min(year_cols)}-{max(year_cols, key=int)}; "
          f"using {latest} ({filled[latest]} countries with scores)")
    out = df[[iso_col, latest]].rename(columns={iso_col: "iso3", latest: name})
    out[f"{name}_year"] = int(latest)
    return out.dropna(subset=[name])


def load_ndgain(skip=False):
    """Latest-year ND-GAIN vulnerability score per country: iso3, vulnerability, vulnerability_year."""
    return load_ndgain_score("vulnerability", skip)


def load_ndgain_parts(skip=False):
    """Vulnerability plus its three parts where the zip has them (missing parts are left out)."""
    df = load_ndgain(skip)
    for part in ["exposure", "sensitivity", "capacity"]:
        p = load_ndgain_score(part, skip=True)
        if p is None:
            print(f"ND-GAIN: no {part}.csv in the zip; leaving it out")
            continue
        df = df.merge(p[["iso3", part]], on="iso3", how="left")
    return df


def load_ndgain_warm_spells(skip=False):
    """Projected extra warm-spell days per year: iso3, warm_spell_days.

    ND-GAIN indicator id_habi_01, unscaled: change in the Warm Spell Duration Index between
    1960-1990 and 2040-2070 under RCP4.5 (CMIP5 models, Sillmann et al. 2013). It counts days in
    runs of 6+ days hotter than the local 90th percentile for that time of year.
    It is a single projection, repeated in every year column, so any filled year will do.
    """
    download(NDGAIN_URL, NDGAIN_ZIP, skip)
    with zipfile.ZipFile(NDGAIN_ZIP) as z:
        path = next(n for n in z.namelist() if n.lower().endswith("indicators/id_habi_01/raw.csv"))
        df = pd.read_csv(io.BytesIO(z.read(path)))
    year_cols = [c for c in df.columns if re.fullmatch(r"\d{4}", str(c).strip())]
    days = df[year_cols].apply(pd.to_numeric, errors="coerce").bfill(axis=1).iloc[:, 0]
    return pd.DataFrame({"iso3": df["ISO3"], "warm_spell_days": days.round(1)}).dropna()


# ---------------------------------------------------------------- World Bank
# World Bank API, no key needed: https://datahelpdesk.worldbank.org/knowledgebase/articles/889392
WB_API = "https://api.worldbank.org/v2"
WB_DIR = RAW / "worldbank"


def _wb_get(path, dest, skip):
    download(f"{WB_API}/{path}", dest, skip)
    return json.loads(dest.read_text())[1]  # [0] is paging info, [1] the records


def load_wb_countries(skip=False):
    """Country name, region and income group; aggregates such as 'World' are dropped."""
    rows = _wb_get("country?format=json&per_page=400", WB_DIR / "countries.json", skip)
    return pd.DataFrame(
        [
            {"iso3": c["id"], "name": c["name"], "region": c["region"]["value"].strip(),
             "income_group": c["incomeLevel"]["value"]}
            for c in rows
            if c["region"]["value"] != "Aggregates"
        ]
    )


def load_wb_population(years, skip=False):
    """Average population per country over the given years (indicator SP.POP.TOTL)."""
    rows = _wb_get(
        f"country/all/indicator/SP.POP.TOTL?format=json&per_page=20000&date={years[0]}:{years[-1]}",
        WB_DIR / f"population_{years[0]}-{years[-1]}.json", skip,
    )
    pop = pd.DataFrame(
        [{"iso3": r["countryiso3code"], "year": int(r["date"]), "pop": r["value"]} for r in rows]
    )
    return pop.dropna().groupby("iso3", as_index=False)["pop"].mean()


# ---------------------------------------------------------------- Our World in Data
# Our World in Data CO2 and greenhouse gas emissions, CC BY 4.0
# https://ourworldindata.org/datasets/emissions/owid-co2  (the page links to a codebook)
# Replaces the owid/co2-data GitHub repo, archived in November 2026.
# Updated every December. This link serves the current file, so rerun WITHOUT --skip-download to
# get the newest data. Last used: the 18 December 2026 release.
OWID_URL = "https://catalog.ourworldindata.org/emissions/owid_co2/owid_co2.csv"
OWID_FILE = RAW / "owid" / "owid_co2.csv"


def load_owid(skip=False):
    """Country rows only (OWID's regional aggregates have no ISO code or start with OWID_)."""
    download(OWID_URL, OWID_FILE, skip)
    df = pd.read_csv(OWID_FILE)
    iso = df["iso_code"].astype(str)
    return df[df["iso_code"].notna() & ~iso.str.startswith("OWID")].rename(columns={"iso_code": "iso3"})


# ---------------------------------------------------------------- OECD Excel files
def read_oecd_excel(path, key):
    """Read an OECD CRDF Excel file, finding the sheet and header row that hold the data.

    key: the column that identifies the data table, e.g. "Recipient" or "Provider".
    The files can start with a cover or notes sheet, and the header row may not be the first
    row, so every sheet's first 40 rows are searched for a cell that is `key` or starts with it
    (e.g. "Recipient name"). That column is renamed to `key`.
    """
    sheets = pd.read_excel(path, sheet_name=None, header=None, nrows=40)
    pattern = re.compile(rf"^\s*{re.escape(key)}\b", re.I)
    for sheet, preview in sheets.items():
        for i, row in preview.iterrows():
            cells = [str(c).strip() for c in row if pd.notna(c)]
            hits = [c for c in cells if pattern.match(c) and len(c) < 40]
            if hits:
                # Prefer an exact match, then "<key> Name" (the files also have e.g. "Provider Type"
                # and "Provider Code"), else the shortest header starting with key
                col = next(
                    (c for want in (key, f"{key} name") for c in hits if c.lower() == want.lower()),
                    min(hits, key=len),
                )
                df = pd.read_excel(path, sheet_name=sheet, header=i)
                df.columns = [str(c).strip() for c in df.columns]
                print(f"{path.name}: data on sheet '{sheet}', header row {i + 1}, using column '{col}'")
                return df.rename(columns={col: key})

    print(f"\nCould not find a '{key}' column in {path.name}. What the file contains:")
    for sheet, preview in sheets.items():
        print(f"\n--- sheet '{sheet}', first 8 rows ---")
        print(preview.head(8).to_string(max_colwidth=30))
    sys.exit(f"Paste the output above so the reader can be adjusted to this file.")


def find_column(df, pattern, path, what):
    """The one column whose name matches regex `pattern`; stops with the column list otherwise."""
    cols = [c for c in df.columns if re.search(pattern, c, re.I)]
    if len(cols) != 1:
        print(f"Columns in {path.name}:\n  " + "\n  ".join(df.columns))
        sys.exit(f"Expected one {what} column in {path.name}, found {cols}")
    return cols[0]
