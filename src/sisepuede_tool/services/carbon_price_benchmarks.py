"""Carbon price benchmarks for the Article 6 price box: World Bank Carbon
Pricing Dashboard prices (resources/carbon_pricing, built by
scripts/build_carbon_price_benchmarks.py).

Instrument prices are the World Bank's own. The medians (by region, income
group, carbon tax vs ETS) are the one figure computed here: per year, the
median over the instruments with a price that year, drawn only for years with
at least MIN_N of them (a "median" of one or two instruments is just those).
"""

import functools
import pathlib
from typing import Dict, List, Optional

import pandas as pd
import yaml

_DIR = pathlib.Path(__file__).resolve().parent.parent / "resources" / "carbon_pricing"

# the views of the panel, in order; instrument views list World Bank ids
PEERS = ["Tax_ZA", "Tax_MR", "Tax_NG", "Tax_IL"]  # priced MENA and Africa carbon taxes
MAJOR_ETS = ["ETS_EU", "ETS_UK", "ETS_CN", "ETS_KR"]
VIEWS = ["peers", "major_ets", "region", "income", "type"]
_GROUP_COLUMN = {"region": "region", "income": "income_group", "type": "type"}
MIN_N = 3
MAX_EXTRA = 3  # instruments the user can add to a view (drawn dotted)
# countries whose instruments get a status line (no price yet, or none listed)
STATUS_COUNTRIES = ["Morocco"]


@functools.lru_cache(maxsize=1)
def load() -> pd.DataFrame:
    """Long table: id, name, type, status, jurisdiction, region, income_group, year, price_usd."""
    return pd.read_csv(_DIR / "wb_carbon_prices.csv")


@functools.lru_cache(maxsize=1)
def instruments() -> pd.DataFrame:
    """Every instrument of the workbook (also those with no price): id, name, type, status, jurisdiction."""
    return pd.read_csv(_DIR / "wb_carbon_instruments.csv")


@functools.lru_cache(maxsize=1)
def meta() -> dict:
    return yaml.safe_load((_DIR / "meta.yaml").read_text(encoding="utf-8"))


def prices_date() -> str:
    """Date of the prices, ISO ("2026-04-01"), from the workbook's "Data last updated" line."""
    text = str(meta().get("prices_updated", "")).replace("Data last updated", "").strip()
    try:
        return pd.to_datetime(text).date().isoformat()
    except (ValueError, TypeError):
        return text


def names() -> Dict[str, str]:
    """{id: name} of the priced instruments, by name, for the instrument picker."""
    d = load().drop_duplicates("id").sort_values("name")
    return dict(zip(d["id"], d["name"]))


def instrument_series(ids: List[str]) -> Dict[str, pd.Series]:
    """{name: price by year} for the given ids, in that order (ids without a price are left out)."""
    d = load()
    out = {}
    for i in ids:
        g = d[d["id"] == i]
        if len(g):
            out[g["name"].iloc[0]] = g.set_index("year")["price_usd"].sort_index()
    return out


def median_series(view: str) -> Dict[str, pd.Series]:
    """{group: median price by year} for `view` in region / income / type, with
    the groups ordered by their latest median, highest first."""
    col = _GROUP_COLUMN[view]
    d = load().dropna(subset=["price_usd", col])
    med = d.groupby([col, "year"])["price_usd"].agg(["median", "count"]).reset_index()
    med = med[med["count"] >= MIN_N].rename(columns={"median": "price_usd"})
    out = {g: s.set_index("year")["price_usd"].sort_index() for g, s in med.groupby(col)}
    return dict(sorted(out.items(), key=lambda kv: -kv[1].iloc[-1]))


def too_few(view: str) -> List[str]:
    """Groups of `view` left out because no year has MIN_N priced instruments."""
    col = _GROUP_COLUMN[view]
    counts = load().groupby([col, "year"])["id"].nunique().groupby(level=0).max()
    return sorted(counts[counts < MIN_N].index)


def group_counts(view: str, year: Optional[int] = None) -> Dict[str, int]:
    """Number of priced instruments behind each median in `year` (default: latest)."""
    d = load()
    year = year or int(d["year"].max())
    d = d[d["year"] == year]
    return d.groupby(_GROUP_COLUMN[view])["id"].nunique().to_dict()


def series(view: str, extra: Optional[List[str]] = None) -> Dict[str, pd.Series]:
    """The lines of a view, plus any `extra` instrument ids the user added."""
    if view == "peers":
        out = instrument_series(PEERS)
    elif view == "major_ets":
        out = instrument_series(MAJOR_ETS)
    else:
        out = median_series(view)
    for name, s in instrument_series(list(extra or [])).items():
        out.setdefault(name, s)
    return out


def latest_table(lines: Dict[str, pd.Series]) -> pd.DataFrame:
    """Per line: latest year, its price and the change from the year before (NaN if none)."""
    rows = []
    for name, s in lines.items():
        s = s.dropna()
        if s.empty:
            continue
        year, price = int(s.index[-1]), float(s.iloc[-1])
        prev = s.get(year - 1)
        rows.append({"name": name, "year": year, "price_usd": price, "change": price - prev if prev is not None else float("nan")})
    return pd.DataFrame(rows, columns=["name", "year", "price_usd", "change"])


def status_lines(countries: List[str] = STATUS_COUNTRIES) -> List[dict]:
    """[{country, instruments: [(name, status)]}] for the given jurisdictions; empty list: none listed."""
    inst = instruments()
    return [
        {"country": c, "instruments": list(inst.loc[inst["jurisdiction"] == c, ["name", "status"]].itertuples(index=False, name=None))}
        for c in countries
    ]
