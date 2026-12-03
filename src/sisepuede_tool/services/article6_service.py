"""Article 6 credit estimate, computed by sisepuede_a6's code.

The calculation is not done here: credit_estimate() calls
ssp_asix.get_credit_estimate() of sisepuede_a6
(https://github.com/jcsyme/sisepuede_a6), copied unchanged into this repo
(sisepuede_tool/vendor/ssp_asix.py, its commit in vendor/README.md), so the app
needs nothing outside this repo. A new version of that file changes the tool's
results.

Reference data, kept in this repo: the country's article6/ folder (country.yaml
`article6.dir`; Morocco: ssp_morocco's experiments_article_6, refreshed by
scripts/update_country_data.py). A country without targets yet
(`targets: null`) gets only the ranked files' charts:
- emission_groupings_example.csv: emission_grouping, sisepuede_fields
  ("|"-separated output fields summed into the group);
- ndc_targets_for_a6_demo.csv: year, emission_grouping, the target (MtCO2e;
  column `targets_column`, where they come from `targets_source`: "inventory"
  or "model", a model run, as ssp_asix.EmissionGroupingTarget takes them);
- carbon_prices_example.csv: year, price_mm_usd_carbon_per_mt (million USD per
  MtCO2e = USD per tCO2e);
- temporary_a6_ranked_mac_bar_df.csv (static, sisepuede_a6's own LEP run):
  credit value (total_value_carbon_credits_mm_usd) by year, emission group and
  transformer, with the transformer's MAC in that group
  (mac_aggregate_usd_per_tonne); shown as it is.
"""

import functools
import pathlib
import warnings
from typing import Dict, Iterable, Optional

import pandas as pd
from sisepuede.core.support_classes import TimePeriods

from sisepuede_tool import config

DELIM_SSP_FIELDS = "|"
FIELD_GROUP = "emission_grouping"
FIELD_SSP_FIELDS = "sisepuede_fields"
FIELD_TARGET = "target_mt_co2e"
FIELD_PRICE = "price_mm_usd_carbon_per_mt"

# the country's files and parameters (country.yaml `article6`)
_A6 = config.COUNTRY.article6
# where the targets come from, as ssp_asix takes it: "inventory" or "model"
TARGETS_SOURCE = _A6.get("targets_source", "inventory")

# last year of the NDC targets (Egypt: NDC2.0, 2035); the a6 targets after it
# carry on its NDC run, they are not part of the NDC
NDC_LAST_YEAR = _A6.get("ndc_last_year")

A6_REF_DIR = config.COUNTRY.path(_A6.get("dir", "article6"))
RANKED_PATH = A6_REF_DIR / _A6["ranked"]
# NDC targets by group and year: without them (`targets: null`, or no file) no
# credits from the tool's runs, only the ranked files' charts
TARGETS_PATH = A6_REF_DIR / _A6["targets"] if _A6.get("targets") else None
HAS_TARGETS = TARGETS_PATH is not None and TARGETS_PATH.exists()
# a country that names the pair to compare (`article6.compare`, Morocco): the
# credits by emission group are the picked pathway's against the other's run;
# else (Egypt) each pathway's that earns credits against the targets file
HAS_COMPARE = bool(_A6.get("compare"))
FIELD_KERNEL = "transformer_kernel_code"
FIELD_MAC = "mac_aggregate_usd_per_tonne"
FIELD_VALUE = "total_value_carbon_credits_mm_usd"
# the same credits split among the transformers by their whole-economy share (no group)
AGGREGATE_PATH = A6_REF_DIR / _A6["ranked_aggregate"]

# the aggregate file has no group: every transformer in one, the whole economy
WHOLE_ECONOMY = "All"


@functools.lru_cache(maxsize=1)
def asix():
    """sisepuede_a6's ssp_asix module (the copy in sisepuede_tool/vendor)."""
    with warnings.catch_warnings():
        # its notice on import that the cost units are fixed in the module
        warnings.filterwarnings("ignore", message="_UNITS_COST hard coded")
        from sisepuede_tool.vendor import ssp_asix
    return ssp_asix


@functools.lru_cache(maxsize=1)
def load_reference() -> Dict[str, pd.DataFrame]:
    """{"groupings", "targets", "prices"} from the country's A6 folder; targets
    empty (no rows) when the country has none yet (HAS_TARGETS)."""
    return {
        "groupings": pd.read_csv(A6_REF_DIR / _A6["groupings"]),
        # the target column under one name here (FIELD_TARGET); credit_estimate()
        # hands it to ssp_asix under the name it expects for TARGETS_SOURCE
        "targets": pd.read_csv(TARGETS_PATH).rename(columns={_A6.get("targets_column", FIELD_TARGET): FIELD_TARGET})
        if HAS_TARGETS else pd.DataFrame(columns=["year", FIELD_GROUP, FIELD_TARGET]),
        "prices": pd.read_csv(A6_REF_DIR / _A6["prices"]),
    }


def _without_conflicts(df: pd.DataFrame, keys: list) -> pd.DataFrame:
    """The file's rows as they are, without exact repeats; a transformer with
    several *different* rows for the same keys (year, group) is left out, as
    there is no telling which is right (ssp_morocco's files, 2026-11-29: 81 rows
    per year for TFR:TRNS:SHIFT_FUEL_LIGHT_DUTY). Those left out are in
    `.attrs["left_out"]`, for the page to say so."""
    df = df.drop_duplicates()
    clash = df.duplicated(keys, keep=False)
    left_out = sorted(df.loc[clash, FIELD_KERNEL].unique())
    out = df[~df[FIELD_KERNEL].isin(left_out)].copy()
    out.attrs["left_out"] = left_out
    return out


def left_out(df: pd.DataFrame) -> list:
    """Transformers left out of a ranked file (_without_conflicts)."""
    return list(df.attrs.get("left_out", []))


@functools.lru_cache(maxsize=1)
def load_ranked(path=RANKED_PATH) -> pd.DataFrame:
    """[year, emission_grouping, transformer_kernel_code, mac, value_musd]: the
    sisepuede_a6 ranked MAC file as it is (static, from sisepuede_a6's own LEP
    run, not the runs of the tool), cheapest transformer first within each
    year and group; empty when the file is missing."""
    path = pathlib.Path(path)
    cols = ["year", FIELD_GROUP, FIELD_KERNEL, "mac", "value_musd"]
    if not path.exists():
        return pd.DataFrame(columns=cols)
    df = _without_conflicts(pd.read_csv(path), ["year", FIELD_GROUP, FIELD_KERNEL])
    df = df.rename(columns={FIELD_MAC: "mac", FIELD_VALUE: "value_musd"})
    df["year"] = df["year"].astype(int)
    out = df.sort_values(["year", FIELD_GROUP, "mac"], kind="stable")[cols].reset_index(drop=True)
    out.attrs["left_out"] = left_out(df)
    return out


FIELD_ALLOCATION = "proportional_a6_excess_allocation"


def ranked_group_macs(path=RANKED_PATH) -> Dict[str, float]:
    """{emission group: MAC (USD/tCO2e)} of the ranked file's groups, from the
    file itself: its transformers' MACs weighted by their share of the group's
    credits (proportional_a6_excess_allocation, the same every year)."""
    if not path.exists():
        return {}
    df = _without_conflicts(pd.read_csv(path), ["year", FIELD_GROUP, FIELD_KERNEL]).drop_duplicates([FIELD_GROUP, FIELD_KERNEL])
    w = df[FIELD_ALLOCATION]
    num = (w * df[FIELD_MAC]).groupby(df[FIELD_GROUP]).sum()
    den = w.groupby(df[FIELD_GROUP]).sum()
    return {str(g): float(num[g] / den[g]) for g in den.index if den[g] > 0}


def load_ranked_aggregate(path=AGGREGATE_PATH) -> pd.DataFrame:
    """[year, emission_grouping, transformer_kernel_code, mac, value_musd]: the
    sisepuede_a6 aggregate ranked file as it is (static, its own LEP run): each
    year's credits split among the transformers by their share of the whole
    economy's abatement beyond the NDC2.0, at their whole-economy MAC, all in
    one group (WHOLE_ECONOMY), the lowest MAC first (stacked at the base, as
    in the ranked charts)."""
    cols = ["year", FIELD_GROUP, FIELD_KERNEL, "mac", "value_musd"]
    if not path.exists():
        return pd.DataFrame(columns=cols)
    df = _without_conflicts(pd.read_csv(path), ["year", FIELD_KERNEL])
    df = df.rename(columns={FIELD_MAC: "mac", FIELD_VALUE: "value_musd"})
    df["year"] = df["year"].astype(int)
    df[FIELD_GROUP] = WHOLE_ECONOMY
    out = df.sort_values(["year", "mac"], kind="stable")[cols].reset_index(drop=True)
    out.attrs["left_out"] = left_out(df)
    return out


def target_years(targets: pd.DataFrame) -> list:
    return sorted(int(y) for y in targets["year"].unique())


def headline_years(years: Iterable[int]) -> list:
    """The target years put forward on the page (tiles, chart labels): the
    five-year milestones (2030, 2035), or the last year when there is none."""
    years = sorted(int(y) for y in years)
    return [y for y in years if y % 5 == 0] or years[-1:]


@functools.lru_cache(maxsize=4)
def _time_periods(model_attributes) -> TimePeriods:
    return TimePeriods(model_attributes)


def credit_estimate(df_output: pd.DataFrame, model_attributes, ref: Optional[Dict[str, pd.DataFrame]] = None) -> pd.DataFrame:
    """[year, emission_grouping, emissions, target, diff, modelled, price, credits_mt, value_musd].

    value_musd is ssp_asix.get_credit_estimate(). The other columns come from
    the same module, so they follow it: emissions, target and diff (as
    ssp_asix defines it) from get_emissions_from_target_years(), and
    credits_mt from get_credit_estimate_from_diff() at a price of 1.
    modelled = False flags groups with no emissions in the run although they
    have a target (information only; it does not change the credits).
    """
    ref = ref or load_reference()
    m = asix()
    tp = _time_periods(model_attributes)
    groupings, prices = ref["groupings"], ref["prices"]
    field, targets = _asix_targets(ref["targets"], model_attributes)
    keys = [tp.field_year, m._FIELD_EMISSION_GROUPING]

    diff = m.get_emissions_from_target_years(df_output, groupings, targets, field, TARGETS_SOURCE, model_attributes, tp)
    value = m.get_credit_estimate(df_output, prices, m.EmissionGroupingTarget(targets, groupings, model_attributes, TARGETS_SOURCE))
    tradeable = m.get_credit_estimate_from_diff(diff, prices.assign(**{m._FIELD_PRICE_CARBON: 1.0}), tp)

    df = (
        diff.rename(columns={"emission_total_co2e": "emissions", field: "target", m._FIELD_EMISSION_DIFF: "diff"})
        .merge(prices.rename(columns={m._FIELD_PRICE_CARBON: "price"})[[tp.field_year, "price"]], on=tp.field_year, how="left")
        .merge(tradeable.rename(columns={m._FIELD_CREDIT_VALUE: "credits_mt"}), on=keys, how="left")
        .merge(value.rename(columns={m._FIELD_CREDIT_VALUE: "value_musd"}), on=keys, how="left")
        .rename(columns={tp.field_year: "year"})
    )
    # a group without a target (NaN) has no credits
    df[["credits_mt", "value_musd"]] = df[["credits_mt", "value_musd"]].fillna(0.0)
    df["modelled"] = (df["emissions"] != 0) | (df["target"].fillna(0) == 0)
    return df[["year", FIELD_GROUP, "emissions", "target", "diff", "modelled", "price", "credits_mt", "value_musd"]]


def _asix_targets(targets: pd.DataFrame, model_attributes):
    """(column, targets): the targets with their column named as ssp_asix
    expects it for TARGETS_SOURCE (get_field_emission_target)."""
    field = asix().get_field_emission_target(TARGETS_SOURCE, model_attributes)
    return field, targets.rename(columns={FIELD_TARGET: field})


def _target_groups(targets: pd.DataFrame) -> list:
    """Emission groups with an NDC target (a group whose target is NaN earns no credits)."""
    return sorted(targets.loc[targets[FIELD_TARGET].notna(), FIELD_GROUP].unique())


def emissions_by_year(df_output: pd.DataFrame, model_attributes, ref: Optional[Dict[str, pd.DataFrame]] = None) -> pd.Series:
    """Emissions (MtCO2e) by year, every year of the run, summed over the
    emission groups that have an NDC target: the emissions the credits compare
    with the targets, summed by ssp_asix.get_emissions_from_target_years()
    (asked for every year, with a dummy target)."""
    ref = ref or load_reference()
    m = asix()
    tp = _time_periods(model_attributes)
    years = sorted(tp.tps_to_years(df_output[[tp.field_time_period]])[tp.field_year].unique())
    field = m.get_field_emission_target(TARGETS_SOURCE, model_attributes)
    every_year = pd.DataFrame(
        [(y, g, 0.0) for y in years for g in _target_groups(ref["targets"])],
        columns=[tp.field_year, FIELD_GROUP, field],
    )
    em = m.get_emissions_from_target_years(df_output, ref["groupings"], every_year, field, TARGETS_SOURCE, model_attributes, tp)
    out = em.groupby(tp.field_year)["emission_total_co2e"].sum()
    out.index = out.index.astype(int)
    return out


def targets_from_run(df_output: pd.DataFrame, model_attributes, ref: Optional[Dict[str, pd.DataFrame]] = None) -> pd.DataFrame:
    """A run's emissions as targets: [year, emission_grouping, target_mt_co2e]
    for the years and groups of the country's targets, as ssp_asix sums them
    (get_emissions_from_target_years()). credit_estimate() of another run with
    these is that run's credits (emission reductions) against this one."""
    ref = ref or load_reference()
    m = asix()
    tp = _time_periods(model_attributes)
    field = m.get_field_emission_target(TARGETS_SOURCE, model_attributes)
    grid = ref["targets"].loc[ref["targets"][FIELD_TARGET].notna(), ["year", FIELD_GROUP]].drop_duplicates()
    grid = grid.rename(columns={"year": tp.field_year}).assign(**{field: 0.0})
    em = m.get_emissions_from_target_years(df_output, ref["groupings"], grid, field, TARGETS_SOURCE, model_attributes, tp)
    # the zero targets it was asked with go first: ssp_asix's column may have our name
    em = em.drop(columns=[field], errors="ignore")
    out = em.rename(columns={tp.field_year: "year", "emission_total_co2e": FIELD_TARGET})[["year", FIELD_GROUP, FIELD_TARGET]]
    out["year"] = out["year"].astype(int)
    return out.reset_index(drop=True)


def price_by_year(prices: pd.DataFrame, years) -> Dict[int, float]:
    """{year: carbon price (USD/tCO2e)} for `years` (NaN when the table has no price)."""
    p = prices.set_index("year")[FIELD_PRICE]
    return {int(y): float(p.get(y, float("nan"))) for y in years}


def with_prices(prices: pd.DataFrame, overrides: Dict[int, float]) -> pd.DataFrame:
    """Copy of the carbon price table with the prices of some years replaced
    (years not in the table are added)."""
    out = prices.copy()
    for year, price in overrides.items():
        if (out["year"] == year).any():
            out.loc[out["year"] == year, FIELD_PRICE] = float(price)
        else:
            out = pd.concat([out, pd.DataFrame({"year": [year], FIELD_PRICE: [float(price)]})], ignore_index=True)
    return out.sort_values("year").reset_index(drop=True)


def not_modelled(est: pd.DataFrame) -> list:
    """Emission groups with a target but no emissions in the run."""
    return sorted(est.loc[~est["modelled"].astype(bool), FIELD_GROUP].unique())


def totals_by_year(est: pd.DataFrame) -> pd.DataFrame:
    """[year, emissions, target, credits_mt, value_musd, price] summed over groups."""
    out = est.groupby("year", as_index=False)[["emissions", "target", "credits_mt", "value_musd"]].sum()
    out["price"] = out["year"].map(est.groupby("year")["price"].first())
    return out


def no_credit_codes(library_items) -> list:
    """The transformations that earn no credits: those of the country's
    `no_credit_pathways` (country.yaml `article6`, strategies of its library
    set, e.g. Morocco's SNBC Baseline and LEDS), else the NDC set (Egypt)."""
    from sisepuede_tool.services import library_service

    strategies = _A6.get("no_credit_pathways")
    if not strategies:
        return [i.code for i in library_items if i.source == library_service.SOURCE_NDC]
    return [c for s in strategies for c in _library_strategy(s)["codes"]]


def reference_strategy_id() -> Optional[int]:
    """Strategy id of the pathway the NDC targets come from (country.yaml
    `article6.reference_pathway`), or None (Egypt: the first visible pathway
    that earns no credits)."""
    code = _A6.get("reference_pathway")
    return int(_library_strategy(code)["strategy_id"]) if code else None


def compare_default() -> Dict[str, Optional[int]]:
    """The two pathways the pathways chart compares at first (country.yaml
    `article6.compare`: {pathway, reference}, strategy codes of the library set,
    BASE for business as usual), as {"pathway": id, "reference": id}; None
    where the country sets none (the page then picks its own)."""
    out = {}
    for role in ("pathway", "reference"):
        code = (_A6.get("compare") or {}).get(role)
        if not code:
            out[role] = None
        elif code == "BASE":
            out[role] = 0
        else:
            try:
                out[role] = int(_library_strategy(code)["strategy_id"])
            except (KeyError, ValueError):
                out[role] = None  # a code the library doesn't have (yet)
    return out


def _library_strategy(code: str) -> dict:
    """The strategy `code` of the country's ready-made pathways' library sets
    (the first that has it: Morocco's ssp_v2, then its own cdpm); KeyError if none."""
    from sisepuede_tool.services import library_service

    sources = list(dict.fromkeys(p["library"] for p in config.COUNTRY.pathways if p.get("strategy")))
    for source in sources:
        try:
            return library_service.library_strategy(source, code)
        except KeyError:
            continue
    raise KeyError(f"{code!r} is in none of the library sets {sources}")


def earns_credits(codes: Iterable[str], ndc_codes: Iterable[str]) -> bool:
    """Whether a pathway can earn Article 6 credits: the NDC targets are the
    NDC pathway's own emissions, so only action beyond the NDC counts. A pathway
    with no transformations (business as usual) or with NDC transformations
    only is the reference, not a source of credits."""
    codes = set(codes)
    return bool(codes - set(ndc_codes))


def group_colors(groupings: pd.DataFrame, subsector_colors: Dict[str, str]) -> Dict[str, str]:
    """{emission group: colour} from the subsector of the group's first field
    (e.g. emission_co2e_subsector_total_trns -> trns)."""
    out = {}
    for g in groupings.itertuples(index=False):
        first = str(getattr(g, FIELD_SSP_FIELDS)).split(DELIM_SSP_FIELDS)[0]
        abv = first.rsplit("_", 1)[-1]
        if abv in subsector_colors:
            out[str(getattr(g, FIELD_GROUP))] = subsector_colors[abv]
    return out
