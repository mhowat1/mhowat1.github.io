# Who pays to adapt? Heat and adaptation finance from global to Delhi

PP434 final project. Live page: https://mhowat1.github.io/project/

## Rebuild everything

```
pip install -r requirements.txt
python scripts/run_pipeline.py
```

`run_pipeline.py` runs each step below in order. Use `--skip-fetch` to rebuild from the saved downloads without calling any APIs.

## Folder structure

```
index.html      project page
specs/          one Vega-Lite spec per chart
data/raw/       downloaded files, exactly as received
data/clean/     chart-ready data made by the scripts
scripts/        one script per step
```

## Charts and data

### Chart 1: projected warming by country

| | |
|---|---|
| Source | World Bank Climate Change Knowledge Portal (CCKP), CMIP6 0.25° collection ([DOI](https://doi.org/10.57966/b54h-7s87), CC BY 4.0) |
| Access | CCKP API, no key needed. URL pattern documented at the top of `scripts/fetch_cckp.py`; codebook in the [CCKP metadata document](https://climateknowledgeportal.worldbank.org/media/document/metatag.pdf) |
| Variable | Change in annual mean temperature (`tas` anomaly, °C) vs 1995–2014, for SSP1-2.6, SSP2-4.5, SSP3-7.0 and SSP5-8.5, in 2040–2059, 2060–2079 and 2080–2099. 10th, 50th and 90th percentiles of the model ensemble |
| Map | [world-atlas v2](https://github.com/topojson/world-atlas) 1:50m TopoJSON (Natural Earth boundaries, ISC licence) |
| Scripts | `fetch_cckp.py` downloads the projections; `prep_chart1.py` adds ISO numeric codes so the data joins the map |
| Output | `data/clean/chart1_warming.csv`, drawn by `specs/chart1.json` |

Notes:
- The map file identifies countries by ISO numeric codes stored as text (`"004"`); CCKP uses ISO alpha-3 (`AFG`). `prep_chart1.py` converts between them and lists any country it can't match.
- Kosovo, Northern Cyprus, Somaliland and Siachen Glacier have no ISO code in the map file and show in grey.
- Boundaries are Natural Earth's de facto lines and imply no position on disputed territory.