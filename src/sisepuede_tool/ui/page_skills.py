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
- occupations of one transformation, the shares as the export gives them, or
  of all of them, each weighted by the jobs it demands in 2035 (LEDS; their
  plain average without the jobs over time table); or the difference between them (2035 demand
  minus 2014 workforce, percentage points); in % or in jobs (each
  transformation's shares times the jobs it demands in 2035, LEDS, all of
  them added up: the 2035 jobs with today's mix and with the demanded one, or
  the gap between them), the hover giving the other unit too; in the order
  of the gap in the unit shown;
- skills of one domain (knowledge, essential or transferable skills), for one
  transformation or all of them added up, each as a percent of the domain's
  total (the workbook's percent of total), either measure or both.
"""

import pandas as pd
from shiny import module, reactive, render, ui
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
PCT, JOBS = "pct", "jobs"  # the occupations chart's units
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


def _years_slider(data):
    """The jobs over time chart's years, all of them at first (none without that table)."""
    if "over_time" not in data:
        return None
    years = sk.years(data["over_time"])
    return ui.input_slider("ot_years", i18n.t("results.years"), years[0], years[-1], (years[0], years[-1]),
                           step=1, sep="", ticks=False, width="260px")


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
            _controls(_picker(data, "ot_transformation"), _years_slider(data)),
            output_widget("over_time_chart"),
            class_="box",
        ),
        ui.div(
            _head("occupation_chart", "occupations", "occupations_tip", ui.output_text("occ_unit_text", inline=True)),
            _controls(
                _picker(data, "occ_transformation"),
                ui.div(
                    ui.input_radio_buttons("occ_view", i18n.t("skills.view"),
                                           {"shares": i18n.t("skills.view_shares"), "difference": i18n.t("skills.view_difference")},
                                           selected="shares", inline=True),
                    class_="seg",
                ),
                ui.div(
                    ui.input_radio_buttons("occ_unit", i18n.t("skills.units"),
                                           {PCT: i18n.t("skills.unit_pct"), JOBS: i18n.t("skills.unit_jobs_toggle")},
                                           selected=PCT, inline=True),
                    class_="seg",
                ),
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
        d = sk.jobs_over_time(data["over_time"], _picked("ot_transformation"), PATHWAY, first, last)
        if d.empty:
            return rc.empty_figure(_t("empty"), height=260)
        grid = {"": {PATHWAY_LABEL: d}}
        order = [s for s in SECTOR_COLORS if s in set(d["series"])] + sorted(set(d["series"]) - set(SECTOR_COLORS))
        fig = rc.jobs_bars(grid, SECTOR_COLORS, order, _t("unit_jobs"), labels={s: sector_name(s, lang) for s in order}, height=560,
                           lang=lang)
        # the text a size up from the Jobs page's (this page fills wide windows)
        fig.update_xaxes(tickfont=dict(size=rc.fs(12.5)))
        fig.update_yaxes(tickfont=dict(size=rc.fs(12.5)), title_font=dict(size=rc.fs(12.5)))
        fig.update_layout(legend_font_size=rc.fs(12.5))
        fig.update_annotations(font_size=rc.fs(14))
        return fig

    def _measure_labels(group="measures"):
        return {m: _t(f"{group}.{k}") for m, k in MEASURE_KEYS.items()}

    @reactive.effect
    @reactive.event(input.occ_view, ignore_init=True)
    def _occ_default_unit():
        # the shares in % and the difference in jobs at first; either can be changed
        ui.update_radio_buttons("occ_unit", selected=JOBS if input.occ_view() == "difference" else PCT)

    @render.text
    def occ_unit_text():
        if input.occ_unit() == JOBS:
            return _t("unit_occupations_jobs")
        return _t("unit_pp") if input.occ_view() == "difference" else _t("unit_occupations")

    def _as_text(values, fmt):
        """Values (a Series or DataFrame) as hover text, '' where missing."""
        return values.map(lambda x: "" if pd.isna(x) else fmt(x).replace("-", "−"))

    def _labels(group, names):
        lang = state.lang()
        return {n: _name(group, n, lang) for n in names}

    @render_plotly
    @rc.bidi_for(state.lang)
    def occupation_chart():
        if (empty := _missing("occupations")) is not None:
            return empty
        picked = _picked("occ_transformation")
        wide = sk.shares(data["occupations"], sk.OCCUPATION, picked, mean=True)
        if wide.empty:
            return rc.empty_figure(_t("empty"), height=260)
        in_jobs = input.occ_unit() == JOBS
        if in_jobs and (empty := _missing("over_time")) is not None:
            return empty
        # in jobs: each transformation's shares times the jobs it demands in
        # 2035 (LEDS), added up over the transformations; None without the
        # jobs over time table (then the hover gives % only)
        jobs = sk.jobs_by_occupation(data["occupations"], data["over_time"], picked, PATHWAY) if "over_time" in data else None
        if picked is None and jobs is not None:
            # all of them: each transformation's shares weighted by its 2035
            # jobs, so that a share times the total jobs is the jobs bar and
            # both units rank the occupations alike
            weighted = sk.weighted_shares(data["occupations"], data["over_time"], PATHWAY)
            if not weighted.empty:
                wide = weighted
        # either unit in the order of its gap, modelled demand (2035) minus
        # current workforce (2014), largest gain first
        gap = (wide[sk.DEMAND] - wide[sk.CURRENT]).sort_values(ascending=False, kind="stable")
        jobs_gap = None if jobs is None else (jobs[sk.DEMAND] - jobs[sk.CURRENT]).sort_values(ascending=False, kind="stable")
        word = _t("jobs_word")
        colors = tuple(MEASURE_COLORS[m] for m in sk.MEASURES)
        if input.occ_view() == "difference":
            if in_jobs:
                extra = _as_text(gap.reindex(jobs_gap.index) * 100, lambda x: f"{x:+.2f} pp")
                return rc.share_difference_bars(jobs_gap, _labels("occupation_names", jobs_gap.index), _t("difference_axis"),
                                                _t("difference_hover"), colors=colors, jobs=True, hover_extra=extra, jobs_unit=word)
            extra = None if jobs_gap is None else _as_text(jobs_gap.reindex(gap.index), lambda x: f"{x:+,.0f} {word}")
            return rc.share_difference_bars(gap, _labels("occupation_names", gap.index), _t("difference_axis_pp"),
                                            _t("difference_hover"), colors=colors, hover_extra=extra)
        if in_jobs:
            shown = jobs.loc[jobs_gap.index]
            extra = _as_text(wide.reindex(shown.index), lambda x: f"{x:.2%}")
            return rc.share_bars(shown, _labels("occupation_names", shown.index), _measure_labels("measures_jobs"), MEASURE_COLORS,
                                 jobs=True, hover_extra=extra, jobs_unit=word)
        shown = wide.loc[gap.index]
        extra = None if jobs is None else _as_text(jobs.reindex(shown.index), lambda x: f"{x:,.0f} {word}")
        return rc.share_bars(shown, _labels("occupation_names", shown.index), _measure_labels(), MEASURE_COLORS, hover_extra=extra)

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
        return rc.share_bars(wide, _labels("elements", wide.index), _measure_labels(), MEASURE_COLORS)
