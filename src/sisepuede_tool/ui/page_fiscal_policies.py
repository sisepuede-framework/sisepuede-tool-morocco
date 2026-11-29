"""Fiscal policies page (results): which of CPAT's fiscal policies help reach a pathway, how far they go on their own,
what they cost and who pays, and what they do to the economy, households and health.

Demonstrative: the data are the CPAT-CDPM bridge's results package (services/fiscal_service.py, read from
$CPAT_BRIDGE_PACKAGE), fixed scenarios on real data; the page does not respond to the runs of the other pages. One
switch picks the pathway (Egypt: NDC2.0, LEP; Morocco: LEDS); every chart follows it. The story is told by order,
in pairs: the economy on the left, society on the right (block titles name each pair), then the detail. Every chart
stops at 2041, CPAT's last year. Charts in English for now (ui/components/fiscal_charts.py).
"""

from shiny import module, render, ui
from shinywidgets import output_widget, render_plotly

from sisepuede_tool.services import fiscal_service as fs
from sisepuede_tool.services import i18n
from sisepuede_tool.ui.components import fiscal_charts as fc
from sisepuede_tool.ui.state import AppState

PAIR_STYLE = "display:grid;grid-template-columns:repeat(auto-fit,minmax(520px,1fr));gap:16px;align-items:start"


def _names(manifest: dict) -> dict:
    """Policies for clients, no codes: 'A1 Carbon tax' -> 'Carbon tax'; 'all' -> 'All policies together'."""
    return {d["key"]: d["name"].split(" ", 1)[1] if d["key"] != "all" else "All policies together"
            for d in manifest["policies"]}


def _policies(manifest: dict) -> list:
    return [d["key"] for d in manifest["policies"] if d["key"] != "all"]


def _seg(input_id: str, label_key: str, choices: dict, selected: str) -> ui.Tag:
    return ui.div(ui.input_radio_buttons(input_id, i18n.t(f"fiscal.{label_key}"), choices, selected=selected,
                                         inline=True), class_="seg")


def _card(chart_id: str, key: str, *controls, note: bool = True) -> ui.Tag:
    return ui.div(
        ui.div(ui.span(i18n.t(f"fiscal.{key}"), class_="section-label"), class_="box-head"),
        ui.p(i18n.t(f"fiscal.{key}_q"), class_="small"),
        ui.div(*controls, class_="res-controls") if controls else None,
        output_widget(chart_id),
        ui.p(i18n.t(f"fiscal.{key}_note"), class_="small muted") if note else None,
        class_="box",
    )


def _block(title_key: str, *items, open_: bool = False) -> ui.Tag:
    return ui.tags.details(ui.tags.summary(ui.span(i18n.t(f"fiscal.{title_key}"), class_="section-label")),
                           *items, open="" if open_ else None, class_="box fiscal-block")


def _pair(left: ui.Tag, right: ui.Tag) -> ui.Tag:
    return ui.div(left, right, style=PAIR_STYLE)


@module.ui
def page_fiscal_policies_ui():
    found = fs.pathways()
    if not found:
        return ui.div(ui.div(i18n.t("fiscal.missing", var=fs.ENV_VAR), class_="box muted"), class_="res-page fiscal-page")
    first = next(iter(found.values()))
    names = _names(first)
    keys = _policies(first) + ["all"]
    policy = {k: names[k] if k != "all" else i18n.t("fiscal.all_together") for k in keys}
    samples = {k: i18n.t(f"fiscal.sample_{k}") for k in fc.SAMPLES}
    causes = {k: i18n.t(f"fiscal.cause_{k}") for k in fc.CAUSES}
    years = {str(y): str(y) for y in fc.YEARS}
    return ui.div(
        ui.div(
            ui.h3(ui.output_text("title", inline=True)),
            ui.p(i18n.t("fiscal.lede"), class_="small"),
            ui.p(i18n.t("fiscal.demo_note"), class_="small muted"),
            ui.input_radio_buttons("pathway", i18n.t("fiscal.pathway"),
                                   {k: m["pathway"] for k, m in found.items()}, inline=True)
            if len(found) > 1 else None,
            class_="box",
        ),
        _block("b_growth", _pair(_card("gdp_chart", "gdp"), _card("gap_chart", "gap")), open_=True),
        _block("b_money", _pair(_card("cb_chart", "cb"),
                                _card("health_chart", "health", _seg("cause", "cause", causes, "all"))),
               _card("types_chart", "types")),
        _block(
            "b_households",
            _pair(_card("parts_chart", "parts", ui.input_select("parts_policy", i18n.t("fiscal.policy"), policy, selected="all"),
                        _seg("parts_sample", "households", samples, "ove")),
                  _card("gini_chart", "gini", _seg("gini_sample", "households", samples, "ove"))),
            _card("households_chart", "households", _seg("hh_sample", "households", samples, "ove")),
        ),
        _block(
            "b_detail",
            _card("cb_years_chart", "cb_years", ui.input_select("cby_policy", i18n.t("fiscal.policy"), policy, selected="all"),
                  note=False),
            _card("who_chart", "who"),
            _card("subsector_chart", "subsectors",
                  ui.input_select("sub_policy", i18n.t("fiscal.policy"), policy, selected="all"),
                  _seg("sub_year", "year", years, "2030")),
            _card("transformations_chart", "transformations", _seg("tx_year", "year", years, "2030")),
        ),
        class_="res-page fiscal-page",
    )


@module.server
def page_fiscal_policies_server(input, output, session, state: AppState):
    found = fs.pathways()
    if not found:
        return  # no package: the page shows only its notice

    def _package():
        key = input.pathway() if len(found) > 1 else next(iter(found))
        p = fs.load(key)
        m = p["manifest"]
        return p, m["pathway"], _names(m), _policies(m)

    @render.text
    def title():
        _, pw, _, _ = _package()
        return i18n.t("fiscal.title", state.lang(), pw=pw)

    @render_plotly
    def gdp_chart():
        p, _, names, pol = _package()
        return fc.json_safe(fc.gdp_chart(p, names, pol))

    @render_plotly
    def gap_chart():
        p, pw, names, pol = _package()
        return fc.json_safe(fc.gap_chart(pw, p, names, pol))

    @render_plotly
    def cb_chart():
        p, pw, names, pol = _package()
        return fc.json_safe(fc.cb_runs_chart(pw, fc.classified(p), names, pol))

    @render_plotly
    def types_chart():
        p, pw, names, pol = _package()
        return fc.json_safe(fc.types_chart(pw, fc.classified(p), names, pol))

    @render_plotly
    def health_chart():
        p, _, names, pol = _package()
        return fc.json_safe(fc.health_chart(p, input.cause(), names, pol))

    @render_plotly
    def parts_chart():
        p, _, names, _ = _package()
        return fc.json_safe(fc.parts_chart(p, input.parts_policy(), input.parts_sample(), names))

    @render_plotly
    def gini_chart():
        p, _, names, pol = _package()
        return fc.json_safe(fc.gini_chart(p, input.gini_sample(), names, pol))

    @render_plotly
    def households_chart():
        p, _, names, pol = _package()
        return fc.json_safe(fc.households_chart(p, input.hh_sample(), names, pol))

    @render_plotly
    def cb_years_chart():
        p, pw, names, _ = _package()
        return fc.json_safe(fc.cb_years_chart(pw, fc.classified(p), input.cby_policy(), names))

    @render_plotly
    def who_chart():
        p, pw, names, pol = _package()
        return fc.json_safe(fc.split_chart(pw, fc.classified(p), names, pol))

    @render_plotly
    def subsector_chart():
        p, pw, names, _ = _package()
        return fc.json_safe(fc.subsector_chart(pw, p, input.sub_policy(), int(input.sub_year()), names))

    @render_plotly
    def transformations_chart():
        p, pw, names, pol = _package()
        return fc.json_safe(fc.heatmap_chart(pw, p, int(input.tx_year()), names, pol))
