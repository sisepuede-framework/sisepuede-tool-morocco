"""Turning SISEPUEDE run results into cost/benefit figures via
`costs_benefits_ssp.CBSSPWrapperForDFComparison`.

The wrapper needs one wide DataFrame per baseline -- input drivers and model
output side by side, one row per (strategy_id, time_period) -- plus a
strategy attribute table shaped like `strategy_definitions.csv`
(`persistence_service.strategies_to_dataframe`). It has no baseline/scenario
dimension of its own, so cost/benefit figures are computed once per
baseline_id, never across baselines combined.
"""

import pathlib
from typing import Dict, List, Optional, Tuple

import pandas as pd
import sisepuede.utilities._toolbox as sf
from costs_benefits_ssp.cb_ssp_wrapper_for_df_comparison import CBSSPWrapperForDFComparison
from sisepuede.core.model_attributes import ModelAttributes

from sisepuede_tool.models.run_result import RunResult
from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool import countries
from sisepuede_tool.services import persistence_service


def build_cb_wrapper(
    model_attributes: ModelAttributes, cb_config_path: pathlib.Path
) -> CBSSPWrapperForDFComparison:
    return CBSSPWrapperForDFComparison(model_attributes, cb_config_path)


# costs_benefits_ssp's wrapper drops the electricity (entc) technical costs that
# come out positive, as a wrong sign (its "TEMP PATCH"). The tool keeps them in
# every country, as ssp_indonesia's cost_benefits_pipeline.py (2026-12-04): a
# positive electricity technical cost is avoided investment (fewer plants than
# business as usual), a saving. country.yaml cb_keep_entc_savings: false brings
# back the wrapper's drop
KEEP_ENTC_SAVINGS = bool(countries.active().get("cb_keep_entc_savings", True))


def reshape(
    cb_wrapper: CBSSPWrapperForDFComparison,
    results_shifted: pd.DataFrame,
    strategy_id_map: Dict[str, int],
    primary_id_map: Dict[str, int],
    keep_entc_savings: Optional[bool] = None,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """(df_cb, df_attr_variable) as the wrapper's _reshape; with
    keep_entc_savings (default: the country's) its steps without the wrong-sign
    drop, so a positive electricity technical cost counts as a saving."""
    keep = KEEP_ENTC_SAVINGS if keep_entc_savings is None else keep_entc_savings
    if not keep:
        return cb_wrapper._reshape(results_shifted, strategy_id_map, primary_id_map)

    w = cb_wrapper
    df = results_shifted.copy()
    attr = w._get_attr_variables(df)
    df = pd.concat([df, attr.drop(columns=[w.field_variable])], axis=1)
    df[w.field_value] = df[w.field_value] / 1e9  # USD -> billion USD
    df = df[~df[w.field_item_2].astype(str).str.contains("shifted", na=False)]
    df = df[~df[w.field_variable].astype(str).str.contains("shifted2", na=False)]
    df[w.key_strategy] = df[w.field_strategy_code].map(strategy_id_map)
    df[w.key_primary] = df[w.field_strategy_code].map(primary_id_map)
    df[w.field_variable] = [x.replace(":", "_") for x in df[w.field_variable].astype(str).values]

    fields = w._get_attr_variables(None, fields_only=True)
    df_attr = df[fields].copy().drop_duplicates().sort_values(by=[w.field_variable]).reset_index(drop=True)
    ind = [w.key_strategy, w.key_time_period, w.field_variable]
    df = df[ind + [w.field_value]].groupby(ind).sum().reset_index()
    df = sf.pivot_df_clean(df, [w.field_variable], [w.field_value]).sort_values(by=[w.key_strategy, w.key_time_period]).reset_index(drop=True)
    return df, df_attr


def _merge_input_output(
    df_input: pd.DataFrame,
    df_output: pd.DataFrame,
    strategy_id: int,
    model_attributes: ModelAttributes,
) -> pd.DataFrame:
    """Wide-merge one strategy's transformed input and SISEPUEDE output on
    (dim_strategy_id, dim_time_period). `df_output` carries neither
    dim_strategy_id nor region (confirmed empirically -- SISEPUEDE's output
    is otherwise unindexed by either), so both are added here before the
    merge; `df_input` already carries both. For columns present in both
    frames (pass-through driver variables the model also echoes into its
    output), the output's value wins -- it reflects the model's final,
    post-transformation state.
    """
    key_strategy = model_attributes.dim_strategy_id
    key_time = model_attributes.dim_time_period

    df_output = df_output.copy()
    df_output[key_strategy] = strategy_id
    if "region" not in df_output.columns:
        region_by_time = df_input.set_index(key_time)["region"]
        df_output["region"] = df_output[key_time].map(region_by_time)

    overlap = (set(df_input.columns) & set(df_output.columns)) - {key_strategy, key_time}
    df_input_reduced = df_input.drop(columns=list(overlap))

    return df_input_reduced.merge(df_output, on=[key_strategy, key_time], how="inner")


def build_wide_results(
    run_results: Dict[Tuple[int, str], RunResult],
    baseline_id: str,
    strategy_ids: List[int],
    model_attributes: ModelAttributes,
) -> pd.DataFrame:
    """Merge and concatenate every successful (strategy_id, baseline_id)
    RunResult for the given baseline into one wide DataFrame -- one strategy's
    input+output per row-block, stacked row-wise across strategies."""
    frames = []
    for strategy_id in strategy_ids:
        result = run_results.get((strategy_id, baseline_id))
        if result is None or not result.ok or result.df_input is None or result.df_output is None:
            continue
        frames.append(_merge_input_output(result.df_input, result.df_output, strategy_id, model_attributes))

    if not frames:
        raise ValueError(f"No successful run results for baseline '{baseline_id}' to build cost-benefit input from.")

    return pd.concat(frames, ignore_index=True)


def calculate_cost_benefit(
    cb_wrapper: CBSSPWrapperForDFComparison,
    df_wide: pd.DataFrame,
    strategies_map: Dict[int, StrategyEntry],
    code_strat_base: str,
) -> Tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (df_cb, df_attr_variable) -- cost/benefit results by strategy
    and time period, and the variable attribute table used to group/label
    them for graphics."""
    df_cb, df_attr_variable, _ = calculate_cost_benefit_detail(cb_wrapper, df_wide, strategies_map, code_strat_base)
    return df_cb, df_attr_variable


def calculate_cost_benefit_detail(
    cb_wrapper: CBSSPWrapperForDFComparison,
    df_wide: pd.DataFrame,
    strategies_map: Dict[int, StrategyEntry],
    code_strat_base: str,
) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """calculate_cost_benefit plus cb_data (the long table of the Tableau
    workbook, tableau_export_service.cb_table). The steps of the wrapper's
    _calculate, kept apart so the rows before its pivot are not lost."""
    from sisepuede_tool.services import tableau_export_service

    # sisepuede's columns only (base_year is the tool's)
    attr_strat = persistence_service.strategies_to_dataframe(strategies_map).drop(columns=["base_year"])
    attr_prim = cb_wrapper._update_cb_components(df_wide, attr_strat, code_strat_base=code_strat_base)
    strategy_id_map, primary_id_map = cb_wrapper._build_strategy_maps(attr_prim, attr_strat)

    cb_obj = cb_wrapper.cb_obj
    df_all = pd.concat(
        [cb_obj.compute_system_cost_for_all_strategies(verbose=False), cb_obj.compute_technical_cost_for_all_strategies(verbose=False)],
        ignore_index=True,
    )
    df_all = cb_obj.cb_shift_costs(cb_obj.cb_process_interactions(df_all))

    df_cb, df_attr_variable = reshape(cb_wrapper, df_all.copy(), strategy_id_map, primary_id_map)
    cb_data = tableau_export_service.cb_table(df_all, df_wide, strategy_id_map, primary_id_map)
    return df_cb, df_attr_variable, cb_data


def get_cba_plot_data(
    cb_wrapper: CBSSPWrapperForDFComparison,
    df_cb: pd.DataFrame,
    df_attr_variable: pd.DataFrame,
    key_grouping: Optional[str] = None,
) -> pd.DataFrame:
    """[strategy_id, time_period, <cb_type or other grouping>...] -- each
    grouping column is the sum of every variable in df_cb belonging to that
    group (per df_attr_variable), ready to melt into a stacked bar chart.
    Note the baseline ("BASE") strategy is never present here -- cost/benefit
    figures are deltas relative to it, not absolute values for it."""
    return cb_wrapper.get_cba_plot_data(df_cb, df_attr_variable, key_grouping=key_grouping)
