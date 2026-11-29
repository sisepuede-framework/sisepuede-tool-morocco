"""Fiscal policies page: services/fiscal_service.py and ui/components/fiscal_charts.py.

The results package is not in this repository (CPAT's real data): the chart test runs only where the active
country's package is found (countries/<country>/fiscal/, or $CPAT_BRIDGE_PACKAGE).
"""

import json

import pytest

from sisepuede_tool.services import fiscal_service as fs
from sisepuede_tool.ui.components import fiscal_charts as fc
from sisepuede_tool.ui.page_fiscal_policies import _names, _policies


def test_no_package_no_pathways(monkeypatch):
    monkeypatch.setenv(fs.ENV_VAR, "/nonexistent")
    fs.pathways.cache_clear()
    assert fs.pathways() == {}
    fs.pathways.cache_clear()


@pytest.mark.skipif(fs.folder() is None, reason="no package in the country's fiscal/ folder")
def test_every_chart_draws():
    fs.pathways.cache_clear()
    found = fs.pathways()
    assert found, "no package of the active country in the folder"
    for key, m in found.items():
        p = fs.load(key)
        assert m["last_year"] == fc.LAST_YEAR
        assert int(p["emissions"]["year"].max()) == fc.LAST_YEAR
        pw, names, pol = m["pathway"], _names(m), _policies(m)
        cb = fc.classified(p)
        figs = [fc.gdp_chart(p, names, pol), fc.gap_chart(pw, p, names, pol), fc.cb_runs_chart(pw, cb, names, pol),
                fc.split_chart(pw, cb, names, pol), fc.types_chart(pw, cb, names, pol)]
        for k in pol + ["all"]:
            figs += [fc.cb_years_chart(pw, cb, k, names), fc.parts_chart(p, k, "ove", names)]
            figs += [fc.subsector_chart(pw, p, k, y, names) for y in fc.YEARS]
        figs += [fc.heatmap_chart(pw, p, y, names, pol) for y in fc.YEARS]
        figs += [fc.health_chart(p, c, names, pol) for c in fc.CAUSES]
        figs += [f(p, s, names, pol) for s in fc.SAMPLES for f in (fc.households_chart, fc.gini_chart)]
        assert all(len(f.data) for f in figs), key
        for f in figs:  # what shinywidgets sends: strict JSON, no NaN
            json.dumps(fc.json_safe(f).to_dict(), allow_nan=False, default=lambda o: o.tolist())
