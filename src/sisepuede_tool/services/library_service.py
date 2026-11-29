"""Ready-made transformations shipped with the app ("library").

The library is the active country's (countries/<code>/country.yaml,
`libraries`): one folder of transformation_*.yaml per set, e.g. Morocco's
ssp_v2 set (countries/morocco/library/ssp_v2) with its strategy_definitions.csv,
from which the ready-made pathways are built.

Files are loaded one at a time so that one bad file (e.g. a transformer that
no longer exists in sisepuede) is reported instead of blocking the rest.
"""

import dataclasses
import hashlib
import json
import logging
import pathlib
from typing import Any, Callable, Dict, List, Optional

import pandas as pd
import sisepuede.transformers as trf
import yaml

from sisepuede_tool import countries
from sisepuede_tool.services import transformation_service

logger = logging.getLogger(__name__)

SOURCE_USER = "user"
SOURCE_NDC = "ndc"
SOURCE_LEP = "lep"
_LIBRARIES = countries.active().libraries
SOURCE_LABELS = {source: lib["label"] for source, lib in _LIBRARIES.items()}
# Last historical year of each ready-made pathway (StrategyEntry.base_year),
# from country.yaml. For Egypt the NDC is a policy from about 2018, the LEP one
# adopted now (2026 the last fixed year). NemoMod keeps the years up to it as history.
BASE_YEARS = {source: lib["base_year"] for source, lib in _LIBRARIES.items() if lib.get("base_year") is not None}


def library_dir(source: str) -> Optional[pathlib.Path]:
    """The folder of set `source`; None when the country has no such set."""
    return countries.active().library_dir(source) if source in _LIBRARIES else None


def default_library_dir() -> Optional[pathlib.Path]:
    return library_dir(SOURCE_NDC)


def lep_library_dir() -> Optional[pathlib.Path]:
    return library_dir(SOURCE_LEP)


@dataclasses.dataclass
class LibraryItem:
    code: str
    name: str
    transformer_code: str
    config: dict
    path: pathlib.Path
    source: str = SOURCE_NDC
    citations: List[str] = dataclasses.field(default_factory=list)
    error: Optional[str] = None  # set when it can't be used with the installed sisepuede

    @property
    def ok(self) -> bool:
        return self.error is None


def parse_citations(citations) -> List[str]:
    if not citations:
        return []
    if isinstance(citations, list):
        return [str(c).strip() for c in citations if str(c).strip()]
    return [c.strip() for c in str(citations).split("|") if c.strip()]


def load_library(dir_path=None, source: str = SOURCE_NDC) -> List[LibraryItem]:
    """Read every transformation_*.yaml in `dir_path` (default: the NDC set), without sisepuede.
    No folder (the country has no such set): no items."""
    dir_path = dir_path or default_library_dir()
    if dir_path is None:
        return []
    dir_path = pathlib.Path(dir_path)
    items = []
    for fp in sorted(dir_path.glob("transformation_*.yaml")):
        try:
            config = yaml.safe_load(fp.read_text()) or {}
            ident = config.get("identifiers") or {}
            code = ident["transformation_code"]
        except Exception as e:
            logger.warning("library file %s unreadable: %s", fp.name, e)
            continue
        items.append(
            LibraryItem(
                code=code,
                name=ident.get("transformation_name") or code,
                transformer_code=config.get("transformer"),
                config=config,
                path=fp,
                source=source,
                citations=parse_citations(config.get("citations")),
            )
        )
    return items


def load_lep_library() -> List[LibraryItem]:
    return load_library(lep_library_dir(), source=SOURCE_LEP)


def load_all_libraries() -> List[LibraryItem]:
    """Every set of the country, in country.yaml order (Egypt: NDC, then LEP)."""
    return [item for source in _LIBRARIES for item in load_library(library_dir(source), source=source)]


def pathway_codes(source: str) -> Optional[List[str]]:
    """Transformation codes of the ready-made pathway of set `source`, from its
    `pathway_codes` file (country.yaml); None when the pathway is the whole set."""
    name = (_LIBRARIES.get(source) or {}).get("pathway_codes")
    if not name:
        return None
    lines = (library_dir(source) / name).read_text().splitlines()
    return [x.strip() for x in lines if x.strip() and not x.startswith("#")]


def library_strategy(source: str, strategy_code: str) -> Dict[str, Any]:
    """A strategy of set `source`'s strategy_definitions.csv (country.yaml), by its
    strategy_code: {strategy_id, code, name, description, codes}; KeyError if absent."""
    name = (_LIBRARIES.get(source) or {}).get("strategy_definitions")
    if not name:
        raise KeyError(f"library set {source!r} has no strategy_definitions")
    df = pd.read_csv(library_dir(source) / name)
    row = df[df["strategy_code"] == strategy_code]
    if row.empty:
        raise KeyError(f"{strategy_code!r} is not in {source}/{name}")
    row = row.iloc[0]
    spec = str(row["transformation_specification"])
    return {
        "strategy_id": int(row["strategy_id"]), "code": strategy_code, "name": str(row["strategy"]),
        "description": "" if pd.isna(row.get("description")) else str(row["description"]),
        "codes": [c for c in spec.split("|") if c and c != "TX:BASE"],
    }


def lep_pathway_codes() -> List[str]:
    """Transformation codes of the LEP strategy (6005 PFLO:LEP): NDC and LEP items."""
    return pathway_codes(SOURCE_LEP) or []


def strip_set_prefix(name: str) -> str:
    """'NDC2.0 · ENTC: Clean hydrogen' -> 'ENTC: Clean hydrogen' (same for 'LEP · ')."""
    for label in SOURCE_LABELS.values():
        prefix = f"{label} · "
        if name and name.startswith(prefix):
            return name[len(prefix) :]
    return name


def build_library_transformations(
    items: List[LibraryItem], transformers_catalog: trf.TransformerKernels
) -> Dict[str, trf.Transformation]:
    """Build a sisepuede Transformation per usable item. Items whose
    transformer is missing or fails on construction get `error` set and are
    left out of the result."""
    available = set(transformers_catalog.all_tkernels)
    out = {}
    for item in items:
        if item.transformer_code not in available:
            item.error = f"transformer {item.transformer_code} is not in the installed sisepuede"
            continue
        try:
            out[item.code] = trf.Transformation(item.config, transformers_catalog)
        except Exception as e:
            item.error = f"{type(e).__name__}: {e}"
            logger.warning("library transformation %s failed: %s", item.code, e)
    return out


def signature(transformation: trf.Transformation) -> str:
    """What a transformation does, as sisepuede reads it (transformer, parameters,
    description, citations): equal signatures, same transformation. Parameters the
    transformer doesn't take are already left out by sisepuede. The name is not
    part of it: sisepuede renames a repeated name to "Transformation <id>", the id
    depending on the other transformations of the collection (Morocco's library
    repeats names), so it changes without an edit."""
    from sisepuede_tool.services import persistence_service

    config = persistence_service._transformation_to_config(transformation)
    config["identifiers"] = {"transformation_code": transformation.code}
    text = json.dumps(config, sort_keys=True, default=str, ensure_ascii=False)
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


# signatures of the shipped library (the same for every session of the process)
_SHIPPED: Dict[str, str] = {}


def shipped_signatures() -> Dict[str, str]:
    """code -> signature of each usable library transformation as shipped (filled
    when the library is first built)."""
    return dict(_SHIPPED)


def add_library_to_collection(
    transformations_obj: trf.Transformations,
    transformers_catalog: trf.TransformerKernels,
    items: Optional[List[LibraryItem]] = None,
    replace: Optional[Callable[[str, trf.Transformation], bool]] = None,
) -> List[LibraryItem]:
    """Load the library (default: NDC + LEP sets) into `transformations_obj`
    (once; existing codes are not overwritten, unless `replace(code, existing)` says
    so: a workspace's copy of a ready-made transformation after a data update).
    Returns all items, with `error` set on unusable ones."""
    items = load_all_libraries() if items is None else items
    built = build_library_transformations(items, transformers_catalog)
    if not _SHIPPED:
        _SHIPPED.update({code: signature(t) for code, t in built.items()})
    for code, transformation in built.items():
        existing = transformations_obj.dict_transformations.get(code)
        if existing is None or (replace is not None and replace(code, existing)):
            transformations_obj.dict_transformations[code] = transformation
    transformation_service.rebuild_attribute_table(transformations_obj)
    return items
