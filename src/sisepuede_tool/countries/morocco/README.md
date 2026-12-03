# Morocco

Run it with `SSP_COUNTRY=morocco shiny run src/sisepuede_tool/app.py` (or
`sisepuede-tool --country morocco`). Opens in French; also Arabic, English and Spanish.

The tool reproduces ssp_morocco's SISEPUEDE v2 runs (first checked with sisepuede
`biomass_fix` 85198c0; now ssp_morocco 4a66946's recalibrated file and
transformations with `biomass_fix` b2e6b74, as pinned in `environment.yml`): same input file, transformations and
strategies, years 2015-2070, and NemoMod's fixed years as
`SISEPUEDE.project_scenarios` (up to sisepuede's `time_period_u0`, the year
after the current one).

## In place

| What | File | From |
|---|---|---|
| Example baseline | `baseline.csv` | ssp_morocco `ssp_modeling/input_data/mar_calibrated_sspv2_latest.csv` (2015-2070), with a `region` column (`morocco`) |
| Transformations and strategies | `library/ssp_v2/` | ssp_morocco `ssp_modeling/transformations_ssp_v2`: every `transformation_*.yaml` and `strategy_definitions.csv` |
| Ready-made pathways | `country.yaml` `pathways` | strategies of that `strategy_definitions.csv`, with their id and name: SNBC Baseline (6003, PFLO:BAU, the "BAU"), LEDS (6004, NDC/LEDS) and LEDS with Extra Ambition (6005, PFLO:LEDS_AMB: LEDS with four transformations swapped for their `_LEDS_EE` versions, plus passenger mode shift `_LEDS_EE` and solid-waste biogas for energy `_LEDS`; demonstrates Article 6); with BASE (0) the runs ssp_morocco reports. All Actions (6002) is left out, and so are the 168 TORNADO (BASE plus one transformation of LEDS or LEDS with Extra Ambition) and WHIRLPOOL (one of those pathways minus one transformation) strategies, 6006-6173: only the strategies named in `pathways` are read |
| Cost & benefit factors | `ref/cb_config_params.xlsx` | ssp_morocco `ssp_modeling/cost-benefits/cb_config_files/cb_config_params.xlsx` |
| Transformer cards | `transformer_catalog.yaml` | computed on the baseline (`SSP_COUNTRY=morocco python scripts/build_transformer_metadata.py`) |
| Flag, colours, texts that name the country | `flag.svg`, `country.yaml` (`theme`), `i18n/` | |

Strategy 0 is shown as BAU (`baseline_name`; BASE in ssp_morocco and in the Tableau download): the baseline
as it is, and the reference for costs & benefits. SNBC Baseline (BAU), LEDS and LEDS
with Extra Ambition are pathways compared with it. The texts say "relative to business as usual".

The files from ssp_morocco are refreshed with
`python scripts/update_country_data.py`; `sources.lock.json`
records the commit each copy came from. After a new baseline, rebuild the
transformer cards.

The model runs to 2070 (`last_year`). Charts and the data preview go to 2070;
the results boxes and the costs & benefits totals follow the years picked on
the charts (2030 and 2070, 2025-2070 by default).

No projects (`projects: null`): no Projects page and no project links on the
Pathways, MAC and Article 6 pages.

## Still missing

- **Names and descriptions in French and Arabic** of the 202 transformations
  (they show ssp_morocco's English names, e.g. "Scaled Default Max Parameters
  by 1.0 - ENTC: ...").
- **Article 6 and MAC data, to fix in the source** (ssp_morocco 4fdcdf6, in
  `article6/`, shown as they are): the ranked files group by transformer, and
  medium-duty and public transport are built on the light-duty transformer, so
  TFR:TRNS:SHIFT_FUEL_LIGHT_DUTY's row sums them (share 22.1 of
  Transportation's credits, which can be at most 1); the whole-economy file's
  yearly totals differ from the by-sector file's; some MACs are near-divisions
  by zero (TRNS electric efficiency ~9 million $/t). The targets
  (`target_mt_co2e`, LEDS by group, 2026-2070) match the tool's LEDS run in
  energy, transport, IPPU and waste but not in AFOLU (soil management +5.7 Mt
  in 2035), so LEDS earns small negative credits in the tool.
- **Jobs** (hidden): input-output results, working-age population and
  employment shares for Morocco.
- The older notebook (moroco_manager_wb_vf.ipynb) set the natural gas minimum
  share (`nemomod_entc_frac_min_share_production_pp_gas`) to 0.10 before
  running; the v2 file is used as it is.
