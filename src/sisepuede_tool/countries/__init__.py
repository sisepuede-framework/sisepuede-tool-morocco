"""Country packs: what is specific to one country, one folder per country.

    countries/<code>/country.yaml   name, languages, pathways, file names, parameters
    countries/<code>/...            the files it names (baseline, library, projects, ...)

One country is active per process, chosen where the tool is installed or
deployed, never by the user: the environment variable SSP_COUNTRY
(e.g. ``SSP_COUNTRY=morocco shiny run src/sisepuede_tool/app.py``) or
``sisepuede-tool --country morocco``. Without it the country is morocco.

Everything else in the tool is shared by every country; services and pages
read the active country's settings from ``active()``. See README.md.
"""

import dataclasses
import functools
import os
import pathlib
from typing import Any, Dict, List, Optional

import yaml

COUNTRIES_DIR = pathlib.Path(__file__).resolve().parent
ENV_VAR = "SSP_COUNTRY"
DEFAULT_COUNTRY = "morocco"


def available() -> List[str]:
    """Codes of the country folders that have a country.yaml."""
    return sorted(p.parent.name for p in COUNTRIES_DIR.glob("*/country.yaml"))


@dataclasses.dataclass(frozen=True)
class Country:
    code: str  # folder name, e.g. "egypt"
    dir: pathlib.Path
    settings: Dict[str, Any]

    def path(self, relative: str) -> pathlib.Path:
        """A file of the country folder."""
        return self.dir / relative

    def get(self, key: str, default: Any = None) -> Any:
        return self.settings.get(key, default)

    # identity
    @property
    def name(self) -> str:
        return self.settings["name"]

    @property
    def iso(self) -> str:
        return self.settings["iso"]

    @property
    def flag_svg(self) -> str:
        return self.path(self.settings.get("flag", "flag.svg")).read_text(encoding="utf-8").strip()

    # languages
    @property
    def languages(self) -> List[str]:
        return list(self.settings["languages"])

    @property
    def default_language(self) -> str:
        return self.settings.get("default_language", self.languages[0])

    # pages
    @property
    def hidden_pages(self) -> List[str]:
        """Pages kept out of the sidebar; the Projects page always, when there are no projects."""
        pages = list(self.settings.get("hidden_pages") or [])
        if not self.has_projects and "projects" not in pages:
            pages.append("projects")
        return pages

    # model years
    @property
    def last_year(self) -> Optional[int]:
        """The last year the model runs to (`last_year`); None: sisepuede's own
        time periods as they are (2015-2050). catalog_service.build_model_attributes."""
        y = self.settings.get("last_year")
        return int(y) if y is not None else None

    # interface colours (ui/theme.py); empty: the shared theme as it is
    @property
    def theme(self) -> Dict[str, str]:
        return dict(self.settings.get("theme") or {})

    # files
    @property
    def baseline_path(self) -> pathlib.Path:
        return self.path(self.settings["baseline"])

    @property
    def projects_path(self) -> Optional[pathlib.Path]:
        """The projects workbook; None when the country has no projects (`projects: null`)."""
        name = self.settings.get("projects")
        return self.path(name) if name else None

    @property
    def has_projects(self) -> bool:
        return self.projects_path is not None

    @property
    def cb_config_path(self) -> pathlib.Path:
        return self.path(self.settings["cb_config"])

    @property
    def transformer_catalog_path(self) -> pathlib.Path:
        return self.path(self.settings["transformer_catalog"])

    @property
    def tableau_prefix(self) -> str:
        return self.settings.get("tableau_prefix", self.code)

    # library and ready-made pathways
    @property
    def libraries(self) -> Dict[str, Dict[str, Any]]:
        return dict(self.settings.get("libraries") or {})

    def library_dir(self, source: str) -> pathlib.Path:
        return self.path(self.libraries[source]["dir"])

    @property
    def pathways(self) -> List[Dict[str, Any]]:
        return list(self.settings.get("pathways") or [])

    # sections read by one service each
    @property
    def jobs(self) -> Dict[str, Any]:
        return dict(self.settings.get("jobs") or {})

    @property
    def article6(self) -> Dict[str, Any]:
        return dict(self.settings.get("article6") or {})


def load(code: str) -> Country:
    """The country in countries/<code>/; ValueError if there is none."""
    code = (code or "").strip().lower()
    folder = COUNTRIES_DIR / code
    if not code or not (folder / "country.yaml").exists():
        raise ValueError(f"unknown country {code!r}: the countries are {', '.join(available())} "
                         f"(folders in {COUNTRIES_DIR} with a country.yaml)")
    with open(folder / "country.yaml", encoding="utf-8") as f:
        settings = yaml.safe_load(f) or {}
    return Country(code=code, dir=folder, settings=settings)


def requested(argv: Optional[List[str]] = None) -> str:
    """The country asked for: `--country <code>` / `--country=<code>` in argv,
    else $SSP_COUNTRY, else the default."""
    argv = list(argv or [])
    for i, arg in enumerate(argv):
        if arg == "--country" and i + 1 < len(argv):
            return argv[i + 1]
        if arg.startswith("--country="):
            return arg.split("=", 1)[1]
    return os.environ.get(ENV_VAR) or DEFAULT_COUNTRY


@functools.cache
def active() -> Country:
    """The country of this process ($SSP_COUNTRY, default morocco). Read once:
    set the variable before the tool is imported."""
    return load(requested())
