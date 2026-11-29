"""Charts of the Fiscal policies page (ui/page_fiscal_policies.py), drawn from the CPAT-CDPM bridge's results package
(services/fiscal_service.py). The look is the tool's (result_charts' layout and tokens); the line charts are
result_charts.lines_by_pathway. Every chart stops at 2041, CPAT's last year. English only for now.

Each function takes one pathway's package `p` (fiscal_service.load), the policies' names for clients (`names`, no
codes: 'Carbon tax') and, where it compares with the pathway, its name `pw`.
"""

# ruff: noqa: E501
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from sisepuede_tool.ui.components import result_charts as rc


def json_safe(fig: go.Figure) -> go.Figure:
    """The figure with every NaN made None (a gap): shinywidgets sends figures as strict JSON (no NaN), and the
    heatmap's blank rows, a missing year or decile would stop the page."""
    def clean(v):
        a = np.asarray(v, dtype=object)
        a[pd.isna(a)] = None
        return a.tolist()

    for tr in fig.data:
        for attr in ("x", "y", "z", "text", "customdata", "base"):
            v = getattr(tr, attr, None) if attr in tr else None
            if v is not None and not isinstance(v, str):
                tr[attr] = clean(v)
    for an in fig.layout.annotations or ():
        for attr in ("x", "y"):
            if isinstance(an[attr], float) and an[attr] != an[attr]:
                an.visible = False
    return fig

# --- the tool's tokens (sisepuede-tool resources/theme.css, ui/components/result_charts.py) ---------------------------
FONT = 'IBM Plex Sans, system-ui, sans-serif'
MONO = 'IBM Plex Mono, ui-monospace, monospace'
TEXT, LABEL, GRID, ZERO, SURFACE = '#1C2B33', '#6F7A78', '#E8E1D2', '#B9AE98', '#FFFDF8'
GAP_BELOW, GAP_ABOVE, OUTSIDE = '#2E8B57', '#C0392B', '#8A8F8E'
SUBSECTOR_COLORS = {
    'entc': '#E0A33A', 'fgtv': '#7F98C7', 'inen': '#E6CF6A', 'scoe': '#5E9E6E', 'trns': '#E6550D', 'ccsq': '#A7B1BC',
    'ippu': '#C7A64E', 'agrc': '#C0504D', 'lvst': '#E7A3A1', 'lsmm': '#D27C6E', 'soil': '#A86B4C', 'lndu': '#9C8A64',
    'frst': '#6E8B3D', 'waso': '#4E9AA6', 'trww': '#2A9D8F', 'wali': '#2A9D8F',
}  # fmt: skip
SUBSECTOR_NAMES = {
    'entc': 'Power and fuel production', 'fgtv': 'Fugitive emissions', 'inen': 'Industrial energy',
    'scoe': 'Buildings', 'trns': 'Transport', 'ccsq': 'Carbon capture', 'ippu': 'Industrial processes',
    'agrc': 'Agriculture', 'lvst': 'Livestock', 'lsmm': 'Manure', 'soil': 'Soils', 'lndu': 'Land use',
    'frst': 'Forests', 'waso': 'Solid waste', 'trww': 'Wastewater',
}  # fmt: skip
# --- validated colours (dataviz validator, 2026-11-26) ----------------------------------------------------------------
BAU, NDC, ALL = '#7C8A8F', '#008C84', '#1C2B33'
POLICY_COLORS = {'A1': '#C46B2A', 'B1': '#6A5ACD', 'B4': '#B8860B', 'C1': '#941862', 'all': ALL}
GOV, PRIVATE, BENEFIT, SOCIETY = '#2563A8', '#A8641F', '#3F9A6E', '#9AA3A0'
USES = {'Public investment': '#00A383', 'Transfers to households': '#D99400', 'Labor tax cuts': '#7B5CD6',
        'Corporate tax cuts': '#5B6B8C', 'Public goods and services': '#7A9A3A', 'Deficit reduction': '#C9C1B2'}  # fmt: skip
COST_FUEL, COST_OTHER, TAX = '#B4532A', '#E8955F', '#B4532A'
AIR, ROAD = '#4F7CBA', '#C0622B'
FADED = '#D3CBBB'

YEARS = (2030, 2035, 2041)  # the years the page shows (CPAT's last: 2041)
NDC_LAST_YEAR = 2035  # sisepuede-tool country.yaml article6.ndc_last_year (NDC2.0's targets; LEP has no such year)
LAST_YEAR = 2041  # CPAT's last year: every chart stops here (user 2026-11-28)
SAMPLES = {'ove': 'All households', 'urb': 'Urban', 'rur': 'Rural'}


def layout(fig: go.Figure, height: int, legend: bool = True, top: int = 48) -> go.Figure:
    """The tool's _base_layout; the legend on the chart's top edge, `top` px reserved for it (and panel titles)."""
    fig.update_layout(
        height=height + (top if legend else 0), margin=dict(l=8, r=8, t=top if legend else 12, b=8), paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
        font=dict(family=FONT, size=13, color=TEXT), hoverlabel=dict(font=dict(family=MONO, size=12)),
        showlegend=legend,
        legend=dict(orientation='h', yref='container', yanchor='top', y=0.995, x=0, font=dict(size=12),
                    traceorder='normal'),
        bargap=0.25,
    )  # fmt: skip
    fig.update_xaxes(showgrid=False, ticks='outside', tickcolor=GRID, linecolor=GRID,
                     tickfont=dict(family=MONO, size=11, color=LABEL))  # fmt: skip
    fig.update_yaxes(
        gridcolor=GRID, zeroline=True, zerolinecolor=ZERO, tickfont=dict(family=MONO, size=11, color=LABEL)
    )
    return fig


def unit(fig: go.Figure, text: str, axis: str = 'y') -> go.Figure:
    getattr(fig, f'update_{axis}axes')(title_text=text, title_font=dict(size=12, color=LABEL))
    return fig


# --- emissions ------------------------------------------------------------------------------------------------------


def totals(p: dict) -> pd.DataFrame:
    """Total MtCO2e by run (bau, pathway, each policy alone) and year. -> year x run"""
    e = p['emissions'][p['emissions']['kind'].isin(['bau', 'pathway', 'alone'])]
    return e.pivot_table(index='year', columns='run', values='value', aggfunc='sum')


def by_subsector(p: dict, year: int) -> pd.DataFrame:
    e = p['emissions'][p['emissions']['kind'].isin(['bau', 'pathway', 'alone']) & (p['emissions']['year'] == year)]
    return e.pivot_table(index='abv', columns='run', values='value', aggfunc='sum')


def under(fig: go.Figure) -> go.Figure:
    """A line chart in half a row: its legend under it, in rows (clicking still hides and shows a line)."""
    fig.update_layout(legend=dict(orientation='h', x=0, xanchor='left', y=-0.12, yanchor='top', font=dict(size=rc.fs(11))),
                      margin=dict(r=8, b=8), height=fig.layout.height + 70)  # fmt: skip
    return fig


def gap_chart(pw: str, p: dict, names: dict, policies: list[str]) -> go.Figure:
    """All the policies at once, each in its colour, with the tool's line chart: click a name in the legend to hide or
    show its line, double-click to show it alone (user 2026-11-27). The band: the gap left by all of them."""
    t = totals(p).loc[2015:LAST_YEAR]
    series = {'Business as usual': t['bau'], pw: t['pathway']}
    series |= {names[k]: t.loc[2025:, k] for k in policies + ['all']}  # equal to business as usual before 2025
    colors = {'Business as usual': BAU, pw: NDC} | {names[k]: POLICY_COLORS[k] for k in policies + ['all']}
    fig = rc.lines_by_pathway(series, colors, 'MtCO2e', height=420)
    fig.update_xaxes(range=[2014.5, LAST_YEAR + 0.5])
    fig.update_traces(hovertemplate='%{fullData.name}: %{y:,.0f} MtCO2e<extra></extra>')
    fig.update_traces(line_width=3, selector=dict(name=names['all']))
    band = t.loc[2025:]
    fig.add_trace(go.Scatter(x=band.index, y=band['pathway'], mode='lines', line=dict(width=0), legendgroup='gap',
                             showlegend=False, hoverinfo='skip'))  # fmt: skip
    fig.add_trace(go.Scatter(x=band.index, y=band['all'], mode='lines', line=dict(width=0), fill='tonexty',
                             fillcolor='rgba(192,57,43,0.14)', name='Gap left with all policies', legendgroup='gap',
                             hoverinfo='skip'))  # fmt: skip
    if pw != 'NDC2.0':  # only NDC2.0 has a last target year
        return under(fig)
    fig.add_vrect(x0=NDC_LAST_YEAR, x1=LAST_YEAR, fillcolor=OUTSIDE, opacity=0.08, line_width=0)
    fig.add_annotation(x=NDC_LAST_YEAR + 0.3, y=1, yref='paper', text=f'After {NDC_LAST_YEAR}: beyond the NDC2.0 target years',
                       showarrow=False, xanchor='left', yanchor='top', font=dict(size=rc.fs(11), color=LABEL))  # fmt: skip
    return under(fig)


def subsector_chart(pw: str, p: dict, k: str, year: int, names: dict) -> go.Figure:
    t = by_subsector(p, year)
    cut = pd.DataFrame({'ndc': t['bau'] - t['pathway'], 'pol': t['bau'] - t[k], 'bau': t['bau']})
    cut = cut[(cut['ndc'].abs() > 0.05) | (cut['pol'].abs() > 0.05)].sort_values('ndc')
    labels = [SUBSECTOR_NAMES.get(a, a) for a in cut.index]
    fig = go.Figure()
    fig.add_trace(go.Bar(y=labels, x=cut['ndc'], orientation='h', name=f'{pw} cut', width=0.72,
                         marker=dict(color='rgba(0,140,132,0.28)', line=dict(color=NDC, width=1)),
                         hovertemplate=f'{pw} cuts %{{x:,.1f}} Mt<extra>%{{y}}</extra>'))  # fmt: skip
    fig.add_trace(go.Bar(y=labels, x=cut['pol'], orientation='h', name=names[k], width=0.32,
                         marker=dict(color=POLICY_COLORS[k]),
                         hovertemplate=f'{names[k]} cuts %{{x:,.1f}} Mt<extra>%{{y}}</extra>'))  # fmt: skip
    for lab, r in zip(labels, cut.itertuples(), strict=True):
        if abs(r.pol) < max(0.5, 0.02 * abs(r.ndc)):  # too small to label (the bar still shows it)
            continue
        if r.ndc >= 0.01 * abs(r.bau) and r.ndc > 0.05:
            txt = f'{100 * r.pol / r.ndc:.0f}% of {pw}'
        elif r.pol > 0.05:
            txt = f'beyond {pw}'
        else:
            continue
        fig.add_annotation(y=lab, x=max(r.ndc, r.pol), text=txt, showarrow=False, xanchor='left', xshift=6,
                           font=dict(size=11, color=LABEL))  # fmt: skip
    fig = layout(fig, 70 + 34 * len(cut))
    fig.update_layout(barmode='overlay', margin=dict(r=110))
    fig.update_yaxes(gridcolor='rgba(0,0,0,0)', tickfont=dict(family=FONT, size=12, color=TEXT))
    return unit(fig, f'Cut compared with business as usual, MtCO2e, {year}', 'x')


SECTORS = {  # the label's sector (before ':') -> the group the chart shows it in, in this order
    'Transport': 'Transport', 'Transport demand': 'Transport', 'Buildings (stationary combustion)': 'Buildings',
    'Industrial energy': 'Industry', 'Industrial processes and product use': 'Industry', 'Cross-sector': 'Industry',
    'Power and fuel production': 'Power and fuel', 'Fugitive emissions': 'Power and fuel',
}  # fmt: skip
ORDER = ['Transport', 'Buildings', 'Industry', 'Power and fuel']


def sector_of(label: str) -> tuple[str, str]:
    """'Transport demand: Reduce demand for transport' -> ('Transport', 'Reduce demand for transport')"""
    head, _, item = label.partition(': ')
    return SECTORS.get(head, head), item or head


def heatmap_chart(pw: str, p: dict, year: int, names: dict, policies: list[str]) -> go.Figure:
    """The transformations the policies move, grouped by sector (user 2026-11-27): in teal those of the pathway (the
    share of the change the pathway makes that the policy makes); in blue those the pathway does not use (how much
    the policy changes their inputs, % of business as usual; another measure, another scale)."""
    runs = policies + ['all']
    t = p['transformations']
    t = t[t['year'] == year]
    z = t[t['in_pathway']].pivot_table(index='label', columns='policy', values='value', aggfunc='first')[runs]
    unmoved = z[z.abs().max(axis=1) < 0.005].index
    z = z[z.abs().max(axis=1) >= 0.005]
    o = t[~t['in_pathway'] & (t['label'] != '(no CDPM transformation moves it)')]
    o = o.pivot_table(index='label', columns='policy', values='value', aggfunc='first')[runs]
    o = o[o.abs().max(axis=1) >= 0.005]
    rows = [(*sector_of(lab), True, z.loc[lab]) for lab in z.abs().max(axis=1).sort_values(ascending=False).index]
    rows += [(*sector_of(lab), False, o.loc[lab]) for lab in o['all'].sort_values(ascending=False).index]
    groups = sorted({g for g, *_ in rows}, key=lambda g: ORDER.index(g) if g in ORDER else len(ORDER))
    keys, ticks, inside, outside = [], [], [], []
    nan = pd.Series(float('nan'), index=runs)
    for g in groups:
        keys.append(f'h:{g}')
        ticks.append(f'<b>{g}</b>')
        inside.append(nan)
        outside.append(nan)
        for gg, item, ins, vals in rows:
            if gg != g:
                continue
            keys.append(f'{"i" if ins else "o"}:{item}')
            item = item if len(item) < 62 else item[:59] + '…'
            ticks.append(f'<span style="color:{NDC if ins else GOV}">{item}</span>')
            inside.append(vals if ins else nan)
            outside.append(nan if ins else vals)
    zi, zo = pd.DataFrame(inside, index=keys), pd.DataFrame(outside, index=keys)
    x = [names[k] for k in runs]
    txt = lambda d: d.map(lambda v: '' if pd.isna(v) or abs(v) < 0.005 else f'{100 * v:.0f}%').to_numpy()  # noqa: E731
    fig = go.Figure()
    fig.add_trace(go.Heatmap(
        z=zi.clip(-1, 1).to_numpy(), x=x, y=keys, zmin=-1, zmax=1, xgap=2, ygap=2, text=txt(zi),
        texttemplate='%{text}', textfont=dict(family=MONO, size=11), showscale=False, hoverongaps=False,
        colorscale=[[0, '#B4532A'], [0.5, '#EFE9DC'], [1, NDC]], customdata=zi.to_numpy() * 100,
        hovertemplate=f'%{{x}}: %{{customdata:.1f}}% of the change {pw} makes<extra></extra>',
    ))  # fmt: skip
    fig.add_trace(go.Heatmap(
        z=zo.clip(0, 0.5).to_numpy(), x=x, y=keys, zmin=0, zmax=0.5, xgap=2, ygap=2, text=txt(zo),
        texttemplate='%{text}', textfont=dict(family=MONO, size=11), showscale=False, hoverongaps=False,
        colorscale=[[0, '#F1EEE6'], [1, GOV]], customdata=zo.to_numpy() * 100,
        hovertemplate='%{x}: changes its inputs by %{customdata:.1f}% of business as usual<extra></extra>',
    ))  # fmt: skip
    fig = layout(fig, 60 + 30 * len(keys), legend=False)
    fig.update_layout(margin=dict(t=40, b=50))
    fig.update_xaxes(side='top', tickfont=dict(family=FONT, size=11, color=TEXT))
    fig.update_yaxes(tickvals=keys, ticktext=ticks, tickfont=dict(family=FONT, size=11.5, color=TEXT),
                     gridcolor='rgba(0,0,0,0)', autorange='reversed')  # fmt: skip
    where = sorted({sector_of(lab)[0] for lab in unmoved}, key=lambda g: ORDER.index(g) if g in ORDER else len(ORDER))
    fig.add_annotation(x=0, y=0, xref='paper', yref='paper', yanchor='top', xanchor='left', align='left', yshift=-6,
                       showarrow=False, font=dict(size=11, color=LABEL),
                       text=f'+ {len(unmoved)} {pw} transformations that no fiscal policy moves:<br>'
                       + ', '.join(w.lower() for w in where))  # fmt: skip
    return fig


# --- costs, benefits, who pays ----------------------------------------------------------------------------------------


def classified(p: dict) -> pd.DataFrame:
    """CDPM's rows 2025-2041 with each row a cost or a benefit by its total (as the bridge's app). -> + kind_cb"""
    cb = p['costs_benefits']
    keys = ['run', 'kind', 'cb_type', 'type', 'cost_type', 'transformation', 'rule', 'who']
    tot = cb.groupby(keys, dropna=False)['value_busd'].transform('sum')
    return cb.assign(cb=['cost' if v < 0 else 'benefit' for v in tot])


def runs_for_cb(policies: list[str]) -> list[tuple[str, str]]:
    return [('pathway', 'pathway')] + [('alone', k) for k in policies + ['all']]


def cb_runs_chart(pw: str, cb: pd.DataFrame, names: dict, policies: list[str]) -> go.Figure:
    rows = []
    for kind, k in runs_for_cb(policies):
        d = cb[(cb['kind'] == kind) & (cb['run'] == k)]
        rows.append({
            'run': pw if k == 'pathway' else names[k],
            'Benefits': d.loc[d['cb'] == 'benefit', 'value_busd'].sum(),
            'Government': d.loc[(d['cb'] == 'cost') & (d['who'] == 'public'), 'value_busd'].sum(),
            'Households and firms': d.loc[(d['cb'] == 'cost') & (d['who'] == 'private'), 'value_busd'].sum(),
            'Society': d.loc[(d['cb'] == 'cost') & (d['who'] == 'society'), 'value_busd'].sum(),
        })  # fmt: skip
    t = pd.DataFrame(rows).set_index('run').iloc[::-1]
    fig = go.Figure()
    for col, c, nm in (('Benefits', BENEFIT, 'Benefits (savings, avoided damages)'),
                       ('Government', GOV, 'Costs: government'), ('Households and firms', PRIVATE,
                       'Costs: households and firms'), ('Society', SOCIETY, 'Costs: society')):  # fmt: skip
        if t[col].abs().sum() < 1e-6:
            continue
        fig.add_trace(go.Bar(y=t.index, x=t[col], orientation='h', name=nm, marker_color=c, width=0.55,
                             hovertemplate=f'{nm}: %{{x:+,.0f}} USD bn<extra>%{{y}}</extra>'))  # fmt: skip
    net = t.sum(axis=1)
    fig.add_trace(go.Scatter(y=t.index, x=net, mode='markers', name='Net',
                             marker=dict(symbol='diamond', size=11, color=TEXT, line=dict(color=SURFACE, width=2)),
                             hovertemplate='Net: %{x:+,.0f} USD bn<extra>%{y}</extra>'))  # fmt: skip
    fig = layout(fig, 90 + 48 * len(t))
    fig.update_layout(barmode='relative')
    fig.update_yaxes(tickfont=dict(family=FONT, size=12, color=TEXT), gridcolor='rgba(0,0,0,0)')
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=TEXT)
    return unit(fig, f'USD billion, 2025-{LAST_YEAR}, compared with business as usual (not discounted)', 'x')


# CDPM's cost-benefit types in seven groups for clients (cb_type -> group), with their colours
TYPE_GROUPS = {
    'fuel_cost': 'Fuel saved', 'consumer_savings': 'Fuel saved', 'sector_specific': 'Fuel saved',
    'gas_recovery_savings': 'Fuel saved', 'system_cost': 'Vehicles and travel',
    'technical_cost': 'Investment and running costs', 'technical_savings': 'Investment and running costs',
    'savings_opex': 'Investment and running costs', 'air_pollution': 'Health and cleaner air',
    'human_health': 'Health and cleaner air', 'congestion': 'Congestion', 'road_safety': 'Road safety',
}
OTHER_TYPE = 'Land, crops and nature'  # crops, livestock, ecosystems, land, water and other pollution, products
TYPE_COLORS = {'Fuel saved': '#B4532A', 'Vehicles and travel': '#E8955F', 'Investment and running costs': GOV,
               'Health and cleaner air': AIR, 'Congestion': '#7B5CD6', 'Road safety': ROAD, OTHER_TYPE: '#6E8B3D'}


def types_chart(pw: str, cb: pd.DataFrame, names: dict, policies: list[str]) -> go.Figure:
    """CDPM's costs and benefits of the pathway and of each policy alone, by type (user 2026-11-28: "see the costs
    and benefits of CDPM disaggregated by fiscal policy"): one row each, a bar per type (+ benefit, - cost), the net."""
    rows = {}
    for kind, k in runs_for_cb(policies):
        d = cb[(cb['kind'] == kind) & (cb['run'] == k)]
        g = d.assign(group=d['cb_type'].map(TYPE_GROUPS).fillna(OTHER_TYPE)).groupby('group')['value_busd'].sum()
        rows[pw if k == 'pathway' else names[k]] = g
    t = pd.DataFrame(rows).T.fillna(0.0).iloc[::-1]
    fig = go.Figure()
    for grp, c in TYPE_COLORS.items():
        if grp not in t or t[grp].abs().sum() < 1e-6:
            continue
        fig.add_trace(go.Bar(y=t.index, x=t[grp], orientation='h', name=grp, marker_color=c, width=0.55,
                             hovertemplate=f'{grp}: %{{x:+,.1f}} USD bn<extra>%{{y}}</extra>'))
    fig.add_trace(go.Scatter(y=t.index, x=t.sum(axis=1), mode='markers', name='Net',
                             marker=dict(symbol='diamond', size=11, color=TEXT, line=dict(color=SURFACE, width=2)),
                             hovertemplate='Net: %{x:+,.1f} USD bn<extra>%{y}</extra>'))
    fig = layout(fig, 90 + 48 * len(t))
    fig.update_layout(barmode='relative')
    fig.update_yaxes(tickfont=dict(family=FONT, size=12, color=TEXT), gridcolor='rgba(0,0,0,0)')
    fig.update_xaxes(showgrid=True, gridcolor=GRID, zeroline=True, zerolinecolor=TEXT)
    return unit(fig, f'USD billion, 2025-{LAST_YEAR}, compared with business as usual (+ benefit, - cost)', 'x')


def cb_years_chart(pw: str, cb: pd.DataFrame, k: str, names: dict) -> go.Figure:
    panels = (('pathway', 'pathway', pw), ('alone', k, names[k]))
    fig = make_subplots(
        rows=1, cols=2, shared_yaxes=True, horizontal_spacing=0.04, subplot_titles=[t for *_, t in panels]
    )
    for j, (kind, run, _) in enumerate(panels, start=1):
        d = cb[(cb['kind'] == kind) & (cb['run'] == run)]
        parts = {
            'Benefits': d[d['cb'] == 'benefit'].groupby('year')['value_busd'].sum(),
            'Costs: government': d[(d['cb'] == 'cost') & (d['who'] == 'public')].groupby('year')['value_busd'].sum(),
            'Costs: households and firms': d[(d['cb'] == 'cost') & (d['who'] == 'private')].groupby('year')[
                'value_busd'].sum(),
        }  # fmt: skip
        for (name, s), c in zip(parts.items(), (BENEFIT, GOV, PRIVATE), strict=True):
            fig.add_trace(go.Bar(x=s.index, y=s.values, name=name, marker_color=c, showlegend=j == 1, legendgroup=name,
                                 hovertemplate=f'{name}: %{{y:+,.1f}} USD bn<extra></extra>'), row=1, col=j)  # fmt: skip
        net = sum(parts.values())
        fig.add_trace(go.Scatter(x=net.index, y=net.values, name='Net', mode='lines', line=dict(color=TEXT, width=2),
                                 showlegend=j == 1, legendgroup='net',
                                 hovertemplate='Net: %{y:+,.1f} USD bn<extra></extra>'), row=1, col=j)  # fmt: skip
    fig = layout(fig, 360, top=76)
    fig.update_layout(barmode='relative', hovermode='x unified')
    for a in fig.layout.annotations:
        a.font = dict(family=FONT, size=13, color=TEXT)
    return unit(fig, 'USD bn a year')


def split_chart(pw: str, cb: pd.DataFrame, names: dict, policies: list[str]) -> go.Figure:
    rows = []
    for kind, k in runs_for_cb(policies):
        d = cb[(cb['kind'] == kind) & (cb['run'] == k) & (cb['cb'] == 'cost')]
        g, pr = -d.loc[d['who'] == 'public', 'value_busd'].sum(), -d.loc[d['who'] == 'private', 'value_busd'].sum()
        tot = g + pr
        rows.append({'run': pw if k == 'pathway' else names[k], 'g': 100 * g / tot,
                     'p': 100 * pr / tot, 'G': g, 'P': pr})  # fmt: skip
    t = pd.DataFrame(rows).set_index('run').iloc[::-1]
    fig = go.Figure()
    for col, abs_col, c, nm in (('g', 'G', GOV, 'Government'), ('p', 'P', PRIVATE, 'Households and firms')):
        fig.add_trace(go.Bar(y=t.index, x=t[col], orientation='h', name=nm, marker_color=c, width=0.55,
                             text=[f'{v:.0f}% · {a:,.0f} bn' for v, a in zip(t[col], t[abs_col], strict=True)],
                             textposition='inside', insidetextanchor='middle', textfont=dict(color='#FFFFFF', size=11),
                             hovertemplate=f'{nm}: %{{x:.0f}}% of the costs<extra>%{{y}}</extra>'))  # fmt: skip
    fig = layout(fig, 90 + 46 * len(t))
    fig.update_layout(barmode='stack')
    fig.update_yaxes(tickfont=dict(family=FONT, size=12, color=TEXT), gridcolor='rgba(0,0,0,0)')
    fig.update_xaxes(range=[0, 100], ticksuffix='%')
    return unit(fig, f'Share of the costs 2025-{LAST_YEAR} (USD billion in the labels)', 'x')


# --- CPAT -------------------------------------------------------------------------------------------------------------


def cpat(p: dict, group: str) -> pd.DataFrame:
    e = p['cpat_economy']
    return e[e['group'] == group]


def gdp_chart(p: dict, names: dict, policies: list[str]) -> go.Figure:
    """All the policies at once, each in its colour, with the tool's line chart (click the legend to hide or show)."""
    g = cpat(p, 'key')
    g = g[g['indicator'] == 'real GDP, %']
    runs = policies + ['all']
    series = {names[k]: g[g['run'] == k].set_index('year')['value'].dropna() for k in runs}
    fig = rc.lines_by_pathway(series, {names[k]: POLICY_COLORS[k] for k in runs}, '% change from business as usual',
                              height=380, years=(2025, LAST_YEAR))  # fmt: skip
    fig.update_traces(hovertemplate='%{fullData.name}: %{y:+.2f}%<extra></extra>')
    fig.update_traces(line_width=3, selector=dict(name=names['all']))
    return under(fig)


def households_chart(p: dict, sample: str, names: dict, policies: list[str]) -> go.Figure:
    h = p['cpat_households']
    h = h[(h['sample'] == sample) & (h['part'] == 'Net effect')]
    fig = go.Figure()
    for k in policies + ['all']:
        s = h[h['run'] == k].set_index('decile')['value']
        fig.add_trace(go.Bar(x=s.index, y=s.values, name=names[k], marker_color=POLICY_COLORS[k],
                             hovertemplate=f'{names[k]}, decile %{{x}}: %{{y:+.2f}}%<extra></extra>'))  # fmt: skip
    fig = layout(fig, 340)
    fig.update_layout(barmode='group', bargap=0.2, bargroupgap=0.04)
    fig.update_xaxes(tickvals=list(range(1, 11)), ticktext=['1<br>poorest', *map(str, range(2, 10)), '10<br>richest'])
    return unit(fig, '% of household spending, after the revenue is returned')


def parts_chart(p: dict, k: str, sample: str, names: dict) -> go.Figure:
    h = p['cpat_households']
    h = h[(h['sample'] == sample) & (h['run'] == k)].pivot_table(index='decile', columns='part', values='value')
    parts = {'Cost: fuels (direct)': COST_FUEL, 'Cost: other goods (indirect)': COST_OTHER,
             'Gain: labor tax cuts': USES['Labor tax cuts'], 'Gain: public investment': USES['Public investment'],
             'Gain: public goods and services': USES['Public goods and services'],
             'Gain: transfers': USES['Transfers to households']}  # fmt: skip
    fig = go.Figure()
    for part, c in parts.items():
        if part in h and h[part].abs().sum() > 1e-6:
            fig.add_trace(go.Bar(x=h.index, y=h[part], name=part, marker_color=c,
                                 hovertemplate=f'{part}: %{{y:+.2f}}%<extra>decile %{{x}}</extra>'))  # fmt: skip
    fig.add_trace(go.Scatter(x=h.index, y=h['Net effect'], name='Net effect', mode='lines+markers',
                             line=dict(color=TEXT, width=2), marker=dict(size=8, line=dict(color=SURFACE, width=2)),
                             hovertemplate='Net: %{y:+.2f}%<extra>decile %{x}</extra>'))  # fmt: skip
    fig = layout(fig, 360)
    fig.update_layout(barmode='relative')
    fig.update_xaxes(tickvals=list(range(1, 11)), ticktext=['1<br>poorest', *map(str, range(2, 10)), '10<br>richest'])
    return unit(fig, f'{names[k]}: % of household spending')


def gini_chart(p: dict, sample: str, names: dict, policies: list[str]) -> go.Figure:
    g = p['cpat_inequality']
    g = g[g['sample'] == sample].pivot_table(index='run', columns='indicator', values='value')
    g = g.loc[[k for k in policies + ['all']][::-1]]
    y = [names[k] for k in g.index]
    fig = go.Figure()
    for k, lab in zip(g.index, y, strict=True):
        xs = [100 * g.loc[k, c] for c in ('Gini before', 'Gini after the price changes', 'Gini after recycling')]
        fig.add_trace(go.Scatter(x=xs, y=[lab] * 3, mode='lines', line=dict(color=GRID, width=3), showlegend=False,
                                 hoverinfo='skip'))  # fmt: skip
    for col, sym, c, nm in (('Gini before', 'circle', BAU, 'Before the policy'),
                            ('Gini after the price changes', 'circle-open', TAX, 'After the price changes'),
                            ('Gini after recycling', 'diamond', TEXT, 'After the revenue is returned')):  # fmt: skip
        fig.add_trace(go.Scatter(x=100 * g[col], y=y, mode='markers', name=nm,
                                 marker=dict(symbol=sym, size=11, color=c, line=dict(color=c, width=2)),
                                 hovertemplate=f'{nm}: %{{x:.2f}}<extra>%{{y}}</extra>'))  # fmt: skip
    for k, lab in zip(g.index, y, strict=True):
        d = g.loc[k, 'change after recycling, points']
        fig.add_annotation(y=lab, x=100 * g[['Gini before', 'Gini after the price changes', 'Gini after recycling']].max(
            axis=None), text=f'{d:+.2f} points', showarrow=False, xanchor='left', xshift=10,
            font=dict(size=11, color=TEXT))  # fmt: skip
    fig = layout(fig, 90 + 44 * len(g))
    fig.update_layout(margin=dict(r=110))
    fig.update_yaxes(tickfont=dict(family=FONT, size=12, color=TEXT))
    return unit(fig, 'Gini index x 100 (lower = more equal)', 'x')


CAUSES = {'all': 'All causes', 'air': 'Cleaner air', 'road': 'Safer roads'}


def health_chart(p: dict, cause: str, names: dict, policies: list[str]) -> go.Figure:
    """Deaths avoided each year, one line per policy, with the tool's line chart (user 2026-11-27)."""
    c = cpat(p, 'co_benefit')
    cols = {'air': ['air pollution deaths averted'], 'road': ['road deaths averted']}
    cols['all'] = cols['air'] + cols['road']
    c = c[c['indicator'].isin(cols[cause])].groupby(['run', 'year'])['value'].sum()
    runs = policies + ['all']
    series = {names[k]: c.loc[k].loc[2025:LAST_YEAR] for k in runs}
    fig = rc.lines_by_pathway(series, {names[k]: POLICY_COLORS[k] for k in runs}, 'Deaths avoided a year',
                              height=360, years=(2025, LAST_YEAR))  # fmt: skip
    fig.update_traces(hovertemplate='%{fullData.name}: %{y:,.0f}<extra></extra>')
    fig.update_traces(line_width=3, selector=dict(name=names['all']))
    return under(fig)
