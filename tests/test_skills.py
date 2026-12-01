"""Jobs & skills page: skills_service, result_charts.share_bars and io_heatmap,
and the names' translations."""

import pandas as pd
import pytest

from sisepuede_tool import countries
from sisepuede_tool.services import i18n
from sisepuede_tool.services import skills_service as sk
from sisepuede_tool.ui.components import result_charts as rc

DATA = sk.load()
REFORESTATION = "TFR:LNDU:INC_REFORESTATION"
needs_data = pytest.mark.skipif(set(DATA) != set(sk.FILES), reason="the country has no occupations/skills data")


@needs_data
def test_skills_reproduce_the_workbook():
    # the jobs workbook, all transformations, "Skills - essential" (percent of
    # total), from the export of 2026-11-29 (the one before, from the workbook
    # view: Critical Thinking 12.40 / 17.10)
    wide = sk.shares(DATA["skills"], sk.ELEMENT, None, "Skills - essential", of_total=True)
    got = (wide * 100).round(2)
    expected = {"Critical Thinking": (12.40, 19.13), "Monitoring": (12.06, 17.30), "Writing": (9.87, 16.66),
                "Science": (2.60, 8.88), "Speaking": (12.71, 3.89), "Mathematics": (7.51, 3.79)}
    for element, (current, demand) in expected.items():
        assert got.loc[element, sk.CURRENT] == current and got.loc[element, sk.DEMAND] == demand, element
    assert list(wide.index[:3]) == ["Critical Thinking", "Monitoring", "Writing"]  # largest 2050 share first
    assert wide.sum().round(9).tolist() == [1.0, 1.0]


@needs_data
def test_one_measure_and_occupations_as_given():
    wide = sk.shares(DATA["skills"], sk.ELEMENT, REFORESTATION, "Knowledge", (sk.CURRENT,), of_total=True)
    assert list(wide.columns) == [sk.CURRENT] and wide[sk.CURRENT].is_monotonic_decreasing
    occ = sk.shares(DATA["occupations"], sk.OCCUPATION, REFORESTATION)
    raw = DATA["occupations"].query("`Transformation Label` == 'Reforestation' and `Occupation Label` == 'Forestry workers and laborers'")
    assert occ.loc["Forestry workers and laborers", sk.DEMAND] == raw.loc[raw[sk.MEASURE] == sk.DEMAND, sk.VALUE].item()
    assert occ.index[0] == "Forestry workers and laborers"


def test_share_bars():
    wide = pd.DataFrame({sk.CURRENT: [0.1, 0.3], sk.DEMAND: [0.5, 0.2]}, index=["A", "B"])
    fig = rc.share_bars(wide, {"A": "Aa"}, {sk.CURRENT: "now", sk.DEMAND: "2050"})
    assert [t.name for t in fig.data] == ["now", "2050"]
    assert list(fig.data[0].y) == ["Aa", "B"] and list(fig.data[1].text) == ["50.0%", "20.0%"]
    assert fig.layout.yaxis.autorange == "reversed" and fig.layout.barmode == "group"
    long = rc.share_bars(wide, {"A": "Precision mechanics, handicraft and printing workers"}, {})
    assert "<br>" not in long.data[0].y[0]  # one line: Safari misplaced the second line on the next row
    assert fig.layout.xaxis.range[1] > 0.5
    # a measure shown alone keeps its colour
    one = rc.share_bars(wide[[sk.DEMAND]], {}, {}, {sk.CURRENT: "#111111", sk.DEMAND: "#222222"})
    assert one.data[0].marker.color == "#222222"


@needs_data
def test_every_label_is_a_transformer_of_the_catalog():
    catalog = sk._catalog()["transformers"]
    for table, column in sk.LABEL_COLUMNS.items():
        for label in set(DATA[table][column]):
            entry = sk.crosswalk().get(label)
            assert entry and entry["code"] in catalog, (table, label)
    # one transformer, one key, whatever each export calls it
    heat_pumps = {"Heat pumps", "SCOE: Switch to electricity for heat using heat pumps, electric stoves, etc."}
    assert {sk.key(label) for label in heat_pumps} == {"TFR:SCOE:SHIFT_FUEL_HEAT"}
    assert sk.key("ENTC 95% renewables: Solar PV") == "TFR:ENTC:TARGET_RENEWABLE_ELEC|Solar PV"
    assert sk.group("TFR:PFLO:INC_IND_CCS") == "ippu"  # where it acts, as the workbook


@needs_data
def test_names_as_the_pathways_page():
    # the Pathways page: the catalog's name, translated, without "SCOE: "
    assert sk.transformation_name("TFR:SCOE:SHIFT_FUEL_HEAT", "en") == "Switch to electricity for heat using heat pumps, electric stoves, etc."
    assert sk.transformation_name("TFR:FGTV:DEC_LEAKS", "en") == "Reduce leaks"
    assert sk.transformation_name("TFR:ENTC:TARGET_RENEWABLE_ELEC|Solar PV", "en") == "Renewable electricity target: Solar PV"
    assert sk.transformation_name("TFR:ENTC:TARGET_RENEWABLE_ELEC|Solar PV", "fr", short=True) == "Solaire photovoltaïque"
    choices = sk.choices(sk.transformations(DATA, "io"), "en", {"": "All"})
    assert list(choices)[:2] == ["", "Agriculture"]  # then by subsector
    # the two "Increase biogas capture" stay apart, each under its subsector
    assert "TFR:WASO:INC_CAPTURE_BIOGAS" in choices["Solid waste"] and "TFR:TRWW:INC_CAPTURE_BIOGAS" in choices["Wastewater treatment"]


@needs_data
def test_jobs_over_time_reproduce_the_workbook():
    d = sk.jobs_over_time(DATA["over_time"])
    total = d.groupby(["pathway", "year"])["value"].sum()
    # jobs_over_time_detailed.csv (2026-11-29): LTS only, the most jobs in 2035
    assert set(d["pathway"]) == {"LTS"} and total.idxmax() == ("LTS", 2035)
    assert round(total[("LTS", 2035)]) == 107997 and round(total[("LTS", 2050)]) == 78823
    one = sk.jobs_over_time(DATA["over_time"], "TFR:TRNS:SHIFT_FUEL_RAIL")
    raw = DATA["over_time"][DATA["over_time"][sk.OT_TRANSFORMATION] == "Rail electrification"]
    assert one["value"].sum() == pytest.approx(raw[sk.OT_VALUE].sum())


@needs_data
def test_io_heatmap():
    io = DATA["io"]
    keys = sk.ordered(io[sk.KEY], "en")
    cols = [(sk.group(k), k) for k in keys]
    assert len(cols) == 38 and cols[0][0] == "agrc"
    table = io.rename(columns={sk.IO_SECTOR: "row", sk.KEY: "col", sk.IO_VALUE: "value"})
    rows = sorted(set(io[sk.IO_SECTOR]))
    fig = rc.io_heatmap(table, rows, cols, {}, {}, {}, "jobs", "All", show_values=True, hover_labels={keys[0]: "Whole name"})
    cells, band = fig.data
    j = keys.index("TFR:ENTC:TARGET_RENEWABLE_ELEC|Solar PV")
    assert band.text[0][j] == "46"  # the column total, over the 26 sectors (short: a narrow cell)
    assert band.customdata[0][j][2] == rc.fmt(io.loc[io[sk.IO_TRANSFORMATION] == "ENTC 95% renewables: Solar PV", sk.IO_VALUE].sum())
    assert cells.customdata[0][0][0] == "Whole name"
    assert cells.zmax == pytest.approx(io[sk.IO_VALUE].max() ** 0.5)  # square-root colour scale
    assert cells.texttemplate == "%{text}"
    assert rc.io_heatmap(table, rows, cols, {}, {}, {}, "jobs", "All").data[0].texttemplate is None
    # no multi-line text (Safari misplaces its lines): a group's name is one annotation per line
    assert not any("<br>" in a.text for a in fig.layout.annotations)


@needs_data
@pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
def test_every_name_is_translated(lang):
    names = {
        "technologies": {sk.crosswalk()[label].get("technology") for label in sk.crosswalk()} - {None},
        "occupation_names": set(DATA["occupations"][sk.OCCUPATION]),
        "elements": set(DATA["skills"][sk.ELEMENT]),
        "domains": sk.domains(DATA),
    }
    for group, items in names.items():
        for n in items:
            assert i18n.t(f"skills.{group}.{sk.slug(n)}", lang, default=None), (group, n)


@pytest.mark.skipif("mac" in countries.active().hidden_pages, reason="no MAC page: the library names are not shown")
@pytest.mark.parametrize("lang", sorted(i18n.LANGUAGES))
def test_library_and_pathways_names_agree(lang):
    # the MAC page names a transformation by its transformer, as the Pathways
    # and Jobs & skills pages: Egypt's library names read the same, and no two
    # different transformations share a name (Morocco builds medium-duty and
    # public transport on the light-duty transformer)
    from sisepuede_tool.services import library_service
    from sisepuede_tool.services import mac_service
    from sisepuede_tool.ui.page_mac import transformation_label

    library = {i.code: i for i in library_service.load_all_libraries()}
    if countries.active().code == "egypt":
        for item in library.values():
            if item.transformer_code:
                library_name = library_service.strip_set_prefix(i18n.td("library", item.code, "name", item.name, lang))
                assert transformation_label(item.code, item.transformer_code, item.name, lang) == library_name, item.code
    # the transformations the page shows (the MAC file's)
    seen = {}
    for code in mac_service.load()["code"].unique():
        item = library.get(code)
        if item is None:  # named by mac.names (Egypt's older MAC codes)
            continue
        seen.setdefault(transformation_label(code, item.transformer_code, item.name, lang), set()).add(mac_service.pair_key(code))
    assert not {k: v for k, v in seen.items() if len(v) > 1}


def test_app_page_builds_for_the_country():
    # every page is built, hidden ones too: a country without the jobs
    # workbook's exports (Morocco) must still get its page
    from starlette.requests import Request
    from sisepuede_tool.ui import app_shell

    request = Request({"type": "http", "method": "GET", "path": "/", "headers": [], "query_string": b""})
    assert "main_nav" in str(app_shell.app_ui(request))


@needs_data
def test_all_occupations_are_the_average_of_the_transformations():
    occ = DATA["occupations"]
    n = occ[sk.KEY].nunique()
    wide = sk.shares(occ, sk.OCCUPATION, mean=True)
    summed = occ.pivot_table(index=sk.OCCUPATION, columns=sk.MEASURE, values=sk.VALUE, aggfunc="sum")
    for item in wide.index[:5]:
        for m in sk.MEASURES:
            assert wide.loc[item, m] == pytest.approx(summed.loc[item, m] / n)
    # one transformation: as the export gives it (mean only applies to all)
    k = occ[sk.KEY].iloc[0]
    assert sk.shares(occ, sk.OCCUPATION, k, mean=True).equals(sk.shares(occ, sk.OCCUPATION, k))


@needs_data
def test_jobs_over_time_of_one_pathway():
    d = sk.jobs_over_time(DATA["over_time"], pathway="LTS")
    assert set(d["pathway"]) == {"LTS"}


@needs_data
def test_jobs_over_time_years_picked():
    years = sk.years(DATA["over_time"])
    d = sk.jobs_over_time(DATA["over_time"], pathway="LTS", first=2030, last=2040)
    assert sorted(d["year"].unique()) == [y for y in years if 2030 <= y <= 2040]
    whole = sk.jobs_over_time(DATA["over_time"], pathway="LTS")
    assert d.equals(whole[whole["year"].between(2030, 2040)].reset_index(drop=True))


def test_read_export_reads_both_tableau_formats(tmp_path):
    df = pd.DataFrame({"Transformation Label": ["Heat pumps", "Réforestation"], "Measure Values": [0.25, 0.5]})
    df.to_csv(tmp_path / "comma.csv", index=False)
    df.to_csv(tmp_path / "crosstab.csv", index=False, sep="\t", encoding="utf-16")  # Tableau's crosstab download
    for f in ("comma.csv", "crosstab.csv"):
        pd.testing.assert_frame_equal(sk.read_export(tmp_path / f), df)


@needs_data
def test_heatmap_columns_by_sector():
    from sisepuede_tool.services import emissions_service

    keys = sk.by_sector(DATA["io"][sk.KEY], "en")
    assert sorted(keys) == sorted(set(DATA["io"][sk.KEY]))
    sectors = [sk.sector(k) for k in keys]
    runs = [s for i, s in enumerate(sectors) if i == 0 or s != sectors[i - 1]]
    assert len(runs) == len(set(runs))  # each sector's columns side by side
    assert runs == [s for s in emissions_service.SECTOR_ORDER if s in runs]  # in the app's order
    assert sk.sector("TFR:PFLO:INC_IND_CCS") == "IPPU"  # a cross-sector transformer where it acts


@needs_data
def test_difference_in_jobs_is_the_share_gap_times_the_2035_jobs():
    occ, ot = DATA["occupations"], DATA["over_time"]
    jobs = ot[(ot[sk.KEY] == REFORESTATION) & (ot[sk.OT_PATHWAY] == "LTS") & (ot[sk.OT_YEAR] == sk.DEMAND_YEAR)][sk.OT_VALUE].sum()
    wide = sk.shares(occ, sk.OCCUPATION, REFORESTATION)
    got = sk.difference_jobs(occ, ot, REFORESTATION, "LTS")
    expected = ((wide[sk.DEMAND] - wide[sk.CURRENT]) * jobs).sort_values(ascending=False)
    pd.testing.assert_series_equal(got, expected, check_names=False)
    # all transformations: each one's gap in jobs, added up
    total = sum(sk.difference_jobs(occ, ot, k, "LTS").reindex(got.index.union(sk.difference_jobs(occ, ot).index), fill_value=0.0)
                for k in sk.transformations(DATA, "occupations"))
    pd.testing.assert_series_equal(sk.difference_jobs(occ, ot, None, "LTS").sort_index(), total.sort_index(), check_names=False)
    fig = rc.share_difference_bars(got, {}, "jobs", "2035 − 2014", jobs=True)
    assert fig.data[0].text[0].startswith("+") and " pp" not in fig.data[0].text[0]


@needs_data
def test_occupations_in_jobs_are_the_shares_times_the_2035_jobs():
    occ, ot = DATA["occupations"], DATA["over_time"]
    jobs = ot[(ot[sk.KEY] == REFORESTATION) & (ot[sk.OT_PATHWAY] == "LTS") & (ot[sk.OT_YEAR] == sk.DEMAND_YEAR)][sk.OT_VALUE].sum()
    got = sk.jobs_by_occupation(occ, ot, REFORESTATION, "LTS")
    wide = sk.shares(occ, sk.OCCUPATION, REFORESTATION)
    pd.testing.assert_frame_equal(got.sort_index(), (wide * jobs).sort_index(), check_names=False)
    every = sk.jobs_by_occupation(occ, ot, None, "LTS")
    gap = sk.difference_jobs(occ, ot, None, "LTS")
    assert list(every.index) == list(gap.index)  # in the order of the gap
    pd.testing.assert_series_equal(every[sk.DEMAND] - every[sk.CURRENT], gap, check_names=False)


def test_share_charts_in_jobs_with_the_other_unit_on_hover():
    wide = pd.DataFrame({sk.CURRENT: [1200.0, -300.0], sk.DEMAND: [2500.0, -100.0]}, index=["a", "b"])
    extra = pd.DataFrame({sk.CURRENT: ["10.00%", "5.00%"], sk.DEMAND: ["20.00%", ""]}, index=["a", "b"])
    fig = rc.share_bars(wide, {}, {}, jobs=True, hover_extra=extra)
    assert list(fig.data[0].text) == ["1,200", "−300"]
    assert fig.data[0].customdata[0][1] == "1,200 · 10.00%" and fig.data[1].customdata[1][1] == "−100"
    assert fig.layout.xaxis.range[0] < -300  # room for the negative bars
    fig = rc.share_difference_bars(pd.Series([0.05], index=["a"]), {}, "pp", "2035 − 2014", hover_extra=pd.Series(["+1,234 jobs"], index=["a"]))
    assert fig.data[0].text[0] == "+5.0 pp" and fig.data[0].customdata[0][1] == "+5.00 pp · +1,234 jobs"


@needs_data
def test_all_occupations_weighted_by_jobs_match_the_jobs_view():
    # a share of all the transformations times their 2035 jobs is the bar in
    # jobs, and both units rank the occupations alike (the check a reader does)
    occ, ot = DATA["occupations"], DATA["over_time"]
    pathway = "LTS"
    weighted = sk.weighted_shares(occ, ot, pathway)
    jobs = sk.jobs_by_occupation(occ, ot, None, pathway)
    total = sk.jobs_demanded(ot, pathway).reindex(occ[sk.KEY].unique()).fillna(0.0).sum()
    pd.testing.assert_frame_equal(weighted * total, jobs)
    gap = (weighted[sk.DEMAND] - weighted[sk.CURRENT]).sort_values(ascending=False, kind="stable")
    assert list(gap.index) == list(sk.difference_jobs(occ, ot, None, pathway).index)
    assert (weighted >= 0).all().all()
