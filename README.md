# sisepuede-tool-morocco

A [Shiny for Python](https://shiny.posit.co/py/) web app for building
decarbonization pathways for Morocco with the
[SISEPUEDE](https://github.com/jcsyme/sisepuede) model. You load a baseline
dataset, put transformations together into pathways, run them, and compare
emissions and costs & benefits against business as usual. The *Article 6* tab
estimates the carbon credits a pathway could sell for going beyond its
reference pathway, and *Abatement costs* shows the cost per tonne abated of
each transformation.

Morocco's data (baseline, transformations, pathways, cost factors, Article 6
and MAC files, texts and settings) is in `src/sisepuede_tool/countries/morocco/`
(see [Morocco's data](#moroccos-data)).

## Requirements

- **conda.** We recommend [Miniforge](https://github.com/conda-forge/miniforge).
  Any conda or mamba install also works.
- **git**, because pip installs `sisepuede` and `costs_benefits_ssp` straight
  from GitHub.
- **Internet access** for the first install and the first model run.
- About **5 GB** of free disk space for the Python env plus Julia and its
  solvers.

You don't need to install Julia yourself. The first time the energy model runs,
SISEPUEDE downloads the Julia version it needs (see
[First run](#first-run-takes-a-few-minutes)).

Development and testing were done on macOS. Linux should work too. Windows
hasn't been tested.

## Installation

```bash
git clone https://github.com/sisepuede-framework/sisepuede-tool-morocco.git
cd sisepuede-tool-morocco

conda env create -f environment.yml
conda activate ssp_biomass_env
```

`environment.yml` sets up a conda env named `ssp_biomass_env` with:

- Python 3.13 (SISEPUEDE requires exactly 3.13)
- the geospatial and scientific packages SISEPUEDE needs, from conda-forge
- `sisepuede` from the `biomass_fix` branch on GitHub (SISEPUEDE v2), pinned to a commit in `environment.yml`
- `costs_benefits_ssp` from GitHub (the version on PyPI is a different one)
- this repo itself, installed in editable mode with its dev extras (shiny,
  shinywidgets, plotly, pytest, ...)

Run `conda env create` from the repo root, because the env file installs `.`
in editable mode.

Nothing else is needed: the app runs from this repo alone. The Article 6
calculation (`ssp_asix.py` of
[`sisepuede_a6`](https://github.com/jcsyme/sisepuede_a6)) is copied into
`src/sisepuede_tool/vendor/`, and its data is in
`src/sisepuede_tool/countries/morocco/article6/`.

## Running the app

```bash
conda activate ssp_biomass_env
shiny run --launch-browser src/sisepuede_tool/app.py
```

The app opens at <http://127.0.0.1:8000>. Two variations:

```bash
# auto-reload when you edit the code
shiny run --reload --launch-browser src/sisepuede_tool/app.py

# keep a log of the server output (handy for debugging failed runs)
mkdir -p logs && shiny run --launch-browser src/sisepuede_tool/app.py 2>&1 | tee logs/app_$(date +%Y%m%d_%H%M%S).log
```

You can also start it with the `sisepuede-tool` command, which the editable
install adds.

### First run takes a few minutes

The first time you run a pathway, SISEPUEDE installs Julia 1.13 and the
NemoMod energy model with its solvers (via `juliapkg`). This takes **about 4
minutes**, and the log shows nothing past `Importing Julia...` while it
happens. That's expected: it only happens once and nothing has hung.

## Quick start

1. **Baseline data**: Morocco's baseline (ssp_morocco's calibrated input,
   2015-2070) is loaded automatically as *Example input* when the app starts.
   To use your own, upload a baseline CSV and click *Add baseline* (and remove
   *Example input* with × if you don't need it).
2. **Pathways**: the ready-made pathways are preloaded: SNBC Baseline, LEDS and
   LEDS with Extra Ambition. Open a transformer, reuse a ready-made
   transformation or create your own, and add it to a pathway.
3. **Run**: pick the baselines and pathways you want and run them.
4. **Results**: look at *Emissions & drivers* and *Costs & benefits*. Both
   are compared against business as usual (BASE). *Article 6* shows the
   credits of the pathways that go beyond LEDS (see [Article 6](#article-6)).
   *SISEPUEDE outputs (.zip)*, on every results page, downloads the runs of
   the chosen baseline as sisepuede saves them (the `ssp_run_output` folder of
   the country notebooks): `sisepuede_results_sisepuede_run_<time>/` with
   `ATTRIBUTE_PRIMARY.csv`, `ATTRIBUTE_STRATEGY.csv`,
   `..._WIDE_INPUTS_OUTPUTS.csv` (model outputs and inputs) and
   `tableau_levers_table.csv`. *Tableau data (.zip)* has the Tableau tables.

The first baseline you add sets the region for the whole session. Every
baseline after that has to be for the same region.

## Article 6

The *Article 6* tab estimates the credits a country could transfer under
Article 6 of the Paris Agreement: the emission reductions a pathway achieves
**beyond its targets**, valued at a carbon price. The app doesn't do the
calculation itself: for each pathway it calls `get_credit_estimate` from
[`sisepuede_a6`](https://github.com/jcsyme/sisepuede_a6)'s `ssp_asix.py`, with
the app's `ModelAttributes`. That file is copied unchanged into
`src/sisepuede_tool/vendor/ssp_asix.py` (the commit it comes from, and how to
update it, are in `src/sisepuede_tool/vendor/README.md`). A new version of the
file changes the app's results.

The credits are computed for each target year (2026-2070) and each emission
group (Agriculture, Transportation, IPPU, ...), and valued at the carbon price
of that year (USD/tCO2e). The targets are the LEDS pathway's emissions by group.

- Only pathways that go **beyond LEDS** are shown (LEDS with Extra Ambition,
  or your own pathway with transformations beyond LEDS and SNBC Baseline).
  Business as usual, SNBC Baseline and LEDS are listed as "Not shown".
- **Carbon price.** The page shows the price used for each target year. Turn on
  *Advanced options* (sidebar) to change it per year. The tiles, chart and
  download update right away without a new run; *Reset to reference prices*
  goes back.
- **Electricity model.** Electricity (Energy Technology) and fugitive emissions
  are only computed when *Run electricity dispatch (NemoMod)* is ticked on the
  *Run* page. Without them those two groups have no emissions, and the page says so.
- **Price benchmarks.** With *Advanced options* on, the price box also shows
  World Bank carbon prices (carbon taxes and ETSs, 2010–2026) to compare with:
  MENA and African peers, major ETSs, and medians by region, income group and
  instrument type. Source: World Bank, *Carbon Pricing Dashboard*, "Download
  data" (1 April 2026),
  https://carbonpricingdashboard.worldbank.org/about-us#download-data. The
  workbook, its citation and how it is processed are in
  `data/world_bank_carbon_pricing/`.

The targets, carbon prices, emission groupings, ranked MAC files and the MAC
file of the *Abatement costs* tab are kept in this repo, in
`countries/morocco/article6/`, copied from ssp_morocco's
`ssp_modeling/experiments_article_6`. Refresh them with
`python scripts/update_country_data.py --only article6/`. Edit those CSVs (same
columns) and restart the app to use other values.

## Baseline CSV format

A baseline is a SISEPUEDE input data frame. That means one row per time period
and one column per model input variable, plus `region`, `time_period` and
`year` columns. The example input `src/sisepuede_tool/countries/morocco/baseline.csv`
shows the expected format.

When you choose a file, the *Baseline data* page checks it and lists any model
inputs it's missing. SISEPUEDE still accepts a file with missing columns, but
the sector models that need those inputs fail when you run them (e.g. a missing
AFOLU input breaks AFOLU, which also means no costs & benefits). Fix any
missing columns before you run.

## Runs and saved work

**Runs in parallel.** The model runs in worker processes that start with the
app, each with its own Julia: the first one alone (it sets Julia up and does a
warm-up run with NemoMod, so the solver is compiled once), then the others.
Runs are queued and go to the next free worker; the Run page stays usable and
shows each run as waiting, running or done. About 2.5 GB of memory per running
worker.

**Saved work.** Everything a session does (baselines, pathways, runs, costs &
benefits) is saved on the server as it happens, in a *workspace* the browser
remembers: reloading the page, closing the tab or restarting the app brings it
back, and runs that were still going are picked up. *Workspace* (bottom of the
sidebar) downloads it as a .zip, opens one, or starts a new one (the current one
is deleted, after confirmation). While runs are in progress the browser asks
before closing the page. When the shipped data changes (a new baseline,
transformations or pathways), a saved workspace takes it when it's opened.

A run whose electricity model finds no solution is a **failed run**: without
electricity its results aren't valid (and Article 6 would count credits that
don't exist), so nothing of it is kept or shown, and it can be retried from the
run history. When NemoMod only ran out of time (`TIME_LIMIT`) the tool tries
once more by itself first.

Settings (environment variables):

| Variable | Default | |
|---|---|---|
| `SSP_RUN_WORKERS` | from the machine, at most 4 | runs at a time |
| `SSP_RUN_WARMUP` | `1` | `0` skips the workers' warm-up run |
| `SSP_NEMOMOD_TIME_LIMIT` | `300` | seconds NemoMod's solver gets per optimization (sisepuede's default, 30, sometimes stopped it with `TIME_LIMIT` and electricity at 0) |
| `SSP_WORKSPACES_DIR` | `<repo>/workspaces` | where workspaces are kept |
| `SSP_WORKSPACE_MAX_DAYS` | unset (keep) | on a shared server, delete workspaces untouched for this many days |

## Morocco's data

Everything specific to Morocco is in `src/sisepuede_tool/countries/morocco/`;
everything else is shared code:

```
countries/morocco/
  country.yaml               name, flag, languages, hidden pages, file names,
                             ready-made pathways, Article 6 and MAC parameters
  baseline.csv               example input, preloaded at start (ssp_morocco)
  library/ssp_v2/            transformations and strategy_definitions.csv (ssp_morocco)
  ref/                       cost & benefit factors (ssp_morocco)
  article6/                  Article 6 and MAC files (ssp_morocco)
  fiscal/                    Fiscal policies tab data (CPAT-CDPM bridge, LEDS)
  jobs/                      Jobs & skills tab data
  transformer_catalog.yaml   transformer cards, computed on the baseline
  flag.svg
  i18n/<lang>/               texts that name the country or its pathways
  README.md                  where each file comes from, what is still missing
```

`country.yaml` explains each setting: pages hidden for lack of data
(`hidden_pages`), languages (`languages`, `default_language`), the model's
years (`last_year: 2070`), NemoMod's fixed historical years
(`nemomod_base: time_period_u0`), the name of strategy 0 (`baseline_name:
BAU`), the transformation set (`libraries`) and the ready-made pathways
(`pathways`, by strategy code in `strategy_definitions.csv`). Runs go through
sisepuede's own `Strategies` collection, built from the same table the tool
exports as `strategy_definitions.csv`.

**Files from ssp_morocco** (baseline, transformations, cost factors, Article 6
and MAC files) are listed under `sources` in `country.yaml` and kept as a copy
here; refresh them with `python scripts/update_country_data.py`, which also
records the commit each one came from (`sources.lock.json`). After a new
baseline, rebuild the transformer cards with
`python scripts/build_transformer_metadata.py`.

**Checking that a change to the code doesn't change the results:**

```bash
python scripts/country_snapshot.py --out snapshots/before   # before the change
python scripts/country_snapshot.py --out snapshots/after    # after it
python scripts/compare_snapshots.py snapshots/before snapshots/after
```

Add `--nemomod` to include the electricity model (about 3 minutes).

## Running tests

```bash
conda activate ssp_biomass_env
pytest tests/
```

## Repository layout

```
src/sisepuede_tool/
  app.py              Shiny entry point
  config.py           paths resolved from the installed sisepuede package and Morocco's folder
  countries/morocco/  Morocco's data and settings (see Morocco's data)
  ui/                 one module per page, plus the app shell and navigation
  services/           logic with no UI (catalog, runs, costs & benefits, ...)
  models/             dataclasses shared between UI and services
  resources/          shared YAML configs, texts (i18n), CSS theme
tests/                pytest suite
scripts/              data refresh, transformer cards, snapshot/compare checks
data/                 source data kept with its citation (World Bank carbon prices)
```

## Troubleshooting

- **Something failed but the app shows no error.** Errors from model runs and
  costs & benefits appear only as notifications in the app, not in the
  terminal. If a sector model fails (for example *"Error running AFOLU model:
  ... fields ... are missing"*), the warning shows up in the server log. Run
  with the `tee` command above so you have a copy.
- **Article 6 shows no credits.** Only pathways beyond LEDS are shown: run
  LEDS with Extra Ambition (or your own pathway with transformations beyond
  LEDS).
- **A run uses an old baseline.** The app keeps every baseline you've added
  for the session. Remove the old ones on *Baseline data*, or restart the app.
- **Checking which `sisepuede` commit is installed:**

  ```bash
  cat $(python -c "import sisepuede,os;print(os.path.dirname(sisepuede.__file__))")/../sisepuede-*.dist-info/direct_url.json
  ```

## License

MIT. See [LICENSE](LICENSE).
