"""Jobs & skills page (results): the jobs each transformation demands per
million USD invested, by economic sector; the jobs the pathways'
transformations demand each year; and, for the LEDS pathway's
transformations, the share of each occupation, and of each skill or knowledge
area, in today's workforce (2014) and in the workforce the transformation
demands (2035).

The numbers are static: services/skills_service.py reads the jobs workbook's
Tableau exports in countries/<country>/jobs/data. Every chart names the
transformations as the Pathways page does (skills_service.transformation_name)
and lists them by subsector. Charts, as the workbook:
- jobs per million USD by economic sector and transformation (under their
  sector, by subsector within it; the renewable electricity target by
  generation technology), values optional, with each transformation's total;
- jobs by year and economic sector, the LEDS pathway (LTS in the export),
  for one transformation or all of them, the years picked on its slider;
- occupations of one transformation, or of all of them (the export's "All
  transformations"), in jobs, as the export gives them: the 2035 jobs with
  the modelled occupational mix and with today's (2014), or the difference
  between them; in the order of the difference (the export's shares and
  percentage points are not shown for now);
- skills of one domain (knowledge, essential or transferable skills), for one
  transformation or all of them added up, each as a percent of the domain's
  total (the workbook's percent of total), either measure or both.
"""

from shiny import module, reactive, ui
from shinywidgets import output_widget, render_plotly

from sisepuede_tool import config
from sisepuede_tool.services import i18n
from sisepuede_tool.services import skills_service as sk
from sisepuede_tool.ui.components import result_charts as rc
from sisepuede_tool.ui.components.chart_export import export_button
from sisepuede_tool.ui.components.info_tip import info_tip
from sisepuede_tool.ui.page_jobs import SECTOR_COLORS, sector_name
from sisepuede_tool.ui.state import AppState

ALL = ""  # a transformation picker's "all transformations"
BOTH = "both"
TOP_BOTTOM = (5, 10, 15, 20)  # the occupations chart's "top and bottom" and the skills chart's "top" choices
MEASURE_KEYS = {sk.CURRENT: "current", sk.DEMAND: "demand"}
MEASURE_COLORS = dict(zip(sk.MEASURES, rc.SHARE_COLORS))  # each measure keeps its colour when shown alone
PATHWAY = "LTS"  # the pathway of the jobs over time export (its only one)
PATHWAY_LABEL = "LEDS"  # its name on the chart (Morocco's pathway)
COLUMN_CHARS = 42  # a heatmap column's name is cut after this (the whole name on hover)

# the transformation pickers: input id -> (table, label of "all" or None)
PICKERS = {
    "ot_transformation": ("over_time", "skills.all_transformations"),
    "occ_transformation": ("occupations", "skills.all_transformations"),
    "skill_transformation": ("skills", "skills.all_transformations"),
}


def _name(group: str, name: str, lang=None) -> str:
    """A workbook name in the language (skills.<group>.<slug>), else as it is."""
    return i18n.t(f"skills.{group}.{sk.slug(name)}", lang, default=name)


def _choices(data, picker: str, lang=None) -> dict:
    table, all_key = PICKERS[picker]
    first = {ALL: i18n.t(all_key, lang)} if all_key else None
    return sk.choices(sk.transformations(data, table), lang, first)


def _picker(data, picker: str) -> ui.Tag:
    return ui.input_select(picker, i18n.t("skills.transformation"), _choices(data, picker), width="600px")


def _occupation_choices(data, lang=None) -> dict:
    """The occupations, by their name in the language, A to Z."""
    names = {n: _name("occupation_names", n, lang) for n in sk.occupation_names(data["occupations"])}
    return dict(sorted(names.items(), key=lambda kv: kv[1].casefold()))


def _occupation_filter(data) -> ui.Tag:
    """The occupations chart's own: all of them at first, each removed with its
    x; "All" puts them all back, "None" empties it to pick a few."""
    choices = _occupation_choices(data) if "occupations" in data else {}
    return ui.div(
        ui.input_selectize("occ_pick", i18n.t("skills.occupation_filter"), choices, selected=list(choices), multiple=True,
                           width="460px", options={"placeholder": i18n.t("skills.occupation_filter_pick"), "plugins": ["remove_button"]}),
        ui.div(
            ui.input_action_button("occ_pick_all", i18n.t("skills.occupation_filter_all"), class_="btn-inline btn-ghost"),
            ui.input_action_button("occ_pick_none", i18n.t("skills.occupation_filter_none"), class_="btn-inline btn-ghost"),
            class_="occ-pick-buttons",
        ),
        class_="occ-pick",
    )


def _years_slider(data):
    """The jobs over time chart's years, all of them at first (none without that table)."""
    if "over_time" not in data:
        return None
    years = sk.years(data["over_time"])
    return ui.input_slider("ot_years", i18n.t("results.years"), years[0], years[-1], (years[0], years[-1]),
                           step=1, sep="", ticks=False, width="260px")


def _bars_by() -> ui.Tag:
    """What the jobs over time chart stacks: economic sectors or technologies."""
    choices = {sk.OT_SECTOR: i18n.t("skills.by_sector"), sk.OT_TECHNOLOGY: i18n.t("skills.by_technology")}
    return ui.input_select("ot_by", i18n.t("skills.bars_by"), choices, selected=sk.OT_SECTOR, width="200px")


# the jobs over time export's power plants -> the app's colour of that
# technology (rc.SEMANTIC_COLORS, as on the Emissions and Energy pages)
POWER_COLORS = {
    "Solar PV": "Solar", "Wind power": "Wind", "Hydropower": "Hydropower", "Natural gas power": "Natural gas",
    "Natural gas power with CCS": "Natural gas + CCS", "Coal power": "Coal", "Coal power with CCS": "Coal + CCS",
    "Oil power": "Oil", "Nuclear power": "Nuclear", "Biomass power": "Biomass", "Biogas power": "Biogas",
    "Geothermal power": "Geothermal", "Waste incineration power": "Waste incineration",
}


def _technology_colors(techs: dict) -> dict:
    """{technology: colour} (`techs`: {technology: key(), None for a group of
    several}, in order): a power plant its technology's colour (POWER_COLORS);
    a group of several grey; the others their subsector's colour (as on the
    Emissions page), from darker to lighter within a subsector."""
    out = {n: rc.SEMANTIC_COLORS[POWER_COLORS[n]] for n in techs if POWER_COLORS.get(n) in rc.SEMANTIC_COLORS}
    out.update({n: rc.OTHER_COLOR for n, k in techs.items() if k is None})
    groups = {}
    for name, k in techs.items():
        if name not in out:
            groups.setdefault(sk.group(k), []).append(name)
    for g, names in groups.items():
        base = rc.SUBSECTOR_COLORS.get(g, rc.OTHER_COLOR)
        n = len(names)
        for i, name in enumerate(names):
            out[name] = rc.shade(base, -0.3 + 0.85 * i / (n - 1)) if n > 1 else base
    return dict(sorted(out.items(), key=lambda kv: list(techs).index(kv[0])))  # in `techs` order


def _top_bottom(input_id: str, label_key: str = "top_bottom") -> ui.Tag:
    """All the chart's rows, or its first n (and last n: 'Top and bottom')."""
    choices = {"0": i18n.t("skills.top_bottom_all"), **{str(n): str(n) for n in TOP_BOTTOM}}
    return ui.input_select(input_id, i18n.t(f"skills.{label_key}"), choices, selected="0", width="160px")


def _controls(*items) -> ui.Tag:
    return ui.div(*items, class_="res-controls skills-controls")


def _head(chart_id: str, title_key: str, tip_key: str, unit, *extra) -> ui.Tag:
    """A box's heading; `unit`: the key of its unit's text, or a tag (an output)."""
    return ui.div(
        ui.span(i18n.t(f"skills.{title_key}"), class_="section-label"),
        info_tip(i18n.t(f"skills.{tip_key}")),
        ui.span(i18n.t(f"skills.{unit}") if isinstance(unit, str) else unit, class_="small muted"),
        ui.div(*extra, export_button(chart_id, i18n.t(f"skills.{title_key}")), class_="btn-row"),
        class_="box-head",
    )


@module.ui
def page_skills_ui():
    data = sk.load()
    if not data:
        # a country without the jobs workbook's exports (the page is hidden
        # there, but every page is built)
        folder = sk.DATA_DIR.relative_to(config.SISEPUEDE_TOOL_PACKAGE_DIR).as_posix()
        return ui.div(ui.div(i18n.t("skills.missing", folder=folder), class_="box muted"), class_="res-page skills-page")
    domains = sk.domains(data)
    return ui.div(
        ui.div(
            _head("io_chart", "io", "io_tip", "unit_io", ui.input_checkbox("io_values", i18n.t("skills.show_values"), value=False)),
            output_widget("io_chart"),
            class_="box",
        ),
        ui.div(
            _head("over_time_chart", "over_time", "over_time_tip", "unit_jobs"),
            _controls(_picker(data, "ot_transformation"), _bars_by(), _years_slider(data)),
            output_widget("over_time_chart"),
            class_="box",
        ),
        ui.div(
            _head("occupation_chart", "occupations", "occupations_tip", "unit_occupations_jobs"),
            _controls(
                _picker(data, "occ_transformation"),
                ui.div(
                    ui.input_radio_buttons("occ_view", i18n.t("skills.view"),
                                           {"shares": i18n.t("skills.view_shares"), "difference": i18n.t("skills.view_difference")},
                                           selected="shares", inline=True),
                    class_="seg",
                ),
                _top_bottom("occ_top"),
                _occupation_filter(data),
            ),
            output_widget("occupation_chart"),
            class_="box",
        ),
        ui.div(
            _head("skill_chart", "skills", "skills_tip", "unit_skills"),
            _controls(
                _picker(data, "skill_transformation"),
                ui.div(
                    ui.input_radio_buttons("domain", i18n.t("skills.domain"), {d: _name("domains", d) for d in domains},
                                           selected=next((d for d in domains if "essential" in d), domains[0] if domains else None),
                                           inline=True),
                    class_="seg",
                ),
                ui.div(
                    ui.input_radio_buttons("measure", i18n.t("skills.measure"),
                                           {BOTH: i18n.t("skills.measure_both"),
                                            **{m: i18n.t(f"skills.measures.{k}") for m, k in MEASURE_KEYS.items()}},
                                           selected=BOTH, inline=True),
                    class_="seg",
                ),
                _top_bottom("skill_top", "top_only"),
            ),
            output_widget("skill_chart"),
            class_="box",
        ),
        class_="res-page skills-page",
    )


@module.server
def page_skills_server(input, output, session, state: AppState):
    data = sk.load()
    if not data:
        return  # no jobs workbook exports: the page shows only its notice
    # the jobs over time chart's technologies ({technology_group: key()}, by subsector)
    TECHNOLOGIES = sk.technologies(data["over_time"]) if "over_time" in data else {}
    folder = sk.DATA_DIR.relative_to(config.SISEPUEDE_TOOL_PACKAGE_DIR).as_posix()

    def _t(key, **fmt):
        return i18n.t(f"skills.{key}", state.lang(), **fmt)

    @reactive.effect
    def _translate_pickers():
        # the transformers' names come from the catalog, not the page's
        # marked text: the pickers are filled again in the new language
        lang = state.lang()
        for picker in PICKERS:
            with reactive.isolate():
                current = input[picker]()
            ui.update_select(picker, choices=_choices(data, picker, lang), selected=current)
        if "occupations" in data:
            with reactive.isolate():
                current = list(input.occ_pick() or ())
            ui.update_selectize("occ_pick", choices=_occupation_choices(data, lang), selected=current,
                                options={"placeholder": i18n.t("skills.occupation_filter_pick", lang), "plugins": ["remove_button"]})

    @reactive.effect
    @reactive.event(input.occ_pick_all)
    def _pick_all_occupations():
        ui.update_selectize("occ_pick", selected=sk.occupation_names(data["occupations"]))

    @reactive.effect
    @reactive.event(input.occ_pick_none)
    def _pick_no_occupation():
        ui.update_selectize("occ_pick", selected=[])

    def _picked(picker: str):
        return input[picker]() or None

    def _missing(table):
        return rc.empty_figure(_t("missing", folder=folder), height=260) if table not in data else None

    @render_plotly
    @rc.bidi_for(state.lang)
    def io_chart():
        if (empty := _missing("io")) is not None:
            return empty
        lang = state.lang()
        io = data["io"]
        table = io.rename(columns={sk.IO_SECTOR: "row", sk.KEY: "col", sk.IO_VALUE: "value"})
        present = set(io[sk.IO_SECTOR])
        rows = [s for s in SECTOR_COLORS if s in present] + sorted(present - set(SECTOR_COLORS))
        # grouped by sector (one row of headings that never overlap), by
        # subsector within it; the subsector on hover
        keys = sk.by_sector(io[sk.KEY], lang)
        cols = [(sk.sector(k), k) for k in keys]
        names = {k: sk.transformation_name(k, lang) for k in keys}
        short = {k: sk.transformation_name(k, lang, short=True) for k in keys}
        short = {k: n if len(n) <= COLUMN_CHARS else n[:COLUMN_CHARS - 1].rstrip(" ,.") + "…" for k, n in short.items()}
        return rc.io_heatmap(table, rows, cols, {r: sector_name(r, lang) for r in rows}, short,
                             {s: sk.sector_name(s, lang) for s, _ in cols}, _t("unit_io"), _t("all_sectors"),
                             show_values=bool(input.io_values()), hover_labels=names,
                             hover_groups={k: sk.group_name(sk.group(k), lang) for k in keys})

    @render_plotly
    @rc.bidi_for(state.lang)
    def over_time_chart():
        if (empty := _missing("over_time")) is not None:
            return empty
        lang = state.lang()
        first, last = (int(y) for y in input.ot_years())
        by = input.ot_by() if input.ot_by() in (sk.OT_SECTOR, sk.OT_TECHNOLOGY) else sk.OT_SECTOR
        d = sk.jobs_over_time(data["over_time"], _picked("ot_transformation"), PATHWAY, first, last, by=by)
        if d.empty:
            return rc.empty_figure(_t("empty"), height=260)
        grid = {"": {PATHWAY_LABEL: d}}
        present = set(d["series"])
        if by == sk.OT_TECHNOLOGY:  # by subsector (its colour), as the transformation picker
            colors = _technology_colors(TECHNOLOGIES)
            labels = {s: _name("technology_names", s, lang) for s in present}
        else:
            colors = SECTOR_COLORS
            labels = {s: sector_name(s, lang) for s in present}
        order = [s for s in colors if s in present] + sorted(present - set(colors))
        fig = rc.jobs_bars(grid, colors, order, _t("unit_jobs"), labels=labels, height=560, lang=lang)
        # the text a size up from the Jobs page's (this page fills wide windows)
        fig.update_xaxes(tickfont=dict(size=rc.fs(12.5)))
        fig.update_yaxes(tickfont=dict(size=rc.fs(12.5)), title_font=dict(size=rc.fs(12.5)))
        fig.update_layout(legend_font_size=rc.fs(12.5))
        fig.update_annotations(font_size=rc.fs(14))
        return fig

    def _measure_labels(group="measures"):
        return {m: _t(f"{group}.{k}") for m, k in MEASURE_KEYS.items()}

    def _labels(group, names):
        lang = state.lang()
        return {n: _name(group, n, lang) for n in names}

    @render_plotly
    @rc.bidi_for(state.lang)
    def occupation_chart():
        if (empty := _missing("occupations")) is not None:
            return empty
        picked = _picked("occ_transformation")
        # the export's jobs as they are: one transformation's, or its "All
        # transformations" rows; in the order of the difference, modelled mix
        # minus today's, largest gain first (only the jobs for now: the shares
        # and percentage points read as more than they are for a transformation
        # with few jobs, and as shares of the losses for one that cuts jobs)
        occ = data["occupations"]
        jobs = sk.occupation_jobs(occ, picked)
        if jobs.empty:
            return rc.empty_figure(_t("empty"), height=260)
        gap = sk.occupation_gap(occ, picked, jobs=True).reindex(jobs.index).sort_values(ascending=False, kind="stable")
        # the occupations picked (all at first), then, when a number is picked,
        # their n largest gains and n largest losses
        gap = gap[gap.index.isin(list(input.occ_pick() or ()))]
        gap = sk.top_and_bottom(gap, int(input.occ_top() or 0))
        if gap.empty:
            return rc.empty_figure(_t("empty"), height=260)
        word = _t("jobs_word")
        names = _labels("occupation_names", gap.index)
        if input.occ_view() == "difference":
            colors = tuple(MEASURE_COLORS[m] for m in sk.MEASURES)
            return rc.share_difference_bars(gap, names, _t("difference_axis"), _t("difference_hover"), colors=colors, jobs=True,
                                            jobs_unit=word)
        return rc.share_bars(jobs.loc[gap.index], names, _measure_labels("measures_jobs"), MEASURE_COLORS, jobs=True, jobs_unit=word)

    @render_plotly
    @rc.bidi_for(state.lang)
    def skill_chart():
        if (empty := _missing("skills")) is not None:
            return empty
        picked = input.measure()
        measures = sk.MEASURES if picked == BOTH or picked not in sk.MEASURES else (picked,)
        wide = sk.shares(data["skills"], sk.ELEMENT, _picked("skill_transformation"), input.domain(), measures, of_total=True)
        if wide.empty:
            return rc.empty_figure(_t("empty"), height=260)
        # the n most demanded (the chart's order: the last measure shown,
        # largest first), still as shares of the whole domain
        n = int(input.skill_top() or 0)
        wide = wide.iloc[:n] if n else wide
        return rc.share_bars(wide, _labels("elements", wide.index), _measure_labels(), MEASURE_COLORS)
