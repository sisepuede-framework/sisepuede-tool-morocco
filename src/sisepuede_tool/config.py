"""Paths derived from the installed `sisepuede` package.

Resolved relative to wherever `sisepuede` is actually installed (editable or
not) rather than hardcoded to a specific environment, so the app works the
same in any conda/venv that has `sisepuede` installed.
"""

import os
import pathlib

import sisepuede

from sisepuede_tool import countries

SISEPUEDE_PACKAGE_DIR = pathlib.Path(sisepuede.__file__).resolve().parent
SISEPUEDE_TOOL_PACKAGE_DIR = pathlib.Path(__file__).resolve().parent
REPO_ROOT = SISEPUEDE_TOOL_PACKAGE_DIR.parent.parent

ATTRIBUTES_DIR = SISEPUEDE_PACKAGE_DIR / "attributes"
DEFAULT_CONFIG_PATH = SISEPUEDE_PACKAGE_DIR / "sisepuede_config.yaml"
JULIA_DIR = SISEPUEDE_PACKAGE_DIR / "julia"
NEMOMOD_REFERENCE_DIR = SISEPUEDE_PACKAGE_DIR / "ref" / "nemo_mod"

# Time NemoMod's solver gets for each optimization, in seconds. sisepuede's
# default (nemomod_solver_time_limit_seconds: 30) is sometimes too short for
# a pathway with an early base year on a busy machine: the solver stops with
# TIME_LIMIT and the electricity outputs come back as 0. A run that reaches
# OPTIMAL gives the same result with either limit. A country can set its own
# (country.yaml `nemomod_time_limit`; Mexico's Pathway 2.1 needs a bit over 300 s);
# SSP_NEMOMOD_TIME_LIMIT overrides both.
NEMOMOD_TIME_LIMIT_SECONDS = int(
    os.environ.get("SSP_NEMOMOD_TIME_LIMIT") or countries.active().get("nemomod_time_limit") or 300
)
# Threads HiGHS (NemoMod's solver) uses in each run. HiGHS's default takes half the
# cores per process; with several runs at once (services/run_pool.py) they compete
# and a solve can fail (OTHER_ERROR). The simplex sisepuede asks for is serial, so
# one thread costs a single run nothing. SSP_NEMOMOD_THREADS overrides it.
NEMOMOD_SOLVER_THREADS = int(os.environ.get("SSP_NEMOMOD_THREADS", "1"))

# the active country's files (countries/<code>/country.yaml)
COUNTRY = countries.active()
PROJECTS_XLSX_PATH = COUNTRY.projects_path  # None: the country has no projects (no Projects page or links)
PROJECTS_ENABLED = COUNTRY.has_projects
CB_CONFIG_XLSX_PATH = COUNTRY.cb_config_path
EXAMPLE_INPUT_PATH = COUNTRY.baseline_path
