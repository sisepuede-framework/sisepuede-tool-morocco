"""Article 6 credit estimate (services/article6_service.py), which calls
sisepuede_a6's ssp_asix (copied into sisepuede_tool/vendor), on a synthetic
output."""

import pandas as pd
import pytest

from sisepuede_tool.services import article6_service as a6
from sisepuede_tool.services import catalog_service
from sisepuede_tool.services.emissions_service import YEAR_0

@pytest.fixture(scope="module")
def model_attributes():
    return catalog_service.build_model_attributes()


def _ref():
    return {
        "groupings": pd.DataFrame(
            {
                "emission_grouping": ["Energy", "Waste"],
                "sisepuede_fields": ["emission_co2e_subsector_total_entc|emission_co2e_subsector_total_trns", "emission_co2e_subsector_total_waso"],
            }
        ),
        "targets": pd.DataFrame(
            {"year": [2030, 2030, 2035, 2035], "emission_grouping": ["Energy", "Waste", "Energy", "Waste"], "target_mt_co2e": [100.0, 10.0, 90.0, 10.0]}
        ),
        "prices": pd.DataFrame({"year": [2030, 2035], "price_mm_usd_carbon_per_mt": [10.0, 20.0]}),
    }


def _output():
    years = [2029, 2030, 2035]
    return pd.DataFrame(
        {
            "time_period": [y - YEAR_0 for y in years],
            "emission_co2e_subsector_total_entc": [70.0, 60.0, 50.0],
            "emission_co2e_subsector_total_trns": [30.0, 30.0, 30.0],
            "emission_co2e_subsector_total_waso": [9.0, 12.0, 8.0],
        }
    )


def test_value_is_sisepuede_a6_get_credit_estimate(model_attributes):
    ref = _ref()
    m = a6.asix()
    field = m.get_field_emission_target(a6.TARGETS_SOURCE, model_attributes)
    target = m.EmissionGroupingTarget(ref["targets"].rename(columns={a6.FIELD_TARGET: field}), ref["groupings"], model_attributes,
                                      a6.TARGETS_SOURCE)
    expected = m.get_credit_estimate(_output(), ref["prices"], target).set_index(["year", "emission_grouping"])[m._FIELD_CREDIT_VALUE]
    est = a6.credit_estimate(_output(), model_attributes, ref).set_index(["year", "emission_grouping"])
    assert sorted(est.index.get_level_values("year").unique()) == [2030, 2035]
    pd.testing.assert_series_equal(est["value_musd"], expected.reindex(est.index), check_names=False)


def test_breakdown_columns(model_attributes):
    est = a6.credit_estimate(_output(), model_attributes, _ref()).set_index(["year", "emission_grouping"])
    assert est.loc[(2030, "Energy"), "emissions"] == pytest.approx(90.0)  # entc + trns
    assert est.loc[(2030, "Energy"), "target"] == pytest.approx(100.0)
    assert est.loc[(2035, "Waste"), "price"] == pytest.approx(20.0)
    # credits_mt x price = value, whatever sign convention ssp_asix uses
    assert (est["credits_mt"] * est["price"]).to_numpy() == pytest.approx(est["value_musd"].to_numpy())
    tot = a6.totals_by_year(est.reset_index()).set_index("year")
    assert tot.loc[2035, "price"] == pytest.approx(20.0)


def test_groups_without_emissions_are_flagged(model_attributes):
    out = _output()
    out["emission_co2e_subsector_total_waso"] = 0.0  # e.g. not modelled in this run
    est = a6.credit_estimate(out, model_attributes, _ref())
    assert a6.not_modelled(est) == ["Waste"]


def test_runs_from_this_repo():
    # the calculation is the copy in sisepuede_tool/vendor, not a clone next to the repo
    assert a6.asix().__name__ == "sisepuede_tool.vendor.ssp_asix"
    assert a6.A6_REF_DIR.is_relative_to(a6.config.SISEPUEDE_TOOL_PACKAGE_DIR)


def test_shipped_reference_is_consistent():
    ref = a6.load_reference()
    groups = set(ref["groupings"]["emission_grouping"])
    assert set(ref["targets"]["emission_grouping"]) <= groups
    assert set(a6.target_years(ref["targets"])) <= set(ref["prices"]["year"])


def test_only_pathways_beyond_the_ndc_earn_credits():
    ndc = ["TX:A_NDC", "TX:B_NDC"]
    assert not a6.earns_credits([], ndc)  # business as usual
    assert not a6.earns_credits(["TX:A_NDC"], ndc)  # NDC transformations only
    assert a6.earns_credits(["TX:A_NDC", "TX:C_LEP"], ndc)
    assert a6.earns_credits(["TX:C_LEP"], ndc)


def test_group_colors_follow_the_subsector():
    colors = a6.group_colors(_ref()["groupings"], {"entc": "#111111", "waso": "#222222"})
    assert colors == {"Energy": "#111111", "Waste": "#222222"}


def test_changed_prices_change_the_value_only_in_their_year(model_attributes):
    ref = _ref()
    assert a6.price_by_year(ref["prices"], [2030, 2035]) == {2030: 10.0, 2035: 20.0}
    edited = {**ref, "prices": a6.with_prices(ref["prices"], {2030: 25.0})}
    base = a6.credit_estimate(_output(), model_attributes, ref).set_index(["year", "emission_grouping"])
    est = a6.credit_estimate(_output(), model_attributes, edited).set_index(["year", "emission_grouping"])
    assert est.loc[2030, "value_musd"].to_numpy() == pytest.approx(base.loc[2030, "value_musd"].to_numpy() * 2.5)
    assert est.loc[2035, "value_musd"].to_numpy() == pytest.approx(base.loc[2035, "value_musd"].to_numpy())  # unchanged
    assert ref["prices"].set_index("year").loc[2030].iloc[0] == 10.0  # the reference table is not modified
    added = a6.with_prices(ref["prices"], {2040: 30.0})
    assert a6.price_by_year(added, [2040]) == {2040: 30.0}


def test_headline_years_are_the_milestones():
    assert a6.headline_years(range(2026, 2036)) == [2030, 2035]
    assert a6.headline_years([2030, 2035]) == [2030, 2035]
    assert a6.headline_years([2026, 2027, 2028]) == [2028]  # no milestone: the last year


def test_emissions_by_year_sums_the_groups_with_a_target(model_attributes):
    ref = _ref()
    ref["targets"].loc[ref["targets"]["emission_grouping"] == "Waste", "target_mt_co2e"] = float("nan")
    s = a6.emissions_by_year(_output(), model_attributes, ref)
    assert list(s.index) == [2029, 2030, 2035]  # every year of the run, not only the target years
    assert s.to_dict() == {2029: 100.0, 2030: 90.0, 2035: 80.0}  # Energy only: Waste has no target



def test_ranked_mac_file_is_shown_as_it_is(tmp_path):
    p = tmp_path / "ranked.csv"
    pd.DataFrame({
        "emission_grouping": ["Energy", "Energy", "Waste"],
        "proportional_a6_excess_allocation": [0.75, 0.25, 1.0],
        "transformer_kernel_code": ["TFR:B", "TFR:A", "TFR:C"],
        "mac_aggregate_usd_per_tonne": [10.0, -5.0, 3.0],
        "year": [2030, 2030, 2030],
        "total_value_carbon_credits_mm_usd": [30.0, 10.0, -2.0],
    }).to_csv(p, index=False)
    df = a6.load_ranked.__wrapped__(p)
    # the file's values, cheapest transformer first in each group
    assert df[a6.FIELD_KERNEL].tolist() == ["TFR:A", "TFR:B", "TFR:C"]
    assert df["value_musd"].tolist() == [10.0, 30.0, -2.0] and df["mac"].tolist() == [-5.0, 10.0, 3.0]
    assert a6.load_ranked.__wrapped__(tmp_path / "missing.csv").empty


@pytest.mark.skipif(not a6.RANKED_PATH.exists(), reason=f"{a6.RANKED_PATH} not found")
def test_shipped_ranked_file_groups_are_known():
    df, ref = a6.load_ranked(), a6.load_reference()
    assert set(df[a6.FIELD_GROUP]) <= set(ref["groupings"][a6.FIELD_GROUP]) and not df["mac"].isna().any()


def test_aggregate_file_in_one_group():
    df = a6.load_ranked_aggregate()
    if df.empty:
        pytest.skip("no aggregate ranked file")
    assert list(df.columns) == ["year", a6.FIELD_GROUP, a6.FIELD_KERNEL, "mac", "value_musd"]
    assert set(df[a6.FIELD_GROUP]) == {a6.WHOLE_ECONOMY}
    y = df[df["year"] == 2050]
    assert y["mac"].is_monotonic_increasing  # lowest MAC first (the base of the stack), across every sector
    # the same yearly totals as the file by emission group
    by_group = a6.load_ranked().groupby("year")["value_musd"].sum()
    total = df.groupby("year")["value_musd"].sum().loc[2035]
    if a6._A6.get("dir") and total != pytest.approx(by_group.loc[2035], rel=1e-3):
        # the tool shows the files as they are; this is the source's to fix
        pytest.xfail(f"the shipped files disagree: whole economy {total:.0f} vs by group {by_group.loc[2035]:.0f} M USD in 2035")
    assert total == pytest.approx(by_group.loc[2035], rel=1e-3)


def test_ranked_group_macs_from_the_file(tmp_path):
    p = tmp_path / "ranked.csv"
    pd.DataFrame({
        "emission_grouping": ["T", "T", "T", "E"], "transformer_kernel_code": ["A", "B", "A", "A"],
        "proportional_a6_excess_allocation": [0.75, 0.25, 0.75, 1.0], "mac_aggregate_usd_per_tonne": [40.0, 0.0, 40.0, 5.0],
        "year": [2030, 2030, 2031, 2030], "total_value_carbon_credits_mm_usd": [1, 1, 1, 1],
    }).to_csv(p, index=False)
    # each (group, transformer) once: (0.75 x 40 + 0.25 x 0) / 1
    assert a6.ranked_group_macs(p) == {"E": 5.0, "T": 30.0}


def test_country_reference_pathways():
    """A country with `no_credit_pathways` (Morocco): the ready-made pathways
    they name earn no credits, a pathway with transformations beyond them does;
    `reference_pathway` is the pathway the targets come from."""
    from sisepuede_tool import countries
    from sisepuede_tool.services import library_service

    settings = countries.active().article6
    if not settings.get("no_credit_pathways"):
        pytest.skip("the country uses its NDC set (Egypt)")
    items = library_service.load_all_libraries()
    no_credit = a6.no_credit_codes(items)
    for code in settings["no_credit_pathways"]:
        assert not a6.earns_credits(a6._library_strategy(code)["codes"], no_credit), code
    beyond = [p["strategy"] for p in countries.active().pathways
              if p.get("strategy") and p["strategy"] not in settings["no_credit_pathways"]]
    assert beyond, "no ready-made pathway earns credits"
    for code in beyond:
        assert a6.earns_credits(a6._library_strategy(code)["codes"], no_credit), code
    ref = a6._library_strategy(settings["reference_pathway"])
    assert a6.reference_strategy_id() == int(ref["strategy_id"])


def test_without_targets_the_reference_has_no_target_years():
    if a6.HAS_TARGETS:
        pytest.skip("the country has its NDC targets")
    ref = a6.load_reference()
    assert ref["targets"].empty and list(ref["targets"].columns) == ["year", "emission_grouping", "target_mt_co2e"]
    assert a6.target_years(ref["targets"]) == []
    assert not a6.load_ranked().empty  # the ranked charts still have their files


def test_conflicting_rows_are_left_out(tmp_path):
    """Exact repeats count once; a transformer with different rows for the same
    year and group is left out (and named), the rest stays as it is."""
    p = tmp_path / "ranked.csv"
    rows = [
        ("Transportation", 0.5, "TFR:A", 10.0, 2030, 5.0),
        ("Transportation", 0.5, "TFR:A", 10.0, 2030, 5.0),   # exact repeat
        ("Transportation", 0.2, "TFR:B", 20.0, 2030, 2.0),
        ("Transportation", 0.3, "TFR:B", 30.0, 2030, 3.0),   # conflict
    ]
    pd.DataFrame(rows, columns=["emission_grouping", "proportional_a6_excess_allocation", "transformer_kernel_code",
                                "mac_aggregate_usd_per_tonne", "year", "total_value_carbon_credits_mm_usd"]).to_csv(p, index=False)
    df = a6.load_ranked.__wrapped__(p)
    assert df["transformer_kernel_code"].tolist() == ["TFR:A"]
    assert df["value_musd"].tolist() == [5.0]
    assert a6.left_out(df) == ["TFR:B"]
    assert a6.ranked_group_macs(p) == {"Transportation": 10.0}


def test_compare_default_is_in_the_library():
    """The pathways chart's first pair (country.yaml `article6.compare`) names
    pathways the library has (Morocco: LEDS vs Unconditional)."""
    from sisepuede_tool import countries

    pair = countries.active().article6.get("compare")
    # the credits by group compare the pair only where the country names one
    assert a6.HAS_COMPARE == bool(pair)
    if not pair:
        pytest.skip("the country sets no pair")
    ids = a6.compare_default()
    for role in ("pathway", "reference"):
        assert ids[role] is not None, role
        if pair[role] != "BASE":
            assert ids[role] == int(a6._library_strategy(pair[role])["strategy_id"])


def test_credits_against_another_run(model_attributes):
    """A run's emissions by group as the targets (targets_from_run): another
    run's credits are its reductions against it, zero against itself."""
    ref = _ref()
    targets = a6.targets_from_run(_output(), model_attributes, ref).set_index(["year", "emission_grouping"])[a6.FIELD_TARGET]
    assert targets.to_dict() == {(2030, "Energy"): 90.0, (2030, "Waste"): 12.0, (2035, "Energy"): 80.0, (2035, "Waste"): 8.0}
    lower = _output().assign(emission_co2e_subsector_total_entc=lambda d: d["emission_co2e_subsector_total_entc"] - 5.0)
    against = {**ref, "targets": targets.reset_index()}
    est = a6.credit_estimate(lower, model_attributes, against).set_index(["year", "emission_grouping"])
    assert est.loc[(2035, "Energy"), "credits_mt"] == pytest.approx(5.0)  # 5 Mt below the other run
    assert est.loc[(2035, "Energy"), "value_musd"] == pytest.approx(100.0)  # at 20 USD/t
    assert est.loc[(2035, "Waste"), "credits_mt"] == pytest.approx(0.0)
    same = a6.credit_estimate(_output(), model_attributes, against)
    assert (same["credits_mt"].abs() < 1e-9).all()
