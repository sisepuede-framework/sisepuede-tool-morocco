"""Snapshot of everything the tool computes for one country, without the browser.

Used to check that a change to the code does not change the results: run it
before and after, then compare the two folders with scripts/compare_snapshots.py.

It does what a session does by default: loads the country's example baseline,
builds its ready-made pathways, runs them and BAU
(all sectors; NemoMod only with --nemomod, as the Run page's switch is off by
default), computes costs & benefits against BAU, and saves:

    emissions_<pathway>.csv        subsector emissions (Emissions page)
    output_<pathway>.csv.gz        the full model output
    cb_long.csv                    costs & benefits, long (C&B page)
    tableau/*.csv                  the Tableau zip tables
    ssp_run_output/sisepuede_results_sisepuede_run_<time>/
                                   the SISEPUEDE outputs download (ATTRIBUTE_PRIMARY,
                                   ATTRIBUTE_STRATEGY, WIDE_INPUTS_OUTPUTS, levers)
    article6_<pathway>.csv         Article 6 credit estimate
    mac.csv, a6_ranked.csv         static MAC / Article 6 files
    jobs_<table>.csv               Jobs page tables
    projects.csv, project_links.csv
    library.csv, pathways.csv      library items and pathway definitions
    i18n_<lang>.csv                every text key and its text
    transformer_metadata.json      the transformer card catalog
    runs.csv                       each run: ok, NemoMod status (OPTIMAL or why not)
    errors.txt                     any part that failed (also a result)

Usage:
    python scripts/country_snapshot.py --out snapshots/after [--nemomod]
"""

import argparse
import json
import os
import pathlib
import sys
import traceback

import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sisepuede_tool import countries  # noqa: E402

# the country is read once, at import: set it before the rest of the tool loads
os.environ[countries.ENV_VAR] = countries.requested(sys.argv)

from sisepuede_tool import config  # noqa: E402
from sisepuede_tool.services import (  # noqa: E402
    article6_service,
    catalog_service,
    cb_summary_service,
    cost_benefit_service,
    emissions_service,
    i18n,
    input_service,
    jobs_service,
    library_service,
    mac_service,
    pathway_service,
    persistence_service,
    projects_service,
    run_service,
    ssp_output_service,
    strategy_service,
    tableau_export_service as tes,
    transformation_service,
    transformer_metadata_service,
)
from sisepuede_tool.models.strategy_entry import StrategyEntry  # noqa: E402

SECTORS = ["AFOLU", "Circular Economy", "Energy", "IPPU", "Socioeconomic"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--country", default=countries.requested(), help="country pack (default $SSP_COUNTRY or morocco)")
    parser.add_argument("--nemomod", action="store_true", help="run electricity production (NemoMod)")
    args = parser.parse_args()
    out: pathlib.Path = args.out
    (out / "tableau").mkdir(parents=True, exist_ok=True)
    errors = []

    def part(name, fn):
        try:
            fn()
            print(f"ok    {name}", flush=True)
        except Exception:
            errors.append(f"== {name}\n{traceback.format_exc()}")
            print(f"FAIL  {name}", flush=True)

    def save(df: pd.DataFrame, name: str) -> None:
        df.to_csv(out / name, index=False)

    # static content (no run needed)
    def _i18n():
        for lang in i18n.LANGUAGES:
            cat = i18n.catalog(lang)
            save(pd.DataFrame(sorted(cat.items()), columns=["key", "text"]), f"i18n_{lang}.csv")

    part("i18n", _i18n)
    part("transformer_metadata", lambda: (out / "transformer_metadata.json").write_text(
        json.dumps(transformer_metadata_service.load_catalog(), sort_keys=True, indent=1, default=str)))
    part("mac", lambda: save(mac_service.load(), "mac.csv"))
    part("a6_ranked", lambda: save(article6_service.load_ranked(), "a6_ranked.csv"))
    part("a6_ranked_aggregate", lambda: save(article6_service.load_ranked_aggregate(), "a6_ranked_aggregate.csv"))
    part("jobs", lambda: [save(df, f"jobs_{k}.csv") for k, df in sorted(jobs_service.load().items())])

    records = projects_service.load_project_records_cached(config.PROJECTS_XLSX_PATH)
    part("projects", lambda: save(records, "projects.csv"))

    # session start, as app_shell.server and page_data_input._init_catalog
    model_attributes = catalog_service.build_model_attributes()
    links = projects_service.default_links(records, library_service.load_library())
    result = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), model_attributes)
    if not result.ok:
        raise SystemExit(f"example baseline does not validate: {result}")
    catalog = catalog_service.build_transformers_catalog(result.df)
    tobj = transformation_service.create_transformations_collection(catalog)
    library_items = library_service.add_library_to_collection(tobj, catalog)
    unusable = {i.code for i in library_items if not i.ok}
    links = {k: (None if v in unusable else v) for k, v in links.items()}
    save(pd.DataFrame(sorted(links.items()), columns=["project", "transformation"]), "project_links.csv")
    save(pd.DataFrame([{"code": i.code, "source": i.source, "ok": i.ok, "error": getattr(i, "error", None)}
                       for i in library_items], columns=["code", "source", "ok", "error"]).sort_values("code"),
         "library.csv")  # (a country with no library: empty)

    pathways = {0: StrategyEntry(strategy=strategy_service.build_baseline_strategy(tobj),
                                 transformation_codes=[tobj.code_baseline])}
    pathways = pathway_service.add_country_pathways(pathways, tobj, library_items)
    save(persistence_service.strategies_to_dataframe(pathways), "pathways.csv")
    save(pd.DataFrame([{"strategy_id": sid, "code": c} for sid, e in sorted(pathways.items())
                       for c in e.transformation_codes]), "pathway_codes.csv")

    # runs
    models = run_service.build_models(model_attributes)
    strategies = persistence_service.build_strategies(pathways, tobj)  # as the Run page
    bid = "example"
    runs = {}
    for sid, entry in sorted(pathways.items()):
        name = "BAU" if sid == pathway_service.BAU_STRATEGY_ID else entry.strategy.name
        print(f"run   {name} ...", flush=True)
        rr = run_service.run_combination(models, strategies.get_strategy(sid), result.df, result.region, args.nemomod,
                                         sid, bid, models_run=SECTORS, base_year=entry.base_year, fresh=True)
        print(f"      ok={rr.ok} {rr.elapsed_seconds:.0f}s {rr.error or ''}", flush=True)
        runs[(sid, bid)] = rr
        slug = name.replace(".", "")
        if rr.ok:
            rr.df_output.to_csv(out / f"output_{slug}.csv.gz", index=False)
            part(f"emissions_{slug}", lambda rr=rr, slug=slug: save(
                emissions_service.by_subsector(rr.df_output).reset_index(), f"emissions_{slug}.csv"))
        else:
            errors.append(f"== run {name}\n{rr.error}")

    # a NemoMod status other than OPTIMAL (e.g. TIME_LIMIT) leaves electricity empty: the app warns
    save(pd.DataFrame([{"strategy_id": sid, "ok": rr.ok, "nemomod_status": rr.nemomod_status}
                       for (sid, _), rr in sorted(runs.items())]), "runs.csv")
    for (sid, _), rr in sorted(runs.items()):
        if rr.nemomod_failed:
            errors.append(f"== run {sid}: NemoMod status {rr.nemomod_status} (electricity results missing)")

    ok_ids = sorted(sid for (sid, _), rr in runs.items() if rr.ok)
    attr_strat = tes.strategy_table(pathways, ok_ids)
    df_wide = cost_benefit_service.build_wide_results(runs, bid, ok_ids, model_attributes)

    # costs & benefits against BAU
    cb = {}

    def _cb():
        wrapper = cost_benefit_service.build_cb_wrapper(model_attributes, config.CB_CONFIG_XLSX_PATH)
        if ok_ids == [pathway_service.BAU_STRATEGY_ID]:  # only the reference ran: nothing to compare, as the Run page
            return
        code_base = pathways[pathway_service.BAU_STRATEGY_ID].strategy.code
        df_cb, df_attr, cb_data = cost_benefit_service.calculate_cost_benefit_detail(wrapper, df_wide, pathways, code_base)
        cb["data"] = cb_data
        save(cb_summary_service.to_long(df_cb, df_attr, config.CB_CONFIG_XLSX_PATH), "cb_long.csv")

    part("costs_benefits", _cb)

    # Tableau zip tables
    part("tableau_emissions", lambda: save(tes.emissions_table(df_wide, attr_strat), "tableau/emissions.csv"))
    part("tableau_drivers", lambda: save(tes.drivers_table(df_wide, attr_strat), "tableau/drivers.csv"))
    if "data" in cb:
        part("tableau_cb_data", lambda: save(tes.recode_cb(cb["data"], attr_strat), "tableau/cb_data.csv"))
    part("tableau_levers", lambda: save(tes.levers_table(ok_ids, pathways, tobj, model_attributes),
                                        "tableau/tableau_levers_table_complete.csv"))

    # the SISEPUEDE outputs download
    part("ssp_output", lambda: ssp_output_service.write_folder(
        ssp_output_service.tables(runs, bid, ok_ids, pathways, tobj, model_attributes, result.region),
        out / "ssp_run_output"))

    # Article 6 credit estimate for each pathway that ran
    def _a6():
        ref = article6_service.load_reference()
        for sid in ok_ids:
            if sid == pathway_service.BAU_STRATEGY_ID:
                continue
            est = article6_service.credit_estimate(runs[(sid, bid)].df_output, model_attributes, ref)
            save(est, f"article6_{pathways[sid].strategy.name.replace('.', '')}.csv")

    part("article6", _a6)

    (out / "errors.txt").write_text("\n".join(errors) if errors else "none\n")
    print(f"done: {out} ({len(errors)} problem(s))")


if __name__ == "__main__":
    main()
