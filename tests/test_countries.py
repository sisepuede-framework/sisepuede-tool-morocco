"""Country packs (src/sisepuede_tool/countries): every pack is complete and consistent."""

import pathlib

import pandas as pd
import pytest
import yaml

from sisepuede_tool import countries
from sisepuede_tool.services import i18n
from sisepuede_tool.ui import shell_nav

ALL = countries.available()
_SHARED_I18N = pathlib.Path(i18n.__file__).resolve().parent.parent / "resources" / "i18n"


def test_morocco_is_a_country_and_the_default():
    assert "morocco" in ALL
    assert countries.DEFAULT_COUNTRY == "morocco"


def test_unknown_country_lists_the_known_ones():
    with pytest.raises(ValueError, match="morocco"):
        countries.load("atlantis")


def test_requested_country(monkeypatch):
    monkeypatch.delenv(countries.ENV_VAR, raising=False)
    assert countries.requested([]) == "morocco"
    assert countries.requested(["app", "--country", "atlantis"]) == "atlantis"
    assert countries.requested(["app", "--country=atlantis"]) == "atlantis"
    monkeypatch.setenv(countries.ENV_VAR, "atlantis")
    assert countries.requested([]) == "atlantis"
    assert countries.requested(["--country", "morocco"]) == "morocco"  # the option wins


@pytest.mark.parametrize("code", ALL)
def test_files_exist(code):
    c = countries.load(code)
    for path in (c.baseline_path, c.cb_config_path, c.transformer_catalog_path):
        assert path.exists(), path
    assert c.projects_path is None or c.projects_path.exists()  # projects: null = no projects
    assert c.flag_svg.startswith("<svg")
    assert c.name and c.iso


@pytest.mark.parametrize("code", ALL)
def test_languages_pages_and_tabs(code):
    c = countries.load(code)
    assert c.languages and set(c.languages) <= set(i18n.LANGUAGES)
    assert c.default_language in c.languages
    pages = {item.id for item in shell_nav.NAV_ITEMS}
    assert set(c.hidden_pages) <= pages
    if not c.has_projects:
        assert "projects" in c.hidden_pages


@pytest.mark.parametrize("code", ALL)
def test_libraries_and_pathways(code):
    c = countries.load(code)
    for source, lib in c.libraries.items():
        folder = c.library_dir(source)
        assert folder.is_dir(), folder
        assert lib.get("label"), source
        if lib.get("pathway_codes"):
            assert (folder / lib["pathway_codes"]).exists()
        if lib.get("strategy_definitions"):
            assert (folder / lib["strategy_definitions"]).exists()
    for p in c.pathways:
        assert p["library"] in c.libraries, p
        if p.get("strategy"):  # name, id and transformations from the set's strategy_definitions.csv
            df = pd.read_csv(c.library_dir(p["library"]) / c.libraries[p["library"]]["strategy_definitions"])
            assert p["strategy"] in set(df["strategy_code"]), p
        else:
            assert p["name"], p


@pytest.mark.parametrize("code", ALL)
def test_jobs_and_article6_settings(code):
    c = countries.load(code)
    jobs = c.jobs
    if not jobs:  # no Jobs data: the page must be hidden
        assert "jobs" in c.hidden_pages
        jobs = None
    data = c.path((jobs or {}).get("dir", "jobs")) / "data"
    if not (data / "occupations_by_transformation.csv").exists():  # no occupations/skills data: that page hidden too
        assert "skills" in c.hidden_pages
    inputs = c.path((jobs or {}).get("dir", "jobs")) / "inputs"
    for key in ("io_results", "population", "sector_shares") if jobs else ():
        assert (inputs / jobs[key]).exists(), (key, jobs[key])
    for key in ("years", "labor_force_participation", "unemployment_rate") if jobs else ():
        assert len(jobs[key]) == 2, key
    a6 = c.article6
    for key in ("groupings", "prices", "ranked", "ranked_aggregate", "mac_pathways"):
        assert a6.get(key) is not None, key
    # files of the country's own A6 folder (`dir`) must be there; targets and the
    # MAC file may be null while they are not in (Morocco: only the ranked charts)
    if a6.get("dir"):
        for key in ("groupings", "prices", "ranked", "ranked_aggregate", "targets", "mac"):
            if a6.get(key):
                assert (c.path(a6["dir"]) / a6[key]).exists(), (key, a6[key])
    if not a6.get("targets"):
        assert a6.get("ndc_last_year") is None  # no "after the NDC targets" band without targets
    if not a6.get("mac"):
        assert "mac" in c.hidden_pages


def _keys(path: pathlib.Path) -> set:
    with open(path, encoding="utf-8") as f:
        return set(i18n._flatten(yaml.load(f, Loader=yaml.BaseLoader) or {}))


@pytest.mark.parametrize("code", ALL)
def test_country_texts_do_not_repeat_shared_keys(code):
    c = countries.load(code)
    for lang in c.languages:
        shared = set().union(*(_keys(p) for p in (_SHARED_I18N / lang).glob("*.yaml")))
        for path in (c.dir / "i18n" / lang).glob("*.yaml"):
            assert not (_keys(path) & shared), (path, sorted(_keys(path) & shared)[:5])


def test_every_country_has_the_same_country_texts():
    """Texts that name the country: each pack has them all, in English at least."""
    sets = {code: _keys(countries.load(code).dir / "i18n" / "en" / "country.yaml") for code in ALL}
    first = next(iter(sets.values()))
    assert all(s == first for s in sets.values()), sets


@pytest.mark.parametrize("code", ALL)
def test_theme_colours(code):
    from sisepuede_tool.ui import theme

    theme.validate(countries.load(code).theme)  # only sidebar/accent/gold, as #RRGGBB


def test_theme_derives_the_interface_colours():
    from sisepuede_tool.ui import theme

    assert theme.css({}) is None  # no theme: the shared one, untouched (Egypt)
    v = theme.variables({"sidebar": "#5A1C1F", "accent": "#0E6B47", "gold": "#D1A84A"})
    assert v["--sidebar-bg"] == "#5A1C1F" and v["--accent"] == "#0E6B47" and v["--gold"] == "#D1A84A"
    assert v["--accent-soft"] == "rgba(14,107,71,0.08)"
    assert all(k in v for k in ("--sidebar-bg-2", "--sidebar-text", "--accent-hover", "--focus-ring"))
    with pytest.raises(ValueError):
        theme.validate({"sidebar": "red"})
    with pytest.raises(ValueError):
        theme.validate({"background": "#FFFFFF"})


def test_sources_are_complete():
    for code in ALL:
        c = countries.load(code)
        for name, src in (c.get("sources") or {}).items():
            assert src.get("repo") and src.get("path"), (code, name)
            assert c.path(name).exists(), (code, name)
