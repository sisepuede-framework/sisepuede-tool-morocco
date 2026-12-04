"""The runs as sisepuede writes them: the folder the country notebooks save in
ssp_run_output/ (ssp_mexico CCDR_report, mexico_manager_CCDR_report.ipynb):

    sisepuede_results_sisepuede_run_<time>/
        ATTRIBUTE_PRIMARY.csv        primary_id, design_id, strategy_id, future_id of each run
        ATTRIBUTE_STRATEGY.csv       every strategy (the country's strategy_definitions.csv
                                     and the session's pathways), baseline_strategy_id
        sisepuede_results_sisepuede_run_<time>_WIDE_INPUTS_OUTPUTS.csv
                                     model outputs, then inputs, one row per primary_id and time_period
        tableau_levers_table.csv     sisepuede's LeversImplementationTable for the pathways

Primary ids are sisepuede's (SISEPUEDE._initialize_primary_keys_index): the
ordered product design x strategy x future over every design, every strategy of
ATTRIBUTE_STRATEGY and futures 0..num_lhc_samples; the tool's runs are design 0,
future 0. For ssp_mexico's strategies, 6003 -> 72072 as in its run.

The notebooks' decomposed_ssp_output.csv comes from their R post-processing
(intertemporal_decomposition.r), not from the model: not here.
"""

import datetime
import io
import logging
import pathlib
import zipfile
from typing import Dict, Iterable, List, Optional

import pandas as pd
import yaml

from sisepuede_tool import countries
from sisepuede_tool.services import library_service, persistence_service
from sisepuede_tool.services import tableau_export_service as tes

logger = logging.getLogger(__name__)

BASE_ID = 0
COLUMNS_STRATEGY = persistence_service.SISEPUEDE_STRATEGY_COLUMNS + ["baseline_strategy_id"]
COLUMNS_PRIMARY = ["primary_id", "design_id", "strategy_id", "future_id"]
INDEX = ["primary_id", "region", "time_period"]
WIDE_SUFFIX = "_WIDE_INPUTS_OUTPUTS.csv"
_NOT_VARIABLES = {"primary_id", "region", "time_period", "year", "strategy_id", "design_id", "future_id"}


def run_id(at: Optional[datetime.datetime] = None) -> str:
    """sisepuede's file-safe run id: sisepuede_run_2026-06-02T13;16;28.849519."""
    return "sisepuede_run_" + (at or datetime.datetime.now()).isoformat().replace(":", ";")


def folder_name(at: Optional[datetime.datetime] = None) -> str:
    return f"sisepuede_results_{run_id(at)}"


def _n_futures() -> int:
    """Futures in sisepuede's primary key table: the baseline future plus
    num_lhc_samples (sisepuede_config.yaml, 1000)."""
    import sisepuede

    path = pathlib.Path(sisepuede.__file__).parent / "sisepuede_config.yaml"
    try:
        n = int((yaml.safe_load(path.read_text()) or {}).get("num_lhc_samples", 1000))
    except (OSError, ValueError, TypeError):
        n = 1000
    return max(n, 0) + 1


def _library_strategies() -> pd.DataFrame:
    """Every strategy of the country's library sets' strategy_definitions.csv
    (the first set with an id wins), as sisepuede reads them."""
    frames = []
    for source, lib in countries.active().libraries.items():
        name = lib.get("strategy_definitions")
        if not name:
            continue
        path = library_service.library_dir(source) / name
        if path.exists():
            frames.append(pd.read_csv(path))
    if not frames:
        return pd.DataFrame(columns=persistence_service.SISEPUEDE_STRATEGY_COLUMNS)
    df = pd.concat(frames, ignore_index=True).drop_duplicates("strategy_id")
    return df.reindex(columns=persistence_service.SISEPUEDE_STRATEGY_COLUMNS)


def _spec_codes(spec) -> set:
    return {c for c in str(spec or "").split("|") if c}


def attribute_strategy(strategies_map, code_baseline: str = "TX:BASE") -> pd.DataFrame:
    """ATTRIBUTE_STRATEGY: the country's strategies as in its file; a session
    pathway that is not one of them, or whose transformations changed, is
    written as the tool runs it (code PFLO:<name>, as the Tableau download)."""
    lib = _library_strategies()
    rows = {int(r["strategy_id"]): r.to_dict() for _, r in lib.iterrows()}
    for sid, entry in strategies_map.items():
        codes = [c for c in entry.transformation_codes if c != code_baseline]
        if sid == BASE_ID:
            rows.setdefault(BASE_ID, {"strategy_id": BASE_ID, "strategy_code": tes.BASE_CODE,
                                      "strategy": f"Strategy {code_baseline}", "description": "",
                                      "transformation_specification": code_baseline})
            continue
        own = rows.get(sid)
        if own is not None and _spec_codes(own["transformation_specification"]) - {code_baseline} == set(codes):
            continue
        name = entry.strategy.name or str(sid)
        rows[sid] = {
            "strategy_id": sid,
            "strategy_code": tes.tableau_code(sid, name),
            "strategy": name,
            "description": getattr(entry.strategy, "description", "") or "",
            "transformation_specification": "|".join(codes) or code_baseline,
        }
    df = pd.DataFrame([rows[k] for k in sorted(rows)], columns=persistence_service.SISEPUEDE_STRATEGY_COLUMNS)
    df["strategy_id"] = df["strategy_id"].astype(int)
    df["baseline_strategy_id"] = (df["strategy_id"] == BASE_ID).astype(int)
    return df


def attribute_primary(strategy_ids_all: Iterable[int], strategy_ids_run: Iterable[int], model_attributes) -> pd.DataFrame:
    """ATTRIBUTE_PRIMARY of the runs (design 0, future 0), with sisepuede's primary ids."""
    from sisepuede.data_management.ordered_direct_product_table import OrderedDirectProductTable

    designs = model_attributes.get_dimensional_attribute_table(model_attributes.dim_design_id).key_values
    odpt = OrderedDirectProductTable(
        {"design_id": list(designs), "future_id": list(range(_n_futures())), "strategy_id": sorted(set(strategy_ids_all))},
        ["design_id", "strategy_id", "future_id"],
        key_primary="primary_id",
    )
    ids = [odpt.get_key_value(design_id=0, strategy_id=int(s), future_id=0) for s in strategy_ids_run]
    return odpt.get_indexing_dataframe(sorted(ids))[COLUMNS_PRIMARY].reset_index(drop=True)


def _frame(df: pd.DataFrame, primary_id: int, region: str) -> pd.DataFrame:
    """primary_id, region, time_period, then the variables of `df`."""
    out = df[[c for c in df.columns if c not in _NOT_VARIABLES]].copy()
    out.insert(0, "time_period", df["time_period"].values)
    out.insert(0, "region", df["region"].values if "region" in df.columns else region)
    out.insert(0, "primary_id", primary_id)
    return out


def wide_inputs_outputs(run_results, baseline_id: str, primary: pd.DataFrame, region: str) -> pd.DataFrame:
    """Outputs, then the inputs that are not outputs, by primary_id and
    time_period (the notebooks' merge of read_output and read_input)."""
    frames = []
    for _, row in primary.iterrows():
        rr = run_results[(int(row["strategy_id"]), baseline_id)]
        out = _frame(rr.df_output, int(row["primary_id"]), region)
        inp = _frame(rr.df_input, int(row["primary_id"]), region)
        # by primary_id and time period only: the outputs' region names the rows
        # (an input without a region column would get another spelling)
        inp = inp[["primary_id", "time_period"] + [c for c in inp.columns if c not in out.columns]]
        frames.append(out.merge(inp, on=["primary_id", "time_period"], how="left"))
    return pd.concat(frames, ignore_index=True)


def levers_table(strategy_ids: Iterable[int], strategies_map, transformations_obj, model_attributes) -> Optional[pd.DataFrame]:
    """sisepuede's LeversImplementationTable for the pathways (BASE left out), as
    the notebooks save it; a pathway it can't tabulate is left out
    (tableau_export_service.levers_implementation); None without any."""
    return tes.levers_implementation(strategy_ids, strategies_map, transformations_obj, model_attributes)


def tables(run_results, baseline_id: str, strategy_ids: List[int], strategies_map, transformations_obj,
           model_attributes, region: str, at: Optional[datetime.datetime] = None) -> Dict[str, pd.DataFrame]:
    """{file name in the folder: table} for the runs `strategy_ids` of `baseline_id`;
    `at` (the run time, else now) names the WIDE file and so the folder (folder_of)."""
    at = at or datetime.datetime.now()
    code_baseline = transformations_obj.code_baseline if transformations_obj is not None else "TX:BASE"
    strat = attribute_strategy(strategies_map, code_baseline)
    primary = attribute_primary(strat["strategy_id"], strategy_ids, model_attributes)
    out = {
        "ATTRIBUTE_PRIMARY.csv": primary,
        "ATTRIBUTE_STRATEGY.csv": strat,
        f"{folder_name(at)}{WIDE_SUFFIX}": wide_inputs_outputs(run_results, baseline_id, primary, region),
    }
    try:
        levers = levers_table(strategy_ids, strategies_map, transformations_obj, model_attributes)
    except Exception:  # the runs are still worth having without it
        logger.exception("SISEPUEDE outputs: tableau_levers_table.csv left out")
        levers = None
    if levers is not None:
        out["tableau_levers_table.csv"] = levers
    return out


def folder_of(tables_by_name: Dict[str, pd.DataFrame], at: Optional[datetime.datetime] = None) -> str:
    """The folder's name: the WIDE file's run id (one time for both), else from `at`."""
    wide = next((n for n in tables_by_name if n.endswith(WIDE_SUFFIX)), None)
    return wide[: -len(WIDE_SUFFIX)] if wide else folder_name(at)


def to_zip(tables_by_name: Dict[str, pd.DataFrame], at: Optional[datetime.datetime] = None) -> bytes:
    """The folder sisepuede_results_<run id>/ with the tables, zipped."""
    folder = folder_of(tables_by_name, at)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for name, df in tables_by_name.items():
            z.writestr(f"{folder}/{name}", df.to_csv(index=False, encoding="UTF-8"))
    return buf.getvalue()


def write_folder(tables_by_name: Dict[str, pd.DataFrame], parent: pathlib.Path,
                 at: Optional[datetime.datetime] = None) -> pathlib.Path:
    """Write the folder under `parent` (scripts); returns its path."""
    folder = pathlib.Path(parent) / folder_of(tables_by_name, at)
    folder.mkdir(parents=True, exist_ok=True)
    for name, df in tables_by_name.items():
        df.to_csv(folder / name, index=False, encoding="UTF-8")
    return folder
