"""
Hot days and nights through the year in Delhi, recent past vs mid-century.

Source
  - Open-Meteo Climate API: daily max/min temperature from seven high-resolution CMIP6 (HighResMIP)
    models, downscaled and bias-corrected with ERA5-Land. The models follow a high-emissions path,
    "as close to RCP8.5 as possible". https://open-meteo.com/en/docs/climate-api
  - Open-Meteo Historical Weather API (ERA5 reanalysis), for comparison with the record so far.

Method
  - One grid point in central Delhi (Safdarjung area).
  - For each model, period and calendar date: the share of years that pass the threshold, smoothed
    over 15 days, times 7 = hot days or nights a week at that time of year.
  - The chart's main lines are the median of the seven models; the count per year is the median
    model too, with the lowest and highest model as the range.

Output: data/clean/delhi_heat_calendar.csv, data/clean/delhi_heat_counts.csv

Usage:
  python scripts/fetch_delhi_heat.py
  python scripts/fetch_delhi_heat.py --skip-download
"""

import argparse
import json

import pandas as pd

from sources import CLEAN, ROOT, download

RAW = ROOT / "data" / "raw" / "open_meteo"
PLACE = "latitude=28.58&longitude=77.21&timezone=Asia%2FKolkata"
MODELS = ["CMCC_CM2_VHR4", "FGOALS_f3_H", "HiRAM_SIT_HR", "MRI_AGCM3_2_S", "EC_Earth3P_HR", "MPI_ESM1_2_XR", "NICAM16_8S"]
DAILY = "temperature_2m_max,temperature_2m_min"
MODEL_URL = (f"https://climate-api.open-meteo.com/v1/climate?{PLACE}&start_date=1991-01-01&end_date=2050-12-31"
             f"&daily={DAILY}&models={','.join(MODELS)}")
RECORD_URL = (f"https://archive-api.open-meteo.com/v1/archive?{PLACE}&start_date=1961-01-01&end_date=2025-12-31"
              f"&daily={DAILY}")
PERIODS = {"past": (1991, 2014), "future": (2031, 2050)}
MEASURES = {"night28": ("temperature_2m_min", 28), "night30": ("temperature_2m_min", 30), "day40": ("temperature_2m_max", 40)}
SMOOTH_DAYS = 15


def load_daily(path):
    df = pd.DataFrame(json.loads(path.read_text())["daily"])
    df["time"] = pd.to_datetime(df["time"])
    return df[~((df["time"].dt.month == 2) & (df["time"].dt.day == 29))]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-download", action="store_true")
    skip = parser.parse_args().skip_download
    models = load_daily(download(MODEL_URL, RAW / "delhi_models.json", skip))
    record = load_daily(download(RECORD_URL, RAW / "delhi_record.json", skip))

    curves, counts = [], []
    for measure, (var, limit) in MEASURES.items():
        for period, (start, end) in PERIODS.items():
            d = models[models["time"].dt.year.between(start, end)]
            for model in MODELS:
                temp = d[f"{var}_{model}"]
                hot = (temp >= limit).astype(float).where(temp.notna())
                share = hot.groupby([d["time"].dt.month, d["time"].dt.day]).mean()
                share.index = pd.to_datetime([f"2001-{m:02d}-{x:02d}" for m, x in share.index])
                counts.append((measure, period, model, share.sum()))
                week = share.rolling(SMOOTH_DAYS, center=True, min_periods=1).mean() * 7
                curves.append(pd.DataFrame({"date": week.index, "measure": measure, "period": period,
                                            "model": model, "per_week": week.values}))
    curves = pd.concat(curves)
    keys = ["measure", "period", "date"]
    out = curves.groupby(keys)["per_week"].agg(median="median", low="min", high="max").reset_index()
    cols = ["median", "low", "high"]
    out[cols] = out[cols].round(3)
    out.to_csv(CLEAN / "delhi_heat_calendar.csv", index=False)

    counts = pd.DataFrame(counts, columns=["measure", "period", "model", "days"])
    summary = counts.groupby(["measure", "period"])["days"].agg(median="median", low="min", high="max").reset_index()
    summary.round(1).to_csv(CLEAN / "delhi_heat_counts.csv", index=False)

    print("\nPer year, median model and range:\n" + summary.round(0).to_string(index=False))
    wide = counts.pivot(index=["measure", "model"], columns="period", values="days")
    print("\nModels showing an increase, of 7:\n" + (wide["future"] > wide["past"]).groupby("measure").sum().to_string())
    print("\nWeather record (ERA5), per year:")
    for measure, (var, limit) in MEASURES.items():
        yearly = (record[var] >= limit).groupby(record["time"].dt.year).sum()
        print(measure, {f"{a}-{b}": round(yearly.loc[a:b].mean(), 1) for a, b in ((1961, 1990), (1991, 2014), (2016, 2025))})


if __name__ == "__main__":
    main()
