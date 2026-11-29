import math

from sisepuede_tool.services import carbon_price_benchmarks as cpb


def test_prices_are_the_world_bank_values():
    d = cpb.load()
    eu = d[(d["id"] == "ETS_EU") & (d["year"] == 2026)]["price_usd"].iloc[0]
    assert round(eu, 2) == 84.89
    # rows with a blank "Metric" cell in the workbook are kept (UK ETS is one)
    assert "ETS_UK" in set(d["id"])
    # leading zeros (before an instrument started) are dropped: Mauritania starts in 2026
    assert d[d["id"] == "Tax_MR"]["year"].tolist() == [2026]


def test_every_view_has_lines():
    for view in cpb.VIEWS:
        lines = cpb.series(view)
        assert lines and all(len(s) for s in lines.values()), view


def test_medians_need_enough_instruments():
    d = cpb.load()
    for view, col in (("region", "region"), ("type", "type")):
        for group, s in cpb.median_series(view).items():
            for year, value in s.items():
                g = d[(d[col] == group) & (d["year"] == year)]["price_usd"]
                assert len(g) >= cpb.MIN_N and math.isclose(value, g.median())
    assert "Middle East & North Africa" in cpb.too_few("region")


def test_extra_instruments_and_table():
    lines = cpb.series("major_ets", extra=["Tax_ZA", "ETS_EU"])
    assert list(lines)[-1] == "South Africa carbon tax" and len(lines) == 5
    table = cpb.latest_table(lines)
    assert table.loc[table["name"] == "EU ETS", "year"].iloc[0] == 2026
    assert math.isnan(cpb.latest_table(cpb.series("peers")).set_index("name").loc["Mauritania carbon tax", "change"])


def test_status_lines():
    (morocco,) = cpb.status_lines()
    assert morocco["instruments"] == [("Morocco carbon tax", "Under consideration")]
