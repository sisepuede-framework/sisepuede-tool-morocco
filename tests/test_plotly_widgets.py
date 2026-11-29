"""Every Plotly chart is responsive (follows the window's width), also those
with a height of their own (ui/components/plotly_widgets.py). A real widget
needs a Shiny session: a stand-in is converted here."""

import types

from shinywidgets import _as_widget

from sisepuede_tool.ui import app_shell  # noqa: F401  (sets it up, as the app does)
from sisepuede_tool.ui.components import plotly_widgets


def test_plotly_widgets_are_made_responsive(monkeypatch):
    assert _as_widget.AS_WIDGET_MAP["plotly"] is plotly_widgets._responsive_plotly
    made = types.SimpleNamespace(_config={"displaylogo": False})
    monkeypatch.setattr(plotly_widgets, "_ORIGINAL", lambda x: made)
    w = _as_widget.AS_WIDGET_MAP["plotly"](object())
    assert w._config == {"displaylogo": False, "responsive": True}
