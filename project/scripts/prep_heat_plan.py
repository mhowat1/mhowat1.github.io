"""
What Delhi's 2026 heat plan covers: actions counted by the risk they tackle and the kind of help.

Source
  - Delhi Heat Action Plan 2026, Delhi Disaster Management Authority (148 pages). Actions come from
    Chapter 4 (department responsibilities), Chapter 5 (adaptation measures) and Chapter 6
    (implementation).
    https://cdn.s3waas.gov.in/s35b8add2a5d98b1a652ea7fd72d942dac/uploads/2026/05/17794449973740.pdf
  - Losses: Lancet Countdown India data sheet 2026; UNICEF, Learning Interrupted (school figure).

Method
  - data/manual/delhi_heat_actions.csv was coded BY HAND: one row per distinct action, with the
    plan's wording and page. To change a decision, edit that file and rerun this script.
  - Each action gets ONE risk (the main thing it helps with) and one stage:
      warn    = training, warnings and preparation
      relief  = help during the hot season that has to be repeated every year
      lasting = changes to buildings, streets, power lines or green space that stay in place
  - Actions repeated across chapters are counted once. Left out: meetings, reviews and reporting,
    care of animals, and air pollution or waste-burning controls.
  - "night" has no rows because no action in those chapters mentions sleep or cooling homes at night.

Output: data/clean/delhi_heat_plan.csv, one row per risk x stage (including zeros)

Usage:
  python scripts/prep_heat_plan.py
"""

import sys

import pandas as pd

from sources import CLEAN, ROOT

ACTIONS = ROOT / "data" / "manual" / "delhi_heat_actions.csv"
STAGES = {"warn": "Warn and prepare", "relief": "Relief each summer", "lasting": "Lasting fixes"}
# code: (label, estimated loss to show beside it)
RISKS = {
    "night": ("Sleep on hot nights", "64 hours of sleep lost\nper person a year"),
    "home": ("Hot homes", ""),
    "work": ("Outdoor work", "193 billion work hours\nlost a year"),
    "health": ("Illness and medical care", "Heat deaths over 65, valued\nat $34 billion a year"),
    "school": ("School", "54 million students\ndisrupted in 2024"),
    "water": ("Drinking water", ""),
    "city": ("Streets, buses and parks", ""),
    "power": ("Power cuts and fires", ""),
    "everyone": ("General warnings", ""),
}


def main():
    actions = pd.read_csv(ACTIONS)
    bad = actions[~actions["risk"].isin(RISKS) | ~actions["stage"].isin(STAGES)]
    if len(bad) or actions["quote"].duplicated().any():
        sys.exit(f"Check {ACTIONS}: unknown risk or stage, or a repeated quote\n{bad}")
    rows = []
    for order, (risk, (label, loss)) in enumerate(RISKS.items()):
        for stage, stage_label in STAGES.items():
            match = actions[(actions["risk"] == risk) & (actions["stage"] == stage)]
            rows.append({"risk": label, "order": order, "loss": loss, "stage": stage_label, "n": len(match),
                         "actions": "\n".join("• " + a for a in match["action"]) or "None"})
    out = pd.DataFrame(rows)
    out.to_csv(CLEAN / "delhi_heat_plan.csv", index=False)
    print(out.pivot(index="risk", columns="stage", values="n").loc[[v[0] for v in RISKS.values()], list(STAGES.values())])
    print(out.groupby("stage")["n"].sum().to_dict(), "total", out["n"].sum())


if __name__ == "__main__":
    main()
