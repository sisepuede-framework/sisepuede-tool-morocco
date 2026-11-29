"""Pathways: the UI name for sisepuede Strategies.

A pathway is a `StrategyEntry` (strategy id > 0) whose `transformation_codes`
may be empty: an empty pathway is built as a baseline-only Strategy so it can
still be run and compared.

`Strategy` captures its transformations' functions when it is constructed
(`Strategy._initialize_function`), so after any transformation is added,
updated or removed every pathway must be rebuilt (`rebuild_pathways`);
otherwise a pathway would keep running the old parameters.

Several transformations of the same transformer can be in one pathway.
sisepuede applies them one after another in transformation-code order
(`strategy_service.resolve_application_order`); how they should combine is
not defined yet, so the UI shows that order and warns (tracker, section 5).
"""

import dataclasses
from collections import OrderedDict
from typing import Dict, Iterable, List, Optional, Tuple

import sisepuede.transformers as trf

from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool.services import ramp_service, strategy_service, transformation_service

BAU_STRATEGY_ID = 0
PathwayMap = Dict[int, StrategyEntry]


##########################
#    BUILDING / EDITS    #
##########################


def build_pathway_strategy(
    strategy_id: int,
    transformation_codes: List[str],
    transformations_obj: trf.Transformations,
    name: str,
    description: str = "",
) -> trf.Strategy:
    codes = [c for c in transformation_codes if c != transformations_obj.code_baseline]
    if strategy_id == BAU_STRATEGY_ID:
        return strategy_service.build_baseline_strategy(transformations_obj)
    return strategy_service.build_strategy(
        strategy_id,
        codes or [transformations_obj.code_baseline],
        transformations_obj,
        name=name,
        description=description,
    )


def _description(entry: StrategyEntry) -> str:
    # Strategy only has .description when it was passed in dict_attributes
    return getattr(entry.strategy, "description", "") or ""


def _entry(strategy_id, codes, transformations_obj, name, description="", base_year: Optional[int] = None) -> StrategyEntry:
    strategy = build_pathway_strategy(strategy_id, codes, transformations_obj, name, description)
    return StrategyEntry(strategy=strategy, transformation_codes=list(codes), base_year=base_year)


def pathway_ids(pathways: PathwayMap) -> List[int]:
    """User pathways (BAU excluded), in creation order."""
    return [sid for sid in pathways if sid != BAU_STRATEGY_ID]


def pathway_codes(entry: StrategyEntry, transformations_obj: trf.Transformations) -> List[str]:
    return [c for c in entry.transformation_codes if c != transformations_obj.code_baseline]


def create_pathway(
    pathways: PathwayMap,
    transformations_obj: trf.Transformations,
    name: str,
    copy_from: Optional[int] = None,
    description: str = "",
    strategy_id: Optional[int] = None,
) -> Tuple[PathwayMap, int]:
    """A new pathway; its id is `strategy_id` when given and free (a country's
    strategy keeps its id from strategy_definitions.csv), else the next free one."""
    name = (name or "").strip()
    if not name:
        raise ValueError("A pathway needs a name.")
    if any(e.strategy.name == name for sid, e in pathways.items() if sid != BAU_STRATEGY_ID):
        raise ValueError(f"A pathway named '{name}' already exists.")
    codes: List[str] = []
    base_year = None
    if copy_from is not None:
        codes = pathway_codes(pathways[copy_from], transformations_obj)
        base_year = pathways[copy_from].base_year
    if strategy_id is not None and strategy_id != BAU_STRATEGY_ID and strategy_id not in pathways:
        sid = int(strategy_id)
    else:
        sid = strategy_service.next_available_strategy_id(pathways.keys())
    out = dict(pathways)
    out[sid] = _entry(sid, codes, transformations_obj, name, description, base_year)
    return out, sid


def rename_pathway(pathways: PathwayMap, transformations_obj, sid: int, name: str) -> PathwayMap:
    name = (name or "").strip()
    if not name:
        raise ValueError("A pathway needs a name.")
    entry = pathways[sid]
    out = dict(pathways)
    out[sid] = _entry(sid, entry.transformation_codes, transformations_obj, name, _description(entry), entry.base_year)
    return out


def add_library_pathway(
    pathways: PathwayMap,
    transformations_obj,
    library_items,
    name: str = "NDC2.0",
    description: str = "",
    codes: Optional[Iterable[str]] = None,
    base_year: Optional[int] = None,
    strategy_id: Optional[int] = None,
) -> Tuple[PathwayMap, Optional[int]]:
    """Add a pathway holding the usable library transformations in `codes`
    (default: the NDC set), with last historical year `base_year`. Returns
    (pathways, None) if none is usable."""
    usable = {i.code for i in library_items if i.ok and i.code in transformations_obj.dict_transformations}
    if codes is None:
        codes = [i.code for i in library_items if getattr(i, "source", "ndc") == "ndc"]
    codes = [c for c in codes if c in usable]
    if not codes:
        return pathways, None
    out, sid = create_pathway(pathways, transformations_obj, name, description=description, strategy_id=strategy_id)
    out = set_pathway_codes(out, transformations_obj, sid, codes)
    return (set_base_year(out, sid, base_year) if base_year is not None else out), sid


def add_country_pathways(pathways: PathwayMap, transformations_obj, library_items) -> PathwayMap:
    """Add the active country's ready-made pathways (country.yaml `pathways`,
    in order), with the set's base year. Each holds a strategy of its set's
    strategy_definitions.csv (`strategy`: its code; id, name, description and
    transformations from the file), or the set's `pathway_codes`, or the whole set."""
    for spec in _country_pathway_specs(library_items):
        pathways, _ = add_library_pathway(pathways, transformations_obj, library_items, **spec)
    return pathways


def _country_pathway_specs(library_items) -> List[dict]:
    """The country's ready-made pathways (country.yaml `pathways`) as
    add_library_pathway arguments: name, description, codes, base_year, strategy_id."""
    from sisepuede_tool import countries
    from sisepuede_tool.services import library_service

    specs = []
    for p in countries.active().pathways:
        source = p["library"]
        strategy_id = None
        name, description = p.get("name"), p.get("description", "")
        if p.get("strategy"):
            s = library_service.library_strategy(source, p["strategy"])
            strategy_id, codes = s["strategy_id"], s["codes"]
            name, description = name or s["name"], description or s["description"]
        else:
            codes = library_service.pathway_codes(source)
            if codes is None:
                codes = [i.code for i in library_items if getattr(i, "source", None) == source]
        specs.append({"name": name, "description": description, "codes": codes,
                      "base_year": library_service.BASE_YEARS.get(source), "strategy_id": strategy_id})
    return specs


def refresh_country_pathways(pathways: PathwayMap, transformations_obj, library_items) -> PathwayMap:
    """The country's ready-made pathways as shipped now (after a data update):
    each is replaced by its current definition (found by its strategy id, or by
    name when it has none); the user's own pathways stay."""
    specs = _country_pathway_specs(library_items)
    ids = {s["strategy_id"] for s in specs if s["strategy_id"] is not None}
    names = {s["name"] for s in specs if s["strategy_id"] is None}
    out = {sid: e for sid, e in pathways.items()
           if sid == BAU_STRATEGY_ID or (sid not in ids and e.strategy.name not in names)}
    for spec in specs:
        out, _ = add_library_pathway(out, transformations_obj, library_items, **spec)
    return out


def delete_pathway(pathways: PathwayMap, sid: int) -> PathwayMap:
    if sid == BAU_STRATEGY_ID:
        raise ValueError("Business as usual cannot be removed.")
    out = dict(pathways)
    out.pop(sid, None)
    return out


def set_pathway_codes(pathways: PathwayMap, transformations_obj, sid: int, codes: Iterable[str]) -> PathwayMap:
    if sid == BAU_STRATEGY_ID:
        raise ValueError("Business as usual has no transformations.")
    entry = pathways[sid]
    codes = list(dict.fromkeys(c for c in codes if c != transformations_obj.code_baseline))
    out = dict(pathways)
    out[sid] = _entry(sid, codes, transformations_obj, entry.strategy.name, _description(entry), entry.base_year)
    return out


def set_base_year(pathways: PathwayMap, sid: int, year: Optional[int]) -> PathwayMap:
    """Set a pathway's last historical year (StrategyEntry.base_year); None = sisepuede's default."""
    if sid == BAU_STRATEGY_ID:
        raise ValueError("Business as usual keeps sisepuede's default base year.")
    out = dict(pathways)
    out[sid] = dataclasses.replace(pathways[sid], base_year=None if year is None else int(year))
    return out


def add_to_pathway(pathways: PathwayMap, transformations_obj, sid: int, code: str) -> PathwayMap:
    if code not in transformations_obj.dict_transformations:
        raise KeyError(f"Unknown transformation {code}")
    return set_pathway_codes(pathways, transformations_obj, sid, pathway_codes(pathways[sid], transformations_obj) + [code])


def remove_from_pathway(pathways: PathwayMap, transformations_obj, sid: int, code: str) -> PathwayMap:
    codes = [c for c in pathway_codes(pathways[sid], transformations_obj) if c != code]
    return set_pathway_codes(pathways, transformations_obj, sid, codes)


def rebuild_pathways(pathways: PathwayMap, transformations_obj: trf.Transformations) -> PathwayMap:
    """Rebuild every Strategy against the current transformations; codes that
    no longer exist are dropped from their pathway."""
    known = set(transformations_obj.dict_transformations)
    out = {}
    for sid, entry in pathways.items():
        codes = [c for c in entry.transformation_codes if c in known]
        out[sid] = _entry(sid, codes, transformations_obj, entry.strategy.name, _description(entry), entry.base_year)
    return out


def save_transformation(
    pathways: PathwayMap,
    transformations_obj: trf.Transformations,
    transformation: trf.Transformation,
) -> PathwayMap:
    """Add or replace a transformation and rebuild every pathway."""
    transformation_service.add_transformation(transformations_obj, transformation)
    return rebuild_pathways(pathways, transformations_obj)


def delete_transformation(pathways: PathwayMap, transformations_obj, code: str) -> PathwayMap:
    used = pathways_using(code, pathways)
    if used:
        names = ", ".join(pathways[s].strategy.name for s in used)
        raise ValueError(f"{code} is used in {names}. Remove it from those pathways first.")
    transformation_service.remove_transformation(transformations_obj, code)
    return rebuild_pathways(pathways, transformations_obj)


##########################
#        QUERIES         #
##########################


def pathways_using(code: str, pathways: PathwayMap) -> List[int]:
    return [sid for sid, e in pathways.items() if sid != BAU_STRATEGY_ID and code in e.transformation_codes]


def transformations_by_transformer(transformations_obj: trf.Transformations) -> Dict[str, List[str]]:
    """transformer code -> its transformation codes (code order)."""
    out: Dict[str, List[str]] = {}
    for code in sorted(transformations_obj.dict_transformations):
        if code == transformations_obj.code_baseline:
            continue
        t = transformations_obj.dict_transformations[code]
        out.setdefault(t.transformer_code, []).append(code)
    return out


def grouped_pathway(entry: StrategyEntry, transformations_obj) -> "OrderedDict[str, List[str]]":
    """Pathway contents by transformer, each list in sisepuede application
    order; transformers ordered by their first application."""
    order = strategy_service.resolve_application_order(pathway_codes(entry, transformations_obj), transformations_obj)
    groups: "OrderedDict[str, List[str]]" = OrderedDict()
    for code in order:
        t = transformations_obj.dict_transformations[code]
        groups.setdefault(t.transformer_code, []).append(code)
    return groups


def stacked_transformers(entry: StrategyEntry, transformations_obj) -> List[str]:
    """Transformers with more than one transformation in the pathway."""
    return [tfr for tfr, codes in grouped_pathway(entry, transformations_obj).items() if len(codes) > 1]


##########################
#        SUMMARIES       #
##########################


def magnitude_of(
    transformation: trf.Transformation, magnitude_param: Optional[str], default: Optional[float] = None
) -> Optional[float]:
    if magnitude_param is None:
        return None
    value = (transformation.dict_parameters or {}).get(magnitude_param, default)
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def format_magnitude(value: Optional[float]) -> str:
    if value is None:
        return "custom"
    if 0 <= value <= 1:
        pct = value * 100
        return f"{pct:.0f}%" if abs(pct - round(pct)) < 0.05 else f"{pct:.1f}%"
    return f"{value:g}"


def policy_ramp_of(transformation: trf.Transformation, years, default_ramp: Dict) -> ramp_service.PolicyRamp:
    ramp = (transformation.dict_parameters or {}).get("vec_implementation_ramp")
    if ramp is not None and not isinstance(ramp, dict):
        ramp = None  # a raw vector; describe with defaults
    return ramp_service.policy_from_ramp(ramp, years, default_ramp)


def summarize(
    transformation: trf.Transformation,
    magnitude_param: Optional[str],
    years,
    default_ramp: Dict,
    magnitude_default: Optional[float] = None,
) -> str:
    """'30% · 2026→2040 · S-curve'"""
    mag = format_magnitude(magnitude_of(transformation, magnitude_param, magnitude_default))
    return f"{mag} · {ramp_service.describe(policy_ramp_of(transformation, years, default_ramp))}"


def electricity_needs(
    entries: Iterable[StrategyEntry], transformations_obj: trf.Transformations, need_of
) -> Dict[str, List[str]]:
    """{'needed': [...], 'optional': [...]}: transformer codes used by the
    pathways, by whether they need the electricity dispatch. `need_of` maps a
    transformer code to 'needed' | 'optional' | 'not_needed'."""
    out: Dict[str, List[str]] = {"needed": [], "optional": []}
    seen = set()
    for entry in entries:
        for code in pathway_codes(entry, transformations_obj):
            t = transformations_obj.dict_transformations.get(code)
            if t is None or t.transformer_code in seen:
                continue
            seen.add(t.transformer_code)
            need = need_of(t.transformer_code)
            if need in out:
                out[need].append(t.transformer_code)
    return out
