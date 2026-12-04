"""Results pages' services: emissions grouping, driver cards, C&B summary, downloads.

The module fixture runs business as usual and the shipped NDC pathway on the
Egypt baseline (without the electricity model, to keep it quick), then
computes costs & benefits on them.
"""

import io
import pathlib

import pandas as pd
import pytest

from sisepuede_tool import config, countries
from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool.services import (
    catalog_service,
    cb_summary_service,
    cost_benefit_service,
    emissions_service,
    input_service,
    library_service,
    output_service,
    pathway_service,
    persistence_service,
    results_groups_service,
    run_service,
    strategy_service,
    transformation_service,
)

EGYPT_CSV = config.EXAMPLE_INPUT_PATH  # the active country\'s example baseline


@pytest.fixture(scope="module")
def model_attributes():
    return catalog_service.build_model_attributes()


@pytest.fixture(scope="module")
def field_catalog(model_attributes):
    return output_service.build_field_catalog(model_attributes)


@pytest.fixture(scope="module")
def egypt_runs(model_attributes):
    v = input_service.validate_baseline(input_service.load_csv(EGYPT_CSV), model_attributes)
    assert v.ok, v.error
    tk = catalog_service.build_transformers_catalog(v.df)
    tx = transformation_service.create_transformations_collection(tk)
    items = library_service.add_library_to_collection(tx, tk)
    pathways = {0: StrategyEntry(strategy=strategy_service.build_baseline_strategy(tx), transformation_codes=[tx.code_baseline])}
    pathways = pathway_service.add_country_pathways(pathways, tx, items)
    ndc_id = next(s for s in pathways if s != 0)  # the country's first ready-made pathway (Egypt: NDC2.0)
    models = run_service.build_models(model_attributes)
    results = {}
    for sid in (0, ndc_id):
        r = run_service.run_combination(models, pathways[sid].strategy, v.df, v.region, False, sid, "egypt")
        assert r.ok, r.error
        results[sid] = r
    return {"results": results, "ndc_id": ndc_id, "pathways": pathways, "tx": tx}


@pytest.fixture(scope="module")
def cb_long(egypt_runs, model_attributes):
    cbw = cost_benefit_service.build_cb_wrapper(model_attributes, config.CB_CONFIG_XLSX_PATH)
    rr = {(sid, "egypt"): r for sid, r in egypt_runs["results"].items()}
    wide = cost_benefit_service.build_wide_results(rr, "egypt", sorted(egypt_runs["results"]), model_attributes)
    df_cb, df_attr = cost_benefit_service.calculate_cost_benefit(cbw, wide, egypt_runs["pathways"], "BASE")
    return cb_summary_service.to_long(df_cb, df_attr, config.CB_CONFIG_XLSX_PATH)


# emissions


def test_emission_detail_adds_up_to_subsector_totals(egypt_runs):
    for r in egypt_runs["results"].values():
        totals = emissions_service.by_subsector(r.df_output).groupby(["year", "subsector_abv"])["value"].sum()
        detail = emissions_service.detail(r.df_output).groupby(["year", "subsector_abv"])["value"].sum()
        gap = (totals - detail.reindex(totals.index).fillna(0.0)).abs()
        assert gap.max() < 1e-4, gap[gap >= 1e-4].head()


def test_subsector_totals_match_the_model_except_ippu_hfc_double_count(egypt_runs):
    """by_subsector sums the model's total-emission fields. That equals the model's
    emission_co2e_subsector_total_<abv> everywhere except IPPU, whose model total
    also adds the emission_co2e_hfcs_ippu_*, _pfcs_ippu_* and _other_fcs_ippu_* aggregates
    (the F-gases counted twice; Egypt has only HFCs, Morocco all three)."""
    for r in egypt_runs["results"].values():
        df = r.df_output
        ours = emissions_service.by_subsector(df).pivot_table(index="year", columns="subsector_abv", values="value")
        for abv in ours.columns:
            model = df[f"emission_co2e_subsector_total_{abv}"].to_numpy()
            if abv == "ippu":
                model = model - df[[c for c in df.columns if c.startswith(("emission_co2e_hfcs_ippu_", "emission_co2e_pfcs_ippu_", "emission_co2e_other_fcs_ippu_"))]].sum(axis=1).to_numpy()
            assert abs(ours[abv].to_numpy() - model).max() < 1e-4, abv


def test_every_emission_field_has_a_detail_group(egypt_runs):
    r = egypt_runs["results"][0]
    cls = emissions_service.classify_fields(r.df_output.columns)
    assert not cls.empty
    assert (cls["detail"] == "Other").sum() == 0, cls[cls["detail"] == "Other"]["field"].tolist()[:5]
    assert set(cls["gas_group"]) <= set(emissions_service.GAS_GROUPS)


def test_kpis_compare_with_bau():
    bau = pd.Series({2030: 100.0, 2050: 200.0, 2025: 90.0})
    ndc = pd.Series({2030: 80.0, 2050: 100.0, 2025: 90.0})
    rows = {k["key"]: k for k in emissions_service.kpis({"BAU": bau, "NDC": ndc}, "BAU")}
    assert rows["NDC"]["pct_2030"] == pytest.approx(-20.0)
    assert rows["NDC"]["pct_2050"] == pytest.approx(-50.0)
    assert rows["NDC"]["avoided_cum"] == pytest.approx(120.0)
    assert rows["BAU"]["pct_2050"] is None


# driver cards


def _all_cards():
    groups = results_groups_service.load_groups()
    return groups["context"] + [c for a in groups["areas"] for c in a["cards"]]


def test_every_card_variable_exists(field_catalog):
    known = set(field_catalog["variable"])
    for card in _all_cards():
        assert card["view"] in results_groups_service.VIEWS, card["key"]
        missing = [v for v in card["variables"] if v not in known]
        assert not missing, (card["key"], missing)
        assert not results_groups_service.card_fields(card, field_catalog).empty, card["key"]


def test_every_card_has_data_in_an_egypt_run(egypt_runs, field_catalog):
    r = egypt_runs["results"][egypt_runs["ndc_id"]]
    for card in _all_cards():
        f = results_groups_service.card_frame(card, field_catalog, r)
        if card.get("needs_electricity_model"):
            # the fixture runs without NemoMod
            assert f.empty, card["key"]
            continue
        assert not f.empty, card["key"]
        assert f["year"].min() == 2015 and f["year"].max() == (countries.active().last_year or 2050)


def test_every_emitting_subsector_has_an_area():
    groups = results_groups_service.load_groups()
    for abv in ["entc", "trns", "inen", "scoe", "fgtv", "ippu", "agrc", "lvst", "lsmm", "soil", "lndu", "frst", "waso", "trww"]:
        assert results_groups_service.area_for_subsector(groups, abv) is not None, abv


def test_custom_card_from_any_variable(egypt_runs, field_catalog):
    card = results_groups_service.custom_card("Crop Yield", field_catalog)
    assert card["source"] == "output" and card["view"] == "stacked"
    f = results_groups_service.card_frame(card, field_catalog, egypt_runs["results"][0])
    assert f["series"].nunique() > 1


def test_series_names_are_readable():
    assert results_groups_service.category_name("pp_solar") == "Solar"
    assert results_groups_service.category_name("fuel_natural_gas") == "Natural gas"
    assert results_groups_service.category_name(None) == "Total"


# costs & benefits


def test_every_cb_type_in_the_config_has_a_category():
    names = []
    for sheet in ("tx_table", "cost_factors"):
        names += pd.read_excel(config.CB_CONFIG_XLSX_PATH, sheet_name=sheet)["output_variable_name"].dropna().tolist()
    cb_types = {n.split(":")[2] for n in names if n.startswith("cb:") and n.count(":") >= 2}
    assert cb_types
    assert not [t for t in cb_types if t not in cb_summary_service.CATEGORIES]


def test_npv_by_hand():
    long = pd.DataFrame(
        {
            "strategy_id": [1] * 4,
            "year": [2025, 2026, 2025, 2026],
            "variable": ["a", "a", "b", "b"],
            "category": ["Fuel costs & savings"] * 2 + ["Technology capex & opex"] * 2,
            "value_busd": [10.0, 10.0, -15.0, 0.0],
        }
    )
    s = cb_summary_service.npv_summary(long, 1, 10.0)
    assert s["benefits"] == pytest.approx(10 + 10 / 1.1)
    assert s["costs"] == pytest.approx(15.0)
    assert s["net"] == pytest.approx(10 + 10 / 1.1 - 15)
    assert s["bcr"] == pytest.approx((10 + 10 / 1.1) / 15)
    assert s["net_positive_year"] == 2026
    assert s["by_group"]["Technology capex & opex"] == pytest.approx(-15.0)


def test_every_cb_type_has_a_cb_sector(cb_long):
    """The Tableau workbook's CB sectors cover every cb_type the C&B config
    produces except gas_recovery_savings (its "Other", as in the workbook)."""
    other = set(cb_long.loc[cb_long["cb_sector"] == cb_summary_service.OTHER, "cb_type"])
    assert other <= {"gas_recovery_savings"}


def test_cb_long_has_categories_and_names(cb_long, egypt_runs):
    assert set(cb_long["strategy_id"]) == {egypt_runs["ndc_id"]}
    assert (cb_long["category"] != cb_summary_service.OTHER).all()
    assert (cb_long["display_name"] != cb_long["variable"]).mean() > 0.5
    wide = cb_summary_service.by_group(cb_long, egypt_runs["ndc_id"])
    assert wide.index.min() == cb_summary_service.START_YEAR


# downloads





def test_item_names_are_unique_and_readable(cb_long):
    names = cb_long.groupby("display_name")["variable"].nunique()
    # a name may cover the same item under two sectors, never a whole family
    assert names.max() <= 2
    assert not cb_long["display_name"].str.contains("bio fuel_biogas").any()
    assert not cb_long["display_name"].str.startswith("cb_").any()


def test_items_npv_adds_up_to_net(cb_long, egypt_runs):
    sid = egypt_runs["ndc_id"]
    items = cb_summary_service.items_npv(cb_long, sid, 5)
    # abs 1e-5 billion USD: Morocco's first pathway (SNBC Baseline) only changes electricity, ~0 without NemoMod
    assert items["pv"].sum() == pytest.approx(cb_summary_service.npv_summary(cb_long, sid, 5)["net"], abs=1e-5)


def test_not_discounted_is_the_plain_sum(cb_long, egypt_runs):
    sid = egypt_runs["ndc_id"]
    y = cb_long["year"]
    plain = cb_long[(cb_long["strategy_id"] == sid) & (y >= cb_summary_service.START_YEAR) & (y <= cb_summary_service.END_YEAR)]["value_busd"].sum()
    assert cb_summary_service.DEFAULT_RATE == 0
    assert cb_summary_service.npv_summary(cb_long, sid, 0)["net"] == pytest.approx(plain)


def test_split_cards_for_subsector():
    cards = [{"key": "a", "subsectors": ["ippu"]}, {"key": "b", "subsectors": ["inen"]}, {"key": "c"}]
    primary, others = results_groups_service.split_cards_for_subsector(cards, "inen")
    assert [c["key"] for c in primary] == ["b", "c"]
    assert [c["key"] for c in others] == ["a"]
    assert results_groups_service.split_cards_for_subsector(cards, None) == (cards, [])
    # nothing tagged for the subsector: every card counts
    tagged = cards[:2]
    assert results_groups_service.split_cards_for_subsector(tagged, "ccsq") == (tagged, [])


def test_shipped_card_subsectors_belong_to_their_area():
    groups = results_groups_service.load_groups()
    for area in groups["areas"]:
        for card in area["cards"]:
            assert set(card.get("subsectors") or []) <= set(area["subsectors"]), card["key"]


def test_largest_changes():
    def frame(values):
        return pd.DataFrame(
            [{"year": 2050, "subsector_abv": k, "value": v} for k, v in values.items()]
        )

    bau = frame({"entc": 100.0, "trns": 50.0, "waso": 10.0, "agrc": 5.0})
    frames = {"A": frame({"entc": 60.0, "trns": 45.0, "waso": 10.0, "agrc": 5.0}), "B": frame({"entc": 90.0, "trns": 30.0, "waso": 12.0, "agrc": 5.0})}
    top = emissions_service.largest_changes(frames, bau, n=3)
    assert top == [("entc", -40.0), ("trns", -20.0), ("waso", 2.0)]
    assert emissions_service.largest_changes(frames, bau, subsectors=["trns", "agrc"]) == [("trns", -20.0)]


def test_subsector_totals_by_gas_add_up(egypt_runs):
    r = next(iter(egypt_runs["results"].values()))
    total = emissions_service.by_subsector_for_gas(r.df_output).groupby(["year", "subsector_abv"])["value"].sum()
    parts = sum(
        emissions_service.by_subsector_for_gas(r.df_output, gas).groupby(["year", "subsector_abv"])["value"].sum()
        .reindex(total.index, fill_value=0.0)
        for gas in ("CO2", "CH4", "N2O", "F-gases")
    )
    pd.testing.assert_series_equal(parts, total, check_names=False, atol=1e-6)


# Tableau download (same columns as ssp_egypt tableau/data/tool_pathways)


@pytest.fixture(scope="module")
def tableau_tables(egypt_runs, model_attributes):
    from sisepuede_tool.services import tableau_export_service as tes

    sids = sorted(egypt_runs["results"])
    rr = {(sid, "egypt"): r for sid, r in egypt_runs["results"].items()}
    wide = cost_benefit_service.build_wide_results(rr, "egypt", sids, model_attributes)
    pathways = egypt_runs["pathways"]
    attr = tes.strategy_table(pathways, sids)
    cbw = cost_benefit_service.build_cb_wrapper(model_attributes, config.CB_CONFIG_XLSX_PATH)
    df_cb, _, cb_data = cost_benefit_service.calculate_cost_benefit_detail(cbw, wide, pathways, "BASE")
    return {
        "emissions": tes.emissions_table(wide, attr),
        "drivers": tes.drivers_table(wide, attr),
        "cb": tes.recode_cb(cb_data, attr),
        "df_cb": df_cb,
        "levers": tes.levers_table(sids, pathways, egypt_runs["tx"], model_attributes),
        "wide": wide,
    }


def test_tableau_columns(tableau_tables, egypt_runs):
    from sisepuede_tool.services import tableau_export_service as tes

    assert list(tableau_tables["emissions"].columns) == [
        "strategy_id", "primary_id", "design_id", "future_id", "strategy", "ID", "sector", "subsector",
        "subsector_detail", "category", "variable", "model_variable", "category_value", "gas", "Gas", "gas_group",
        "gas_name", "Year", "value", "Code", "Country", "source", "value_original", "Contry", "value_hp",
    ]
    assert list(tableau_tables["drivers"].columns) == tes.DRIVERS_COLUMNS
    assert list(tableau_tables["cb"].columns) == [
        "strategy_code", "future_id", "region", "time_period", "difference_variable", "variable_value_baseline",
        "variable_value_pathway", "difference_value", "variable", "value", "name", "sector", "cb_type", "item_1",
        "item_2", "Year", "strategy_id", "primary_id", "strategy", "ids", "gdp_mmm_usd", "flow_type",
    ]
    levers = tableau_tables["levers"]
    assert list(levers.columns[:7]) == [
        "sector", "subsector", "transformer_code", "transformer_name", "transformer_description", "transformer_unit",
        "maximum_magnitude",
    ]
    assert list(levers.columns[-6:]) == [
        "transformation_code", "transformation_description_long", "transformation_name_stakeholder",
        "Sector..output.", "Subsector..output.", "Example.government.policies",
    ]
    assert len(levers) > 0
    sid = egypt_runs["ndc_id"]
    code = tes.tableau_code(sid, egypt_runs["pathways"][sid].strategy.name)  # Egypt: PFLO:NDC2_0, Morocco: PFLO:BAU
    assert "strategy_" + code.replace(":", "_") in levers.columns
    assert set(tableau_tables["cb"]["strategy_code"]) == {code}
    assert "Strategy TX:BASE" in set(tableau_tables["emissions"]["strategy"])


def test_tableau_model_only_and_matches_the_run(tableau_tables):
    e, drv = tableau_tables["emissions"], tableau_tables["drivers"]
    assert set(e["source"]) == {"SISEPUEDE"} and "Historical" not in set(e["strategy"])
    assert e["value"].equals(e["value_original"])
    assert set(drv["Data_Type"]) == {"sisepuede simulation"}
    assert e["Year"].min() == 2015 and drv["Year"].min() == 2015

    # emissions add up to the model's subsector totals, less the IPPU F-gas
    # groups (hfcs = the sum of the named HFCs...), which sisepuede's IPPU total
    # counts twice
    wide = tableau_tables["wide"]
    totals = [c for c in wide.columns if c.startswith("emission_co2e_subsector_total_")]
    groups = [c for c in wide.columns if c.startswith(("emission_co2e_hfcs_", "emission_co2e_pfcs_", "emission_co2e_other_fcs_"))]
    by_run = wide.assign(Year=wide["time_period"] + 2015).groupby(["strategy_id", "Year"])
    want = by_run[totals].sum().sum(axis=1) - by_run[groups].sum().sum(axis=1)
    got = e.groupby(["strategy_id", "Year"])["value"].sum()
    assert (want - got.reindex(want.index)).abs().max() < 1e-6


def test_tableau_emissions_match_the_tool(tableau_tables, egypt_runs):
    """The Tableau download's emissions are the tool's chart's, by pathway, year
    and subsector: no biogenic CO2, no field counted twice."""
    from sisepuede_tool.services import tableau_export_service as tes

    e = tableau_tables["emissions"]
    sub = e["variable"].map(lambda v: tes.EMISSION_FIELD_RE.match(v).group("sub"))
    got = e.assign(subsector_abv=sub).groupby(["strategy_id", "Year", "subsector_abv"])["value"].sum()
    want = pd.concat(
        {sid: emissions_service.by_subsector(r.df_output).groupby(["year", "subsector_abv"])["value"].sum()
         for sid, r in egypt_runs["results"].items()},
        names=["strategy_id", "Year", "subsector_abv"],
    )
    diff = want.sub(got, fill_value=0.0).abs()
    assert diff.max() < 1e-6, diff[diff >= 1e-6].head(10)


def test_tableau_leaves_out_biogenic_co2_and_fgas_groups():
    """Biomass burnt in power plants and forest-fire CO2 are biogenic, as the
    _bmass_ fields; an F-gas group restates the named gases. The model's
    totals and the tool leave them out, and so does the Tableau download (with
    no NemoMod in the tests, the run fixtures have no power-plant emissions)."""
    from sisepuede_tool.services import tableau_export_service as tes

    values = {
        "emission_co2e_co2_entc_generation_pp_coal": 10.0,
        "emission_co2e_co2_entc_generation_pp_biomass": 2.0,  # biogenic
        "emission_co2e_ch4_entc_generation_pp_biomass": 0.1,
        "emission_co2e_co2_scoe_bmass_residential": 3.0,  # biogenic
        "emission_co2e_co2_frst_forest_fires": 0.01,  # biogenic
        "emission_co2e_ch4_frst_methane_primary": 0.02,
        "emission_co2e_ch2f2_ippu_product_use_product_use_ods_refrigeration": 0.5,
        "emission_co2e_hfcs_ippu_product_use_product_use_ods_refrigeration": 0.5,  # = the named HFCs
        # sisepuede's totals: no biogenic CO2, the HFC group counted twice
        "emission_co2e_subsector_total_entc": 10.1,
        "emission_co2e_subsector_total_frst": 0.02,
        "emission_co2e_subsector_total_ippu": 1.0,
    }
    wide = pd.DataFrame([{"region": "morocco", "strategy_id": 0, "time_period": 0, **values}])
    attr = pd.DataFrame([{"strategy_id": 0, "strategy_code": "BASE", "strategy": tes.BASE_NAME}])
    e = tes.emissions_table(wide, attr)
    assert sorted(e["variable"]) == sorted([
        "emission_co2e_co2_entc_generation_pp_coal", "emission_co2e_ch4_entc_generation_pp_biomass",
        "emission_co2e_ch4_frst_methane_primary", "emission_co2e_ch2f2_ippu_product_use_product_use_ods_refrigeration",
    ])
    assert e["value"].sum() == pytest.approx(10.62)
    assert emissions_service.by_subsector(wide)["value"].sum() == pytest.approx(10.62)

    # calibrated to 2015: every pathway equals BAU there (up to sisepuede's AFOLU
    # forest carbon, which moves slightly with the runs before it in a process:
    # ~1e-6 Mt on Egypt, ~6e-6 on Morocco)
    at = e[e["Year"] == 2015].groupby("strategy_id")["value"].sum()
    assert (at - at.loc[0]).abs().max() < 1e-4


def test_tableau_cb_matches_wrapper(tableau_tables):
    df_cb = tableau_tables["df_cb"]
    fields = [c for c in df_cb.columns if c not in ("strategy_id", "time_period")]
    wrapper = df_cb.set_index(["strategy_id", "time_period"])[fields].sum(axis=1)
    ours = tableau_tables["cb"].groupby(["strategy_id", "time_period"])["value"].sum()
    assert (wrapper - ours.reindex(wrapper.index).fillna(0.0)).abs().max() < 1e-6


def test_totals_follow_the_years_shown():
    """The totals (C&B, avoided emissions) and the boxes' years follow the results
    bar's year slider: Morocco's model runs to 2070, so by default 2030 / 2070 and
    2025-2070; Egypt's 2030 / 2050 and 2025-2050. Totals never start before 2025."""
    from sisepuede_tool.ui.components import results_bar

    long = pd.DataFrame({"strategy_id": 1, "year": [2024, 2025, 2050, 2051, 2070], "value_busd": [1.0, 2.0, 3.0, 100.0, 100.0],
                         "cb_type": "fuel_cost", "category": "Fuel costs & savings", "cb_sector": "x", "variable": "v",
                         "display_name": "v"})
    assert cb_summary_service.npv_summary(long, 1, 0)["net"] == pytest.approx(5.0)  # default 2025-2050
    assert cb_summary_service.total_years(2015, 2070) == (2025, 2070)
    assert cb_summary_service.total_years(2030, 2060) == (2030, 2060)
    assert cb_summary_service.total_years(2015, 2020) is None
    assert cb_summary_service.npv_summary(long, 1, 0, years=(2025, 2070))["net"] == pytest.approx(205.0)
    assert cb_summary_service.by_cb_type(long, 1, years=(2051, 2070))["value"].sum() == pytest.approx(200.0)
    assert set(cb_summary_service.by_group(long, 1, years=(2025, 2070)).index) == {2025, 2050, 2051, 2070}

    s = pd.Series({2025: 1.0, 2050: 1.0, 2060: 1.0}); bau = pd.Series({2025: 2.0, 2050: 2.0, 2060: 2.0})
    rows = {k["key"]: k for k in emissions_service.kpis({"BAU": bau, "P": s}, "BAU")}
    assert rows["P"]["avoided_cum"] == pytest.approx(2.0)
    rows = {k["key"]: k for k in emissions_service.kpis({"BAU": bau, "P": s}, "BAU", years=(2030, 2060), cum_to=2070)}
    assert rows["P"]["avoided_cum"] == pytest.approx(3.0) and rows["P"]["net_2060"] == 1.0

    assert results_bar.box_years(2015, 2070) == (2030, 2070)
    assert results_bar.box_years(2015, 2050) == (2030, 2050)
    assert results_bar.box_years(2035, 2060) == (2035, 2060)
    assert results_bar.box_years(2015, 2030) == (2015, 2030)
    assert results_bar.box_years(2040, 2040) == (2040,)


def test_panel_titles_are_two_lines_and_ticks_end_on_the_last_year():
    """Morocco (French, 3 panels): one-line titles ran into each other; the name
    now goes in bold, its figures on a smaller second line, at any width."""
    from sisepuede_tool.ui.components import result_charts as rc

    assert rc.panel_title("LEDS", "46.5 Mt en 2070") == "<b>LEDS</b><br>46.5 Mt en 2070"
    assert rc.panel_title("BASE") == "<b>BASE</b>"
    f = pd.DataFrame({"year": [2015, 2070], "series": "a", "value": 1.0})
    fig = rc.stacked_panels({rc.panel_title(n, f"{k} Mt"): f for k, n in enumerate("ABC")}, {}, ["a"], "Mt", years=(2015, 2070))
    texts = [a.text for a in fig.layout.annotations]
    # one-line labels only (a two-line label was cut off in Safari): the figures
    # as the subplot titles, each name right above its panel's figures
    assert not any("<br>" in t for t in texts)
    assert texts[:3] == ["0 Mt", "1 Mt", "2 Mt"] and texts[-3:] == ["<b>A</b>", "<b>B</b>", "<b>C</b>"]
    figures, names = fig.layout.annotations[:3], fig.layout.annotations[-3:]
    assert all(n.x == f_.x and n.y == f_.y and n.yshift > 0 for n, f_ in zip(names, figures))
    assert figures[0].font.size < names[0].font.size and fig.layout.margin.t == 50
    # every other tick, still ending on 2070 (2065 and 2070 ran together)
    assert list(fig.layout.xaxis.tickvals) == [2015, 2025, 2035, 2045, 2055, 2070]


def test_largest_items_have_unique_names_for_the_chart():
    """Morocco: the same item name under two sectors broke the 'Largest items' chart
    ("cannot reindex on an axis with duplicate labels") with two pathways shown."""
    from sisepuede_tool.ui.components import result_charts as rc

    long = pd.DataFrame({
        "strategy_id": [1, 1, 2, 2], "year": 2030, "variable": ["a", "b", "a", "b"],
        "display_name": ["Fuel savings", "Fuel savings", "Fuel savings", "Fuel savings"],
        "category": "Fuel costs & savings", "sector_label": ["Energy", "Transport", "Energy", "Transport"],
        "value_busd": [1.0, 2.0, 3.0, 4.0], "cb_type": "fuel_cost", "cb_sector": "x",
    })
    items = pd.concat([cb_summary_service.items_npv(long, sid, 0).assign(pathway=p) for sid, p in ((1, "A"), (2, "B"))])
    assert set(items["display_name"]) == {"Fuel savings (Energy)", "Fuel savings (Transport)"}
    fig = rc.item_bars_by_pathway(items, {"A": "#000000", "B": "#111111"}, "bn USD")
    assert len(fig.data) == 2


def test_stacked_panels_sign_by_year_and_legend_from_any_panel():
    """Morocco: Forest is a sink in some years and a source in others (BAU), so
    its sign is not assumed: each year stacks on its own side of zero and the
    areas add up to the net line, the signed sum of the subsectors. Carbon
    capture, only in LEDS (the last panel), is in the legend all the same."""
    from sisepuede_tool.ui.components import result_charts as rc

    years = [2025, 2026, 2027]
    bau = pd.DataFrame({"year": years * 2, "series": ["Energy"] * 3 + ["Forest"] * 3, "value": [10, 10, 10, -2, 1, 3]})
    leds = pd.concat([bau, pd.DataFrame({"year": years, "series": "Carbon capture", "value": [0, -1, -2]})])
    frames = {"BAU": bau, "LEDS": leds}
    net = {k: f.groupby("year")["value"].sum() for k, f in frames.items()}
    assert list(net["BAU"]) == [8, 11, 13]
    fig = rc.stacked_panels(frames, {}, ["Energy", "Forest", "Carbon capture"], "Mt", net=net)
    for ax, title in (("x", "BAU"), ("x2", "LEDS")):
        traces = [t for t in fig.data if t.xaxis == ax]
        stacks = sum(pd.Series(t.y, index=t.x) for t in traces if t.stackgroup)
        assert (stacks - net[title]).abs().max() < 1e-9
    forest = [t for t in fig.data if t.xaxis == "x" and t.legendgroup == "Forest"]
    assert [(t.stackgroup, list(t.y)) for t in forest] == [("pos", [0, 1, 3]), ("neg", [-2, 0, 0])]
    assert list(forest[0].customdata) == [-2, 1, 3] and forest[1].hoverinfo == "skip"
    assert [t.legendgroup for t in fig.data if t.showlegend] == ["Energy", "Forest", "net_total", "Carbon capture"]


# SISEPUEDE outputs download (services/ssp_output_service.py)


def test_ssp_output_folder(egypt_runs, model_attributes):
    """The runs in sisepuede's run-output format: primary ids of the product
    design x strategy x future, outputs then inputs by primary_id and time period."""
    import datetime
    import zipfile

    from sisepuede_tool.services import ssp_output_service as sos

    rr = {(sid, "egypt"): r for sid, r in egypt_runs["results"].items()}
    sids = sorted(egypt_runs["results"])
    at = datetime.datetime(2026, 6, 2, 13, 16, 28, 849519)
    tables = sos.tables(rr, "egypt", sids, egypt_runs["pathways"], egypt_runs["tx"], model_attributes, "egypt", at=at)
    folder = "sisepuede_results_sisepuede_run_2026-06-02T13;16;28.849519"
    assert sos.folder_name(at) == folder
    assert list(tables) == ["ATTRIBUTE_PRIMARY.csv", "ATTRIBUTE_STRATEGY.csv", f"{folder}_WIDE_INPUTS_OUTPUTS.csv",
                            "tableau_levers_table.csv"]

    strat = tables["ATTRIBUTE_STRATEGY.csv"]
    assert list(strat.columns) == sos.COLUMNS_STRATEGY
    assert set(sids) <= set(strat["strategy_id"])
    assert strat.set_index("strategy_id")["baseline_strategy_id"].to_dict()[0] == 1
    assert strat["baseline_strategy_id"].sum() == 1

    primary = tables["ATTRIBUTE_PRIMARY.csv"]
    assert list(primary.columns) == sos.COLUMNS_PRIMARY
    assert sorted(primary["strategy_id"]) == sids
    assert (primary[["design_id", "future_id"]] == 0).all().all()
    # sisepuede: the strategy's position in ATTRIBUTE_STRATEGY times the 1001 futures
    order = sorted(strat["strategy_id"])
    for _, row in primary.iterrows():
        assert row["primary_id"] == order.index(row["strategy_id"]) * sos._n_futures()

    wide = tables[f"{folder}_WIDE_INPUTS_OUTPUTS.csv"]
    assert list(wide.columns[:3]) == sos.INDEX and "year" not in wide.columns
    n_periods = len(egypt_runs["results"][0].df_output)
    assert len(wide) == len(sids) * n_periods
    assert set(wide["primary_id"]) == set(primary["primary_id"])
    ndc = wide[wide["primary_id"] == primary.set_index("strategy_id").loc[egypt_runs["ndc_id"], "primary_id"]]
    out = egypt_runs["results"][egypt_runs["ndc_id"]].df_output
    field = "emission_co2e_subsector_total_trns"
    assert ndc[field].tolist() == out[field].tolist()  # outputs as the model gave them
    inp = egypt_runs["results"][egypt_runs["ndc_id"]].df_input
    field_in = next(c for c in inp.columns if c.startswith("frac_") and c not in out.columns)
    assert ndc[field_in].tolist() == inp[field_in].tolist()  # the pathway's inputs
    assert wide.columns.get_loc(field) < wide.columns.get_loc(field_in)  # outputs first

    levers = tables["tableau_levers_table.csv"]
    assert "transformer_code" in levers.columns and any(c.startswith("strategy_") for c in levers.columns)

    with zipfile.ZipFile(io.BytesIO(sos.to_zip(tables, at))) as z:
        assert sorted(z.namelist()) == sorted(f"{folder}/{name}" for name in tables)
    # without a run time: one "now" names both the WIDE file and the folder
    now = sos.tables(rr, "egypt", sids, egypt_runs["pathways"], egypt_runs["tx"], model_attributes, "egypt")
    with zipfile.ZipFile(io.BytesIO(sos.to_zip(now))) as z:
        folders = {n.split("/")[0] for n in z.namelist()}
        assert len(folders) == 1 and f"{folders.pop()}{sos.WIDE_SUFFIX}" in now


# ssp_indonesia 2026-12-04: positive electricity technical costs kept as savings
# (cb_keep_entc_savings) and the IPCC emissions table (tableau_emissions: ipcc)


@pytest.fixture(scope="module")
def cb_shifted(egypt_runs, model_attributes):
    """costs_benefits_ssp's rows after cb_shift_costs, plus one positive
    electricity capex row (avoided investment) for each pathway and year."""
    sids = sorted(egypt_runs["results"])
    rr = {(sid, "egypt"): r for sid, r in egypt_runs["results"].items()}
    wide = cost_benefit_service.build_wide_results(rr, "egypt", sids, model_attributes)
    cbw = cost_benefit_service.build_cb_wrapper(model_attributes, config.CB_CONFIG_XLSX_PATH)
    attr_strat = persistence_service.strategies_to_dataframe(egypt_runs["pathways"]).drop(columns=["base_year"])
    attr_prim = cbw._update_cb_components(wide, attr_strat, code_strat_base="BASE")
    sid_map, pid_map = cbw._build_strategy_maps(attr_prim, attr_strat)
    o = cbw.cb_obj
    df = pd.concat([o.compute_system_cost_for_all_strategies(verbose=False), o.compute_technical_cost_for_all_strategies(verbose=False)], ignore_index=True)
    df = o.cb_shift_costs(o.cb_process_interactions(df))
    extra = df.drop_duplicates(["strategy_code", "time_period"]).copy()
    extra["variable"] = "cb:entc:technical_cost:capex:coal"
    extra["value"] = 2e9
    return {"df": pd.concat([df, extra], ignore_index=True), "plain": df, "sid": sid_map, "pid": pid_map, "cbw": cbw, "wide": wide}


def test_reshape_keeps_electricity_savings_only_when_asked(cb_shifted):
    c = cb_shifted
    # without them, the tool's reshape is the wrapper's
    ours, ours_attr = cost_benefit_service.reshape(c["cbw"], c["plain"], c["sid"], c["pid"], keep_entc_savings=True)
    theirs, theirs_attr = c["cbw"]._reshape(c["plain"].copy(), c["sid"], c["pid"])
    pd.testing.assert_frame_equal(ours, theirs, check_like=True)
    pd.testing.assert_frame_equal(ours_attr, theirs_attr)
    # the positive capex row: dropped as a wrong sign, or kept as a saving
    dropped, _ = cost_benefit_service.reshape(c["cbw"], c["df"], c["sid"], c["pid"], keep_entc_savings=False)
    kept, attr = cost_benefit_service.reshape(c["cbw"], c["df"], c["sid"], c["pid"], keep_entc_savings=True)
    assert "cb_entc_technical_cost_capex_coal" not in dropped.columns
    assert (kept["cb_entc_technical_cost_capex_coal"] == 2.0).all()
    assert "cb_entc_technical_cost_capex_coal" in set(attr["variable"])


def test_cb_table_flow_type_when_keeping_savings(cb_shifted):
    from sisepuede_tool.services import tableau_export_service as tes

    c = cb_shifted
    kept = tes.cb_table(c["df"], c["wide"], c["sid"], c["pid"], keep_entc_savings=True)
    dropped = tes.cb_table(c["df"], c["wide"], c["sid"], c["pid"], keep_entc_savings=False)
    capex = kept["variable"] == "cb:entc:technical_cost:capex:coal"
    assert capex.any() and (kept.loc[capex, "flow_type"] == "Saving").all()
    assert set(kept["flow_type"]) <= {"Cost", "Saving"}
    assert (kept.loc[kept["value"] < 0, "flow_type"] == "Cost").all()
    assert list(kept.columns[-1:]) == ["flow_type"] and "flow_type" not in dropped.columns
    assert not (dropped["variable"] == "cb:entc:technical_cost:capex:coal").any()


def test_ipcc_emissions_table_adds_up_to_subsector_totals(tableau_tables):
    from sisepuede_tool.services import tableau_export_service as tes

    wide = tableau_tables["wide"]
    attr = tableau_tables["emissions"][["strategy_id", "strategy"]].drop_duplicates()
    e = tes.emissions_table_ipcc(wide, attr)
    assert list(e.columns) == tes.IPCC_EMISSIONS_COLUMNS
    assert set(e["Gas"]) <= {"CO2", "CH4", "N2O", "F-gases", "CO2e"}
    assert set(e.loc[e["Gas"] == "CO2e", "subsector_detail"]) <= {tes.IPCC_RECONCILIATION}
    assert set(e["Code"]) == {tes.ISO_CODE3} and set(e["source"]) == {"SISEPUEDE"}
    assert (e["ID"] == e["subsector"] + ":" + e["Gas"]).all()
    assert not e["subsector_detail"].str.startswith(("generation for", "conversion away")).any()
    totals = [c for c in wide.columns if c.startswith("emission_co2e_subsector_total_")]
    want = wide.assign(Year=wide["time_period"] + 2015).groupby(["strategy_id", "Year"])[totals].sum().sum(axis=1)
    got = e.groupby(["strategy_id", "Year"])["value"].sum()
    assert (want - got.reindex(want.index)).abs().max() < 1e-6


def test_by_item_rows(cb_long, egypt_runs):
    """Costs & benefits by item (advanced box): one column per (item_1, item_2)
    of a sector, summing to the sector's total; the chart has a row per item and
    a column per pathway."""
    from sisepuede_tool.ui.components import result_charts as rc

    sid = egypt_runs["ndc_id"]
    d = cb_long[cb_long["strategy_id"] == sid]
    sector = d.groupby("sector")["value_busd"].apply(lambda v: v.abs().sum()).idxmax()
    w = cb_summary_service.by_item(cb_long, sid, sector, years=(2025, 2050))
    assert list(w.columns) == sorted(w.columns) and w.index.min() >= 2025 and w.index.max() <= 2050
    want = d[(d["sector"] == sector) & d["year"].between(2025, 2050)].groupby("year")["value_busd"].sum()
    assert (w.sum(axis=1) - want).abs().max() < 1e-9
    cb_type = d.loc[d["sector"] == sector, "cb_type"].iloc[0]
    one = cb_summary_service.by_item(cb_long, sid, sector, cb_type)
    assert set(one.columns) <= set(w.columns)
    assert cb_summary_service.by_item(cb_long, sid, "no_such_sector").empty
    fig = rc.cb_item_rows({"A": w, "B": w}, "Billion USD", flipped=True)
    assert len(fig.data) == 2 * 2 * len(w.columns)  # bars + line, per row and pathway
    # every sector: (sector, item_1, item_2), the same total
    ws = cb_summary_service.by_item(cb_long, sid, years=(2025, 2050), with_sector=True)
    assert ws.columns.nlevels == 3 and {c[0] for c in ws.columns} == set(d["sector"])
    every = d[d["year"].between(2025, 2050)].groupby("year")["value_busd"].sum()
    assert (ws.sum(axis=1) - every).abs().max() < 1e-9
    fig = rc.cb_item_rows({"A": ws}, "Billion USD", item_headers=("Sector", "Item 1", "Item 2"))
    assert len(fig.data) == 2 * len(ws.columns) and fig.layout.margin.l > 400
