"""Every Plotly chart follows the window's width.

shinywidgets turns a figure into a widget (as_widget) and sets Plotly's
`responsive` config only for a chart that fills its container, not for one
with a height of its own (layout.height, as every chart of the tool has): such
a chart kept the width it was first drawn with, and a narrower window cut it
off on the right. responsive() makes every Plotly widget responsive: Plotly
redraws it at its container's width when the window is resized, and keeps its
height.
"""

from shinywidgets import _as_widget

_KEY = "plotly"


def _responsive_plotly(x):
    widget = _ORIGINAL(x)
    widget._config = {**(widget._config or {}), "responsive": True}
    return widget


_ORIGINAL = _as_widget.AS_WIDGET_MAP[_KEY]


def responsive() -> None:
    """Make every Plotly chart rendered from now on follow the window's width."""
    _as_widget.AS_WIDGET_MAP[_KEY] = _responsive_plotly
