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
    # total), from the export of 2026-12-01 (the values, as the shares export
    # of the same day gives them; the one of 2026-11-29: Critical Thinking 12.40 / 19.13)
    wide = sk.shares(DATA["skills"], sk.ELEMENT, None, "Skills - essential", of_total=True)
    got = (wide * 100).round(2)
    expected = {"Critical Thinking": (12.42, 20.60), "Writing": (9.91, 18.17), "Monitoring": (12.04, 17.18),
                "Science": (2.21, 9.47), "Speaking": (12.86, 2.53), "Mathematics": (7.58, 4.12)}
    for element, (current, demand) in expected.items():
        assert got.loc[element, sk.CURRENT] == current and got.loc[element, sk.DEMAND] == demand, element
    assert list(wide.index[:3]) == ["Critical Thinking", "Writing", "Monitoring"]  # largest demand share first
    assert wide.sum().round(9).tolist() == [1.0, 1.0]


def test_measure_names_whatever_year(tmp_path):
    # one export names the demand "[2035]", another "[2050]": both are DEMAND
    rows = "Transformation Label\tDomain\tElement Name\tMeasure Names\tMeasure Values\n"
    rows += "Reforestation\tKnowledge\tBiology\tShare of current force [2014]\t0.1\n"
    rows += "Reforestation\tKnowledge\tBiology\tShare of modeled demand [2035]\t0.2\n"
    (tmp_path / sk.FILES["skills"]).write_text(rows, encoding="utf-16")
    data = sk.load.__wrapped__(tmp_path)
    assert set(data["skills"][sk.MEASURE]) == set(sk.MEASURES)
    wide = sk.shares(data["skills"], sk.ELEMENT, domain="Knowledge")
    assert wide.loc["Biology"].tolist() == [0.1, 0.2]
    # the occupations export: its shares, jobs and differences, whatever years
    # they name; the measures the chart doesn't show left out
    occ = "Transformation Label,Occupation Label,Measure Names,Measure Values\n"
    for name, v in (("Share of 2014 workforce (%)", 0.02), ("Share of jobs, modeled (%)", 39.9), ("Share difference (pp)", 39.88),
                    ("Jobs 2035, 2014 mix", 0.6), ("Jobs 2035, modeled mix", -1236.9), ("Difference (modeled - 2014 mix)", -1237.5),
                    ("Employed 2014", 1730), ("Change vs 2014 (%)", -70.7)):
        occ += f'Reforestation,Foresters,"{name}",{v}\n'
    (tmp_path / sk.FILES["occupations"]).write_text(occ, encoding="utf-8")
    got = sk.load.__wrapped__(tmp_path)["occupations"].set_index(sk.MEASURE)[sk.VALUE].to_dict()
    assert got == {sk.CURRENT: 0.02, sk.DEMAND: 39.9, sk.GAP: 39.88, sk.CURRENT_JOBS: 0.6, sk.DEMAND_JOBS: -1236.9, sk.GAP_JOBS: -1237.5}
    # the skills' values: Skill Weighted Jobs (today's workforce) and Jobs Requiring (the demand)
    rows = "Transformation Label\tDomain\tElement Name\tMeasure Names\tMeasure Values\n"
    rows += "Reforestation\tKnowledge\tBiology\tSkill Weighted Jobs\t10\nReforestation\tKnowledge\tBiology\tJobs Requiring\t20\n"
    (tmp_path / sk.FILES["skills"]).write_text(rows, encoding="utf-16")
    data = sk.load.__wrapped__(tmp_path)
    assert data["skills"].set_index(sk.MEASURE)[sk.VALUE].to_dict() == {sk.CURRENT: 10.0, sk.DEMAND: 20.0}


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
        for label in set(DATA[table][column]) - {sk.ALL}:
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
    # jobs_over_time_detailed.csv (2026-12-01): LTS only, the most jobs in 2035
    assert set(d["pathway"]) == {"LTS"} and total.idxmax() == ("LTS", 2035)
    assert round(total[("LTS", 2035)]) == 74736 and round(total[("LTS", 2050)]) == 47307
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
def test_occupations_as_the_export_gives_them():
    # the export's numbers as they are (2026-12-02): all transformations from
    # its own "All transformations" rows, not added up here
    occ = DATA["occupations"]
    assert sk.ALL not in sk.transformations(DATA, "occupations")
    pct = (sk.occupation_shares(occ) * 100).round(2)
    assert pct.loc["Building and civil engineering craft workers"].tolist() == [8.12, 11.52]
    assert pct.loc["Forestry workers and laborers"].tolist() == [0.08, -1.84]  # loses jobs
    assert pct.index[0] == "Building and civil engineering craft workers"  # largest modelled share first
    jobs = sk.occupation_jobs(occ).round(1)
    assert list(jobs.index) == list(pct.index)
    assert jobs.loc["Agricultural workers and laborers"].tolist() == [9120.9, 1846.1]
    assert round(jobs[sk.DEMAND].sum(), 1) == 74735.2  # the export's All rows (the transformations add up to 74,736)
    assert round(sk.occupation_gap(occ, jobs=True)["Agricultural workers and laborers"], 1) == -7274.8
    assert round(sk.occupation_gap(occ)["Agricultural workers and laborers"] * 100, 2) == -9.73
    # one transformation: its own rows
    pct = (sk.occupation_shares(occ, REFORESTATION) * 100).round(2)
    assert pct.loc["Forestry workers and laborers"].tolist() == [0.08, 46.05]
    assert round(sk.occupation_jobs(occ, REFORESTATION)[sk.DEMAND].sum()) == -3099


def test_top_and_bottom():
    gap = pd.Series([5.0, 3.0, 1.0, -1.0, -4.0], index=list("abcde"))
    assert list(sk.top_and_bottom(gap, 2).index) == ["a", "b", "d", "e"]  # the largest gains, then the largest losses
    assert list(sk.top_and_bottom(gap, 3).index) == list("abcde")  # 2n covers them all
    assert list(sk.top_and_bottom(gap, 0).index) == list("abcde")


def test_occupation_names():
    data = sk.load()
    if "occupations" not in data:
        pytest.skip("no occupations export")
    names = sk.occupation_names(data["occupations"])
    assert len(names) == len(set(names)) == 59  # the export's occupations, once each
    assert "Agricultural workers and laborers" in names


def test_jobs_over_time_by_technology():
    data = sk.load()
    if "over_time" not in data:
        pytest.skip("no jobs over time export")
    d = data["over_time"]
    techs = sk.technologies(d)
    assert len(techs) == d[sk.OT_TECHNOLOGY].nunique()
    # the groups of several technologies (the rest, in grey) come last
    several = [n for n, k in techs.items() if k is None]
    assert several and list(techs)[-len(several):] == several
    by_tech = sk.jobs_over_time(d, by=sk.OT_TECHNOLOGY)
    by_sector = sk.jobs_over_time(d)
    assert set(by_tech["series"]) <= set(techs)
    # the same jobs, only stacked differently
    assert by_tech.groupby("year").value.sum().round(6).equals(by_sector.groupby("year").value.sum().round(6))
    for lang in ("fr", "es", "ar"):  # every technology has its name
        for name in techs:
            assert i18n.t(f"skills.technology_names.{sk.slug(name)}", lang, default=None), (lang, name)
