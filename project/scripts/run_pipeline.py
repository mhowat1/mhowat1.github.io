"""
Rebuild the project's chart data from the original sources, in order.

Usage (from the project folder):
  python scripts/run_pipeline.py            # every step
  python scripts/run_pipeline.py --skip-fetch   # rebuild from saved downloads only

Add new steps to STEPS as later charts are built.
"""

import argparse
import json
import subprocess
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"

# (script, is_a_download_step)
STEPS = [
    ("fetch_cckp.py", True),   # chart 1: World Bank CCKP warming projections
    ("prep_chart1.py", False),  # chart 1: join to map codes
]


def run(script):
    print(f"\n=== {script} ===")
    result = subprocess.run([sys.executable, str(SCRIPTS / script)], cwd=ROOT)
    if result.returncode != 0:
        sys.exit(f"{script} failed; stopping.")


def check_chart1_scale():
    """Warn if the data runs past the fixed colour scale in specs/chart1.json."""
    spec = json.loads((ROOT / "specs" / "chart1.json").read_text())
    warming_layer = spec["layer"][1]
    lo, hi = warming_layer["encoding"]["color"]["scale"]["domain"]
    data = pd.read_csv(ROOT / "data" / "clean" / "chart1_warming.csv")
    top = data["anomaly_median"].max()
    print(f"\nChart 1 colour scale: {lo} to {hi}°C. Highest median in the data: {top:.1f}°C.")
    if top > hi:
        print(f"WARNING: raise the colour scale's upper limit in specs/chart1.json to at least {top:.0f}.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-fetch", action="store_true", help="skip download steps")
    args = parser.parse_args()

    for script, is_fetch in STEPS:
        if is_fetch and args.skip_fetch:
            print(f"\n=== {script} (skipped) ===")
            continue
        run(script)

    check_chart1_scale()
    print("\nDone.")


if __name__ == "__main__":
    main()