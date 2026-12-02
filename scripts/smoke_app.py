"""Start the app, open it in a browser and visit every page, without anyone at the keyboard.

Used by the Windows check (.github/workflows/windows.yml) and handy on any
machine. It fails (exit code 1) when:

- the server doesn't start, or stops (e.g. an error while the app loads)
- the server log has a Python traceback
- the page loses its connection to the server
- a page shows a Shiny output error (not the "run a pathway first" messages)
- the browser reports a JavaScript error

and saves, in --out:

    server.log          what the server printed
    NN_<page>.png       a screenshot of each page
    report.json         the problems found (empty list: all good)

Needs Playwright with Chromium (`pip install playwright && python -m
playwright install chromium`). The app runs with --python (default: this
Python), so Playwright can live in another environment:

    python scripts/smoke_app.py --out logs/smoke
    python scripts/smoke_app.py --out logs/smoke --python /path/to/ssp_biomass_env/bin/python

The run workers start with the app as usual (one, no warm-up), so the first
time on a machine they install Julia in the background; run a pathway once
before (e.g. scripts/country_snapshot.py) so they aren't stopped halfway.
"""

import argparse
import json
import os
import pathlib
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = ROOT / "src" / "sisepuede_tool" / "app.py"

# the html element has this class while the server is computing
IDLE_JS = "() => window.Shiny && Shiny.shinyapp && Shiny.shinyapp.isConnected() " \
          "&& !document.documentElement.classList.contains('shiny-busy')"


def start_server(python: str, port: int, log_path: pathlib.Path) -> subprocess.Popen:
    env = {**os.environ, "SSP_RUN_WORKERS": "1", "SSP_RUN_WARMUP": "0", "PYTHONUNBUFFERED": "1"}
    kwargs = {}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    with open(log_path, "w", encoding="utf-8") as log:  # the server keeps its own copy of the handle
        return subprocess.Popen([python, "-m", "shiny", "run", "--port", str(port), str(APP)],
                                cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT, **kwargs)


def stop_server(proc: subprocess.Popen) -> None:
    """The server and its run workers."""
    if proc.poll() is not None:
        return
    if sys.platform == "win32":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True, check=False)
    else:
        os.killpg(proc.pid, signal.SIGINT)
        try:
            proc.wait(timeout=20)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
    proc.wait(timeout=30)


def wait_for_http(url: str, proc: subprocess.Popen, timeout: float) -> str:
    """'' when the page answers, otherwise why not."""
    t_end = time.time() + timeout
    while time.time() < t_end:
        if proc.poll() is not None:
            return f"the server stopped (exit code {proc.returncode}) before answering"
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return ""
        except (urllib.error.URLError, ConnectionError, TimeoutError):
            pass
        time.sleep(2)
    return f"no answer from {url} after {timeout:.0f} s"


def visit_pages(url: str, out: pathlib.Path, problems: list) -> None:
    from playwright.sync_api import sync_playwright

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: problems.append(f"JavaScript error: {e}"))
        page.on("console", lambda m: m.type == "error" and problems.append(f"console error: {m.text}"))

        page.goto(url)
        page.wait_for_function(IDLE_JS, timeout=180_000)
        pages = page.eval_on_selector_all(
            ".nav-item[data-nav]", "els => els.filter(e => e.offsetParent !== null).map(e => e.dataset.nav)")
        if not pages:
            problems.append("no pages in the sidebar")
        for i, nav in enumerate(pages, start=1):
            page.click(f".nav-item[data-nav='{nav}']")
            try:
                page.wait_for_timeout(500)
                page.wait_for_function(IDLE_JS, timeout=120_000)
                page.wait_for_timeout(1500)  # charts draw after the server is done
            except Exception as e:  # noqa: BLE001 - recorded, the next page may still work
                problems.append(f"{nav}: page didn't settle ({e.__class__.__name__})")
            page.screenshot(path=str(out / f"{i:02d}_{nav}.png"), full_page=True)
            errors = page.eval_on_selector_all(
                ".shiny-output-error:not(.shiny-output-error-validation):not(.shiny-output-error-shiny\\.silentexception)",
                "els => els.filter(e => e.offsetParent !== null).map(e => e.id + ': ' + e.innerText.slice(0, 300))")
            problems.extend(f"{nav}: output error {e}" for e in errors)
            if page.query_selector("#shiny-disconnected-overlay"):
                problems.append(f"{nav}: the page lost its connection to the server")
                break
            print(f"page  {nav}: {len(errors)} output error(s)", flush=True)
        browser.close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", required=True, type=pathlib.Path)
    parser.add_argument("--python", default=sys.executable, help="Python that runs the app")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--start-timeout", type=float, default=300, help="seconds for the server to answer")
    args = parser.parse_args()
    out: pathlib.Path = args.out
    out.mkdir(parents=True, exist_ok=True)
    url = f"http://127.0.0.1:{args.port}/"
    log_path = out / "server.log"
    problems: list = []

    t0 = time.time()
    proc = start_server(args.python, args.port, log_path)
    try:
        why = wait_for_http(url, proc, args.start_timeout)
        if why:
            problems.append(why)
        else:
            print(f"server answered in {time.time() - t0:.0f} s", flush=True)
            visit_pages(url, out, problems)
            time.sleep(2)
            if proc.poll() is not None:
                problems.append(f"the server stopped (exit code {proc.returncode})")
    except Exception as e:  # noqa: BLE001 - reported like the rest
        problems.append(f"smoke test error: {e.__class__.__name__}: {e}")
    finally:
        stop_server(proc)

    log = log_path.read_text(encoding="utf-8", errors="replace")
    if "Traceback (most recent call last)" in log:
        problems.append("the server log has a traceback (server.log)")
    (out / "report.json").write_text(json.dumps(problems, indent=1), encoding="utf-8")
    for p in problems:
        print(f"FAIL  {p}")
    print(f"done: {out} ({len(problems)} problem(s))")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
