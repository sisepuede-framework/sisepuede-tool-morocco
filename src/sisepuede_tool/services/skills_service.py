"""Jobs and skills by transformation (Jobs & skills page): the jobs each
transformation demands per million USD invested, by economic sector; the jobs
the pathways' transformations demand each year; and the share of each
occupation, and of each skill or knowledge, in the current workforce and in
the workforce a transformation demands.

The tables are the Tableau exports of the jobs workbook, kept as they are, in
the country's jobs/data (country.yaml `jobs`), comma-separated UTF-8 or as
Tableau's crosstab download saves them (tab-separated UTF-16):

- jobs_per_musd_by_transformation.csv: Economic Sector, Ssp Sector, Column
  Label (the transformation; electricity split by generation technology),
  Jobs Per Musd (total jobs, direct and indirect, from the input-output model)
- jobs_over_time_detailed.csv: column_label, Pathway (LTS), Year,
  economic_sector, total_jobs (its other columns are not shown)
- occupations_values_by_transformation.csv: Transformation Label, Occupation
  Label, Measure Names (Value: the modelled jobs; SUM([Employed 2014])/1000:
  the employed in 2014, thousands, the same in every transformation),
  Measure Values; the occupations chart computes the shares as the workbook's
  table calculation does (percent of total: occupation_shares())
- skills_values_by_transformation.csv: Transformation Label, Domain, Element
  Name, Measure Names (Skill Weighted Jobs: today's workforce, 2014; Jobs
  Requiring: the modelled demand), Measure Values; the chart shows each
  element's percent of its domain's total (the workbook's table calculation)

Both exports hold values (jobs, employed), not shares: the charts compute the
shares as the workbook does, each value over the total of the rows shown.

Each export names the transformations its own way ("Heat pumps", "SCOE:
Switch to electricity for heat ..."). jobs/transformations.yaml says which
transformer each label is (code in transformer_catalog.yaml, and the
generation technology for the renewable electricity target), and load() adds
that as a KEY column, so the page filters every table the same way and names
each transformation as the Pathways page does (transformation_name).
"""

import functools
import pathlib
import re
from typing import Dict, List, Optional, Union

import pandas as pd
import yaml

from sisepuede_tool import config
from sisepuede_tool.services import emissions_service, i18n, jobs_service
from sisepuede_tool.services import transformer_metadata_service as tms
from sisepuede_tool.services.labels import clean_label, strip_subsector_prefix

DATA_DIR = jobs_service.DATA_DIR
CROSSWALK_FILE = jobs_service.JOBS_DIR / "transformations.yaml"

FILES = {
    "io": "jobs_per_musd_by_transformation.csv",
    "over_time": "jobs_over_time_detailed.csv",
    "occupations": "occupations_values_by_transformation.csv",
    "skills": "skills_values_by_transformation.csv",
}

KEY = "key"  # added by load(): the transformer code, "|technology" for the electricity split

# input-output table
IO_SECTOR = "Economic Sector"
IO_SSP = "Ssp Sector"
IO_TRANSFORMATION = "Column Label"
IO_VALUE = "Jobs Per Musd"

# jobs over time
OT_TRANSFORMATION = "column_label"
OT_PATHWAY = "Pathway"
OT_YEAR = "Year"
OT_SECTOR = "economic_sector"
OT_VALUE = "total_jobs"

# occupations and skills tables
TRANSFORMATION = "Transformation Label"
OCCUPATION = "Occupation Label"
DOMAIN = "Domain"
ELEMENT = "Element Name"
MEASURE = "Measure Names"
VALUE = "Measure Values"

LABEL_COLUMNS = {"io": IO_TRANSFORMATION, "over_time": OT_TRANSFORMATION, "occupations": TRANSFORMATION, "skills": TRANSFORMATION}

# the two measures, in the order the bars are drawn (current first), as the
# exports name them; the modelled demand is for 2035, although its name may say
# 2050 (the page says 2035: i18n skills.measures)
CURRENT = "Share of current force [2014]"
DEMAND = "Share of modeled demand [2050]"
MEASURES = (CURRENT, DEMAND)

# the exports' names of the measures, whatever year they carry -> CURRENT, DEMAND
# (one export says "Share of modeled demand [2035]", another "[2050]"); the
# occupations' values: the employed in 2014 (thousands) and the modelled jobs;
# the skills' values: today's workforce (Skill Weighted Jobs, proportional to
# the share of the current force) and the modelled demand (Jobs Requiring)
_MEASURE_NAMES = {
    r"^Share of current force \[\d{4}\]$": CURRENT, r"^Share of modeled demand \[\d{4}\]$": DEMAND,
    r"^SUM\(\[Employed \d{4}\]\)/1000$": CURRENT, r"^Value$": DEMAND,
    r"^Skill Weighted Jobs$": CURRENT, r"^Jobs Requiring$": DEMAND,
}


@functools.lru_cache(maxsize=1)
def crosswalk(path: Union[str, pathlib.Path] = CROSSWALK_FILE) -> Dict[str, dict]:
    """{workbook label: {code, technology?, group?}} (jobs/transformations.yaml)."""
    path = pathlib.Path(path)
    if not path.exists():
        return {}
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}


def key(label: str) -> str:
    """The transformation a workbook label is: its transformer code, plus
    '|technology' for a generation technology; the label itself if unknown."""
    entry = crosswalk().get(label)
    if not entry:
        return label
    return f"{entry['code']}|{entry['technology']}" if entry.get("technology") else entry["code"]


def read_export(path: Union[str, pathlib.Path]) -> pd.DataFrame:
    """A Tableau export as it is: comma-separated UTF-8, or tab-separated
    UTF-16 (Tableau's crosstab download, which starts with a byte-order mark)."""
    path = pathlib.Path(path)
    with open(path, "rb") as f:
        start = f.read(2)
    if start in (b"\xff\xfe", b"\xfe\xff"):
        return pd.read_csv(path, encoding="utf-16", sep="\t")
    with open(path, encoding="utf-8-sig") as f:
        first = f.readline()
    return pd.read_csv(path, encoding="utf-8-sig", sep="\t" if "\t" in first else ",")


@functools.lru_cache(maxsize=1)
def load(data_dir: Union[str, pathlib.Path] = DATA_DIR) -> Dict[str, pd.DataFrame]:
    """The tables in `data_dir` (keys of FILES; missing files left out), each
    with a KEY column (key() of its transformation label), and the measures
    named CURRENT and DEMAND whatever year the export puts in their names."""
    data_dir = pathlib.Path(data_dir)
    out = {}
    for k, f in FILES.items():
        if (data_dir / f).exists():
            df = read_export(data_dir / f)
            df[KEY] = df[LABEL_COLUMNS[k]].map(key)
            if MEASURE in df.columns:
                df[MEASURE] = df[MEASURE].replace(_MEASURE_NAMES, regex=True)
            out[k] = df
    return out


def slug(name: str) -> str:
    """'Solar PV' -> 'solar_pv' (i18n key)."""
    return re.sub(r"[^a-z0-9]+", "_", str(name).lower()).strip("_")


# ---------------------------------------------------------------------------
# Names, as the Pathways page shows them
# ---------------------------------------------------------------------------

@functools.lru_cache(maxsize=1)
def _catalog() -> dict:
    return tms.load_catalog()


def _code_tech(k: str):
    code, _, tech = k.partition("|")
    return code, tech or None


def transformer_name(code: str, lang: Optional[str] = None) -> str:
    """The transformer's name on the Pathways page: the catalog's (curated,
    else computed), translated, without its 'AGRC: ' prefix."""
    card = tms.get_card(code, _catalog())
    return strip_subsector_prefix(clean_label(i18n.td("transformers", code, "name", card["name"], lang)))


def technology_name(tech: str, lang: Optional[str] = None) -> str:
    return i18n.t(f"skills.technologies.{slug(tech)}", lang, default=tech)


def transformation_name(k: str, lang: Optional[str] = None, short: bool = False) -> str:
    """Name of a key(): the transformer's, and for a generation technology
    'Renewable electricity target: Solar PV' (`short`: 'Solar PV' only)."""
    code, tech = _code_tech(k)
    if not code.startswith("TFR:"):
        return k
    if tech is None:
        return transformer_name(code, lang)
    tech_name = technology_name(tech, lang)
    return tech_name if short else f"{transformer_name(code, lang)}: {tech_name}"


def group(k: str) -> str:
    """Subsector a key() is shown under (abv, as subsectors.<abv>): the
    transformer's, unless transformations.yaml gives another (a cross-sector
    PFLO transformer goes where it acts)."""
    code, _ = _code_tech(k)
    for entry in crosswalk().values():
        if entry["code"] == code and entry.get("group"):
            return entry["group"]
    parts = code.split(":")
    return parts[1].lower() if len(parts) > 2 else ""


def group_name(abv: str, lang: Optional[str] = None) -> str:
    return i18n.t(f"subsectors.{abv}", lang, default=abv.upper())


def sector(k: str) -> str:
    """Sector of a key() (emissions_service names: Energy, IPPU, AFOLU,
    Circular Economy), from its group()."""
    return emissions_service.sector_of(group(k))


def sector_name(s: str, lang: Optional[str] = None) -> str:
    return i18n.t(f"sectors.{s.lower().replace(' ', '_')}", lang, default=s)


def by_sector(keys, lang: Optional[str] = None) -> List[str]:
    """Keys by sector (the app's sector order), each sector's in ordered() order."""
    keys = ordered(keys, lang)
    sectors = [s for s in emissions_service.SECTOR_ORDER if any(sector(k) == s for k in keys)]
    sectors += sorted({sector(k) for k in keys} - set(sectors))
    return [k for s in sectors for k in keys if sector(k) == s]


def ordered(keys, lang: Optional[str] = None) -> List[str]:
    """Keys by subsector (subsector names in alphabetical order), then by name
    (a transformer's generation technologies by theirs)."""
    keys = list(dict.fromkeys(keys))
    groups = sorted({group(k) for k in keys}, key=lambda g: group_name(g, lang).lower())

    def within(k):
        code, tech = _code_tech(k)
        return (transformation_name(code, lang).lower(), technology_name(tech, lang).lower() if tech else "")

    return [k for g in groups for k in sorted((k for k in keys if group(k) == g), key=within)]


def choices(keys, lang: Optional[str] = None, first: Optional[Dict[str, str]] = None) -> dict:
    """Select choices grouped by subsector: {subsector name: {key: name}},
    after `first` (e.g. {"": "All transformations"})."""
    out = dict(first or {})
    for k in ordered(keys, lang):
        out.setdefault(group_name(group(k), lang), {})[k] = transformation_name(k, lang)
    return out


# ---------------------------------------------------------------------------
# The charts' tables
# ---------------------------------------------------------------------------

def transformations(data: Dict[str, pd.DataFrame], table: Optional[str] = None) -> List[str]:
    """Keys of the transformations of `table` (default: occupations and
    skills), in the data's order."""
    tables = (table,) if table else ("occupations", "skills")
    return list(dict.fromkeys(k for t in tables if t in data for k in data[t][KEY]))


def domains(data: Dict[str, pd.DataFrame]) -> List[str]:
    return list(dict.fromkeys(data["skills"][DOMAIN])) if "skills" in data else []


def shares(df: pd.DataFrame, item: str, transformation: Optional[str] = None, domain: Optional[str] = None,
           measures=MEASURES, of_total: bool = False) -> pd.DataFrame:
    """The shares of `item` (OCCUPATION or ELEMENT), wide: a row per item, a
    column per measure in `measures` (MEASURES order), largest first by the
    last one (the demand when both are shown).

    `transformation` (a key()) None: every transformation, their values added
    up. `of_total`: each measure as a share of its total over the rows kept
    (the skills: the workbook shows each element as a percent of its domain's
    total, the transformations picked)."""
    d = df if transformation is None else df[df[KEY] == transformation]
    if domain is not None:
        d = d[d[DOMAIN] == domain]
    measures = [m for m in MEASURES if m in measures]
    wide = d.pivot_table(index=item, columns=MEASURE, values=VALUE, aggfunc="sum").reindex(columns=measures).fillna(0.0)
    if wide.empty or not measures:
        return wide
    if of_total:
        totals = wide.sum()
        wide = wide.div(totals.where(totals != 0))
    last = measures[-1]
    return wide.sort_values([last] + [m for m in measures if m != last], ascending=False)


def years(df: pd.DataFrame) -> List[int]:
    """The years of the jobs over time table, in order."""
    return sorted(int(y) for y in df[OT_YEAR].unique())


def jobs_over_time(df: pd.DataFrame, transformation: Optional[str] = None, pathway: Optional[str] = None,
                   first: Optional[int] = None, last: Optional[int] = None) -> pd.DataFrame:
    """Jobs by pathway, year and economic sector ([pathway, year, series,
    value]) of one transformation (a key()), or all added up (None); of one
    pathway (`pathway`, as the data names it) or all; the years `first` to
    `last` (both included; None: from the first, to the last)."""
    d = df if transformation is None else df[df[KEY] == transformation]
    if pathway is not None:
        d = d[d[OT_PATHWAY] == pathway]
    if first is not None:
        d = d[d[OT_YEAR] >= first]
    if last is not None:
        d = d[d[OT_YEAR] <= last]
    out = d.groupby([OT_PATHWAY, OT_YEAR, OT_SECTOR], as_index=False)[OT_VALUE].sum()
    return out.rename(columns={OT_PATHWAY: "pathway", OT_YEAR: "year", OT_SECTOR: "series", OT_VALUE: "value"})


def occupation_shares(occupations: pd.DataFrame, transformation: Optional[str] = None) -> pd.DataFrame:
    """The occupations' shares as the workbook's table calculation gives them
    (percent of total): each occupation's employed in 2014 (CURRENT) and
    modelled jobs (DEMAND, the Value) over the total of the occupations, of
    one transformation (a key()) or of all of them, their values added up
    first (None). Wide like shares(); 0 where a measure's total is 0."""
    return shares(occupations, OCCUPATION, transformation, of_total=True).fillna(0.0)


def occupation_jobs(occupations: pd.DataFrame, transformation: Optional[str] = None) -> pd.DataFrame:
    """The occupations in jobs, wide like occupation_shares() (same rows):
    DEMAND the modelled jobs (the Value, added up over the transformations
    for all of them), CURRENT their total shared out as today's workforce is
    (the CURRENT share times that total). A phase-out's jobs are negative."""
    pct = occupation_shares(occupations, transformation)
    value = shares(occupations, OCCUPATION, transformation)[DEMAND].reindex(pct.index)
    return pd.DataFrame({CURRENT: pct[CURRENT] * value.sum(), DEMAND: value}, index=pct.index).rename_axis(pct.index.name)
