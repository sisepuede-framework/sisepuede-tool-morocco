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
  economic_sector, short_name (the technology: one per column_label, e.g.
  "Wind power"), technology_group (the chart's technologies: the largest
  as they are, the others "All other technologies (net)"), total_jobs (its
  other columns are not shown)
- occupations_change_2035_by_transformation_long.csv: Transformation Label,
  Occupation Label, Measure Names, Measure Values: for each transformation,
  and for all of them ("All transformations"), the net jobs it makes in 2035
  by occupation (Jobs 2035, modeled mix), the same total shared out as the
  2014 workforce is (Jobs 2035, 2014 mix), their difference, and the same as
  shares (%, pp). The chart shows these numbers as they are
  (occupation_shares(), occupation_jobs(), occupation_gap()); its other
  measures (Employed 2014 and 2035, Change vs 2014) are not shown.
- skills_values_by_transformation.csv: Transformation Label, Domain, Element
  Name, Measure Names (Skill Weighted Jobs: today's workforce, 2014; Jobs
  Requiring: the modelled demand), Measure Values; the chart shows each
  element's percent of its domain's total (the workbook's table calculation)

The skills export holds values (jobs), not shares: the chart computes the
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
    "occupations": "occupations_change_2035_by_transformation_long.csv",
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
OT_TECHNOLOGY = "technology_group"  # else (an export without it) short_name
OT_SHORT_NAME = "short_name"
OT_VALUE = "total_jobs"

# occupations and skills tables
TRANSFORMATION = "Transformation Label"
OCCUPATION = "Occupation Label"
DOMAIN = "Domain"
ELEMENT = "Element Name"
MEASURE = "Measure Names"
VALUE = "Measure Values"

# the occupations export's rows for every transformation together
ALL = "All transformations"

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
    r"^Skill Weighted Jobs$": CURRENT, r"^Jobs Requiring$": DEMAND,
}

# the occupations export's measures the chart shows (whatever years they name):
# the shares (%) and the jobs, today's mix (CURRENT), the modelled one (DEMAND)
# and their difference (GAP)
GAP = "Difference"
CURRENT_JOBS, DEMAND_JOBS, GAP_JOBS = "Jobs, today's mix", "Jobs, modeled mix", "Jobs, difference"
_OCCUPATION_MEASURES = {
    r"^Share of \d{4} workforce \(%\)$": CURRENT, r"^Share of jobs, modeled \(%\)$": DEMAND,
    r"^Share difference \(pp\)$": GAP,
    r"^Jobs \d{4}, \d{4} mix$": CURRENT_JOBS, r"^Jobs \d{4}, modeled mix$": DEMAND_JOBS,
    r"^Difference \(modeled - \d{4} mix\)$": GAP_JOBS,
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
    named CURRENT and DEMAND whatever year the export puts in their names (the
    occupations': the measures of _OCCUPATION_MEASURES; the others left out)."""
    data_dir = pathlib.Path(data_dir)
    out = {}
    for k, f in FILES.items():
        if (data_dir / f).exists():
            df = read_export(data_dir / f)
            if MEASURE in df.columns:
                names = _OCCUPATION_MEASURES if k == "occupations" else _MEASURE_NAMES
                df[MEASURE] = df[MEASURE].replace(names, regex=True)
                df = df[df[MEASURE].isin(set(names.values()))].reset_index(drop=True)
            df[KEY] = df[LABEL_COLUMNS[k]].map(key)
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
    return list(dict.fromkeys(k for t in tables if t in data for k in data[t][KEY] if k != ALL))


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
                   first: Optional[int] = None, last: Optional[int] = None, by: str = OT_SECTOR) -> pd.DataFrame:
    """Jobs by pathway, year and economic sector ([pathway, year, series,
    value]; `by` OT_TECHNOLOGY: by technology instead) of one transformation
    (a key()), or all added up (None); of one pathway (`pathway`, as the data
    names it) or all; the years `first` to `last` (both included; None: from
    the first, to the last)."""
    d = df if transformation is None else df[df[KEY] == transformation]
    if pathway is not None:
        d = d[d[OT_PATHWAY] == pathway]
    if first is not None:
        d = d[d[OT_YEAR] >= first]
    if last is not None:
        d = d[d[OT_YEAR] <= last]
    by = _column(d, by)
    out = d.groupby([OT_PATHWAY, OT_YEAR, by], as_index=False)[OT_VALUE].sum()
    return out.rename(columns={OT_PATHWAY: "pathway", OT_YEAR: "year", by: "series", OT_VALUE: "value"})


def _column(df: pd.DataFrame, by: str) -> str:
    return OT_SHORT_NAME if by == OT_TECHNOLOGY and OT_TECHNOLOGY not in df.columns else by


def technologies(df: pd.DataFrame) -> Dict[str, Optional[str]]:
    """{technology (technology_group): its transformation's key(), None for a
    group of several (e.g. "All other technologies (net)")}, in the app's
    order (by subsector, as ordered()), the groups of several last."""
    col = _column(df, OT_TECHNOLOGY)
    keys = {name: (s.iloc[0] if s.nunique() == 1 else None) for name, s in df.dropna(subset=[col]).groupby(col)[KEY]}
    rank = {k: i for i, k in enumerate(ordered({k for k in keys.values() if k is not None}))}
    return dict(sorted(keys.items(), key=lambda kv: (rank.get(kv[1], len(rank)), kv[0])))


def _occupations(occupations: pd.DataFrame, transformation: Optional[str], measures) -> pd.DataFrame:
    """The export's `measures` of one transformation (a key()), or its "All
    transformations" rows (None), wide: a row per occupation."""
    d = occupations[occupations[KEY] == (transformation or ALL)]
    return d.pivot_table(index=OCCUPATION, columns=MEASURE, values=VALUE, aggfunc="first").reindex(columns=list(measures))


def occupation_shares(occupations: pd.DataFrame, transformation: Optional[str] = None) -> pd.DataFrame:
    """The export's shares (fractions) of each occupation in the 2035 jobs at
    today's mix (CURRENT: its share of the 2014 workforce) and at the modelled
    mix (DEMAND), of one transformation (a key()) or of all of them (None: the
    export's "All transformations"); largest modelled share first. A phase-out's
    jobs are negative: an occupation that loses jobs while the total grows has
    a negative share."""
    wide = _occupations(occupations, transformation, MEASURES) / 100
    return wide.sort_values([DEMAND, CURRENT], ascending=False).fillna(0.0)


def occupation_jobs(occupations: pd.DataFrame, transformation: Optional[str] = None) -> pd.DataFrame:
    """The export's 2035 jobs of each occupation at today's mix (CURRENT) and
    at the modelled mix (DEMAND), wide like occupation_shares() (same rows)."""
    shown = occupation_shares(occupations, transformation)
    wide = _occupations(occupations, transformation, (CURRENT_JOBS, DEMAND_JOBS))
    return wide.rename(columns={CURRENT_JOBS: CURRENT, DEMAND_JOBS: DEMAND}).reindex(shown.index).fillna(0.0)


def occupation_names(occupations: pd.DataFrame) -> List[str]:
    """The occupations of the export, in its order."""
    return list(dict.fromkeys(occupations[OCCUPATION]))


def top_and_bottom(ordered: pd.Series, n: Optional[int]) -> pd.Series:
    """The first `n` and the last `n` of `ordered` (e.g. occupation_gap() sorted,
    largest gain first: the n largest gains and the n largest losses), in its
    order; all of it when `n` is falsy or 2n covers it."""
    if not n or 2 * n >= len(ordered):
        return ordered
    return pd.concat([ordered.iloc[:n], ordered.iloc[-n:]])


def occupation_gap(occupations: pd.DataFrame, transformation: Optional[str] = None, jobs: bool = False) -> pd.Series:
    """The export's difference, modelled mix minus today's, of each occupation:
    in share (a fraction; the export's pp / 100) or in jobs (`jobs`)."""
    gap = _occupations(occupations, transformation, (GAP_JOBS if jobs else GAP,)).iloc[:, 0]
    return (gap if jobs else gap / 100).fillna(0.0)
