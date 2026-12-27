"""
Rebuild the project's chart data from the original sources, in order.

Usage (from the project folder):
  python scripts/run_pipeline.py            # every step
  python scripts/run_pipeline.py --skip-fetch   # rebuild from saved downloads only

Add new steps to STEPS as later charts are built.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# (script, what to do with --skip-fetch)
#   "skip"  = a pure download step, skipped entirely
#   "flag"  = downloads and processes; rerun with --skip-download to reuse saved files
#   None    = always run
STEPS = [
    ("fetch_cckp.py", "skip"),                 # world map: World Bank CCKP projections
    ("prep_maps.py", None),                    # world map (all three views): join to map codes
    ("fetch_emissions.py", "flag"),            # emissions vs vulnerability: Our World in Data, ND-GAIN
    ("fetch_finance_received.py", "flag"),     # finance received: OECD CRDF recipient files, ND-GAIN
    ("fetch_financing_gap.py", "flag"),        # financing gap: OECD CRDF recipient files, UNEP need estimates
    ("fetch_india_projects.py", "flag"),       # India's projects: OECD CRDF recipient files
    ("fetch_delhi_heat.py", "flag"),           # Delhi hot days and nights: Open-Meteo
    ("prep_heat_plan.py", None),               # Delhi heat plan: counts the hand-coded actions
    ("fetch_finance_provided.py", "flag"),     # finance provided: OECD CRDF provider files, OWID
]


def run(script, extra=()):
    print(f"\n=== {script} ===")
    result = subprocess.run([sys.executable, str(SCRIPTS / script), *extra], cwd=ROOT)
    if result.returncode != 0:
        sys.exit(f"{script} failed; stopping.")


def check_warming_scale():
    """Warn if the data runs past the fixed colour scale in specs/climate_map.json."""
    spec = json.loads((ROOT / "specs" / "climate_map.json").read_text())
    # The scale's limits are expressions such as "view === 'warming' ? 10 : ...", one per map view
    scale = spec["layer"][1]["encoding"]["color"]["scale"]
    lo, hi = (float(re.search(r"'warming' \? ([\d.]+)", scale[k]["expr"]).group(1))
              for k in ("domainMin", "domainMax"))
    data = pd.read_csv(ROOT / "data" / "clean" / "map_warming.csv")
    top = data["anomaly_median"].max()
    print(f"\nWarming map colour scale: {lo} to {hi}°C. Highest median in the data: {top:.1f}°C.")
    if top > hi:
        print(f"WARNING: raise the colour scale's upper limit in specs/climate_map.json to at least {top:.0f}.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-fetch", action="store_true", help="skip download steps")
    args = parser.parse_args()

    for script, on_skip in STEPS:
        if args.skip_fetch and on_skip == "skip":
            print(f"\n=== {script} (skipped) ===")
            continue
        run(script, ["--skip-download"] if args.skip_fetch and on_skip == "flag" else [])

    check_warming_scale()
    print("\nDone.")


if __name__ == "__main__":
    main()
