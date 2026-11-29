"""Shiny entrypoint. Pages are added milestone by milestone (see plan)."""

from shiny import App
import sys, os, os.path, pathlib


# SET SOME PATHS
PATH_CUR = pathlib.Path(os.path.abspath(__file__)).parents[0]
PATH_PAR = PATH_CUR.parents[0]
path_par = str(PATH_PAR)
# this file's own src/ first: with two copies of the repo, the one started is the
# one that runs, whatever copy the environment's `pip install -e .` points to
if path_par in sys.path:
    sys.path.remove(path_par)
sys.path.insert(0, path_par)

# try a temporary fix for posit cloud
# path_loc = pathlib.Path("/cloud/lib/venv/lib/python3.13/site-packages/sisepuede/julia")#/lock.pid")
# if path_loc.is_dir():
#     subprocess.run(['chmod', '-R', '755', str(path_loc)], check = True, )


from sisepuede_tool import countries

# the country pack (countries/<code>): `sisepuede-tool --country morocco`, or
# SSP_COUNTRY for `shiny run` and deployments; default morocco. Read once,
# before the rest of the tool loads.
os.environ[countries.ENV_VAR] = countries.requested(sys.argv)
countries.active()  # an unknown country stops here, listing the known ones

from sisepuede_tool.ui.app_shell import app_ui, server
from sisepuede_tool.services import run_pool, workspace_service

# the model workers start with the app (the first alone, then the rest), so they
# are ready by the time someone runs a pathway; old workspaces go on a shared
# server (SSP_WORKSPACE_MAX_DAYS)
workspace_service.cleanup()
run_pool.pool().start()

import plotly

# full plotly.js for the chart export (resources/chart_export.js); the page's
# own copy is inside the widget bundle, out of reach
PLOTLY_JS_DIR = pathlib.Path(plotly.__file__).resolve().parent / "package_data"

app = App(app_ui, server, static_assets={"/vendor/plotly": PLOTLY_JS_DIR})


def main() -> None:
    from shiny import run_app

    run_app(app)


if __name__ == "__main__":
    main()
