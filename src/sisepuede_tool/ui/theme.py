"""Interface colours by country, from three colours in country.yaml:

    theme:
      sidebar: "#5E1A1D"   # sidebar background (dark: its text is light)
      accent:  "#0B6B45"   # buttons, links, selected items, focus ring
      gold:    "#D1A84A"   # small highlights (step badges, done marks)

Every other interface colour is derived from those (sidebar text and hover
shades, the accent's hover and soft backgrounds) and written over
resources/theme.css's variables. A country without `theme` keeps the shared
theme exactly as it is (Egypt). Chart colours (pathways, sectors, fuels) are
not part of the theme: they mean the same in every country.
"""

import re
from typing import Dict, Optional

KEYS = ("sidebar", "accent", "gold")
_HEX = re.compile(r"#[0-9A-Fa-f]{6}")


def _rgb(hex_color: str):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _hex(rgb) -> str:
    return "#" + "".join(f"{max(0, min(255, round(c))):02X}" for c in rgb)


def _mix(a: str, b: str, t: float) -> str:
    """`a` moved a fraction `t` towards `b`."""
    ra, rb = _rgb(a), _rgb(b)
    return _hex([x + (y - x) * t for x, y in zip(ra, rb)])


def _alpha(c: str, a: float) -> str:
    r, g, b = _rgb(c)
    return f"rgba({r},{g},{b},{a})"


def validate(theme: Dict[str, str]) -> None:
    unknown = set(theme) - set(KEYS)
    if unknown:
        raise ValueError(f"country.yaml theme: unknown {sorted(unknown)} (known: {', '.join(KEYS)})")
    for k, v in theme.items():
        if not _HEX.fullmatch(str(v)):
            raise ValueError(f"country.yaml theme.{k}: {v!r} is not a #RRGGBB colour")


def variables(theme: Dict[str, str]) -> Dict[str, str]:
    """theme.css variables for the given colours (only those given)."""
    validate(theme)
    out = {}
    if "sidebar" in theme:
        s = theme["sidebar"]
        out.update({
            "--sidebar-bg": s,
            "--sidebar-bg-2": _mix(s, "#FFFFFF", 0.10),
            "--sidebar-text": _mix("#FFFFFF", s, 0.22),
            "--sidebar-text-active": _mix("#FFFFFF", s, 0.06),
            "--sidebar-muted": _mix("#FFFFFF", s, 0.45),
        })
    if "accent" in theme:
        a = theme["accent"]
        out.update({
            "--accent": a,
            "--accent-hover": _mix(a, "#000000", 0.28),
            "--accent-soft": _alpha(a, 0.08),
            "--accent-soft-2": _alpha(a, 0.14),
            "--focus-ring": _alpha(a, 0.30),
            "--success": a,
        })
    if "gold" in theme:
        out["--gold"] = theme["gold"]
    return out


def css(theme: Dict[str, str]) -> Optional[str]:
    """A :root rule over the shared theme; None when the country keeps it."""
    v = variables(theme)
    if not v:
        return None
    return ":root {\n" + "".join(f"  {k}: {val};\n" for k, val in v.items()) + "}\n"
