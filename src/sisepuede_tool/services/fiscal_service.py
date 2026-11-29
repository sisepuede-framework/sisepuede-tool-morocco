"""Fiscal policies page: the results package of the CPAT-CDPM bridge.

The bridge (World Bank CPAT repository, `cpat_cdpm_bridge/`, `python -m cpat_bridge.package`) writes one folder per
pathway with the data behind every chart of the page: emissions, transformations, costs and benefits (CDPM) and the
economy, households, inequality and health (CPAT). The page is demonstrative: fixed scenarios on real data, not the
runs of the other pages.

The packages are copied into the country's folder, `countries/<country>/fiscal/<pathway>/` (each with its
`manifest.json`; copied from the bridge's `outputs/<iso>/package/`), and read like any other data file of the
country. They hold CPAT results on real data (edition Main): check with the CPAT team before they are published.
`$CPAT_BRIDGE_PACKAGE` points to another package folder instead. Only the packages of the active country are shown.
"""

import functools
import json
import os
import pathlib
from typing import Dict, Optional

import pandas as pd

from sisepuede_tool import config, countries

ENV_VAR = "CPAT_BRIDGE_PACKAGE"
FORMAT = 1  # the package format this page reads (the bridge's package.FORMAT)
TABLES = ("emissions", "transformations", "costs_benefits", "operators", "cpat_economy", "cpat_households",
          "cpat_inequality")


def folder() -> Optional[pathlib.Path]:
    """The package folder: $CPAT_BRIDGE_PACKAGE, else the country's `fiscal/` folder; None if missing."""
    path = pathlib.Path(os.environ.get(ENV_VAR) or config.COUNTRY.path("fiscal"))
    return path if path.is_dir() else None


@functools.cache
def pathways() -> Dict[str, dict]:
    """The packages of the active country, in the order of its pathways in country.yaml, then by name.
    -> {folder name: manifest}"""
    root = folder()
    if root is None:
        return {}
    iso = (countries.active().get("iso") or "").upper()
    found = {}
    for d in sorted(p for p in root.iterdir() if (p / "manifest.json").is_file()):
        m = json.loads((d / "manifest.json").read_text())
        if m.get("format") == FORMAT and (not iso or str(m.get("iso", "")).upper() in ("", iso)):
            found[d.name] = m
    order = [p.get("name") for p in countries.active().pathways]  # Egypt: NDC2.0, LEP (Morocco names none: by folder)
    return dict(sorted(found.items(), key=lambda kv: order.index(kv[1]["pathway"]) if kv[1]["pathway"] in order else len(order)))


@functools.cache
def load(key: str) -> dict:
    """One pathway's package. -> {table name: DataFrame, 'manifest': dict}"""
    d = folder() / key
    out = {n: pd.read_csv(d / f"{n}.csv", low_memory=False) for n in TABLES}
    out["manifest"] = pathways()[key]
    return out
