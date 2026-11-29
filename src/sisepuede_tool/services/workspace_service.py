"""Workspace: a session's work kept on the server's disk, so a refresh (or a
closed tab, or a restarted app) doesn't lose it (docs/RUNS_PLAN.md).

One folder per workspace, under SSP_WORKSPACES_DIR (default <repo>/workspaces)
and the country:

    <root>/<country>/<id>/
      workspace.json                  baselines' names, default baseline, project links,
                                      custom projects, cards added, settings, and the
                                      version of the country's shipped data (data_version)
      library_shipped.json            signature of each ready-made transformation as shipped
                                      with that data (tells an edited copy from an old one)
      baselines/<baseline id>.csv.gz  validated baseline
      project/                        transformations and pathways, sisepuede's own format
                                      (persistence_service; loadable by sisepuede notebooks)
      runs/<pathway>__<baseline>/     input.csv.gz (pathway applied), output.csv.gz, run.json
      cb/<baseline id>/               cb.csv.gz, attr.csv.gz, tableau.csv.gz (costs & benefits)
      history.json                    the Run page's history

The browser keeps the id (app_shell); the id is a long random token, so one
person's workspace can't be guessed by another. Tables are CSV.gz with exact
float round-trip (no pickle: a workspace can be uploaded, and reading it must
not run code). Files are written to a temporary name and then moved, so a
reader never sees half a file.

Clearing a workspace (clear_runs) deletes its runs, their history and costs &
benefits; its baselines, pathways and settings stay. A workspace saved with
other shipped data is brought up to date when it opens (ui/workspace.py). A workspace is kept until
the user deletes it; on a shared server,
SSP_WORKSPACE_MAX_DAYS deletes those untouched for that many days.
"""

import datetime
import hashlib
import io
import json
import os
import pathlib
import re
import secrets
import shutil
import tempfile
import time
import zipfile
from typing import Any, Dict, List, Optional, Tuple

import pandas as pd

from sisepuede_tool import config, countries
from sisepuede_tool.models.baseline import BaselineDataset
from sisepuede_tool.models.run_result import RunResult

VERSION = 1
_ID = re.compile(r"[A-Za-z0-9_-]{16,64}")
# what an uploaded workspace may contain
_ALLOWED_SUFFIXES = (".json", ".csv", ".csv.gz", ".yaml", ".bib")
MAX_UPLOAD_BYTES = 2 * 1024**3  # uncompressed


def root() -> pathlib.Path:
    base = os.environ.get("SSP_WORKSPACES_DIR")
    return (pathlib.Path(base) if base else config.REPO_ROOT / "workspaces") / countries.active().code


def new_id() -> str:
    return secrets.token_urlsafe(24)


def valid_id(wid: Optional[str]) -> bool:
    return bool(wid) and bool(_ID.fullmatch(wid))


def path(wid: str) -> pathlib.Path:
    if not valid_id(wid):
        raise ValueError("invalid workspace id")
    return root() / wid


def exists(wid: Optional[str]) -> bool:
    return valid_id(wid) and (path(wid) / "workspace.json").exists()


def delete(wid: str) -> None:
    shutil.rmtree(path(wid), ignore_errors=True)


# ---------------------------------------------------------------------------
# files
# ---------------------------------------------------------------------------

def _atomic_write(fp: pathlib.Path, data: bytes) -> None:
    fp.parent.mkdir(parents=True, exist_ok=True)
    tmp = fp.with_name(f".{fp.name}.{secrets.token_hex(4)}.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, fp)


def _write_json(fp: pathlib.Path, obj: Any) -> None:
    _atomic_write(fp, json.dumps(obj, indent=1, default=str, ensure_ascii=False).encode("utf-8"))


def _read_json(fp: pathlib.Path, default=None):
    try:
        return json.loads(fp.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def _write_table(fp: pathlib.Path, df: pd.DataFrame) -> None:
    buf = io.BytesIO()
    df.to_csv(buf, index=False, compression={"method": "gzip", "mtime": 0})
    _atomic_write(fp, buf.getvalue())


def _read_table(fp: pathlib.Path) -> pd.DataFrame:
    return pd.read_csv(fp, float_precision="round_trip", low_memory=False)


def _touch(wid: str) -> None:
    fp = path(wid) / "workspace.json"
    data = _read_json(fp, {}) or {}
    data.update({"version": VERSION, "country": countries.active().code, "updated": _now()})
    data.setdefault("created", data["updated"])
    _write_json(fp, data)


def _now() -> str:
    return datetime.datetime.now().isoformat(timespec="seconds")


def _update(wid: str, **fields) -> None:
    fp = path(wid) / "workspace.json"
    data = _read_json(fp, {}) or {}
    data.update(fields)
    data.update({"version": VERSION, "country": countries.active().code, "updated": _now()})
    data.setdefault("created", data["updated"])
    _write_json(fp, data)


def create(wid: str) -> None:
    _update(wid, data_version=data_version())


# ---------------------------------------------------------------------------
# the country's shipped data (example baseline, library, cost factors)
# ---------------------------------------------------------------------------

SHIPPED_FILENAME = "library_shipped.json"
_DATA_VERSION: Optional[str] = None


def _shipped_files() -> List[pathlib.Path]:
    country = countries.active()
    files = [config.EXAMPLE_INPUT_PATH, config.CB_CONFIG_XLSX_PATH]
    for source in country.libraries:
        folder = country.library_dir(source)
        if folder is not None and folder.is_dir():
            files += sorted(fp for fp in folder.iterdir() if fp.is_file())
    return [fp for fp in files if fp is not None and fp.exists()]


def data_version() -> str:
    """Fingerprint of the country's shipped data: the example baseline, every file
    of its transformation library and the cost factors. It changes when the data is
    updated (scripts/update_country_data.py), and a workspace made with other data is
    brought up to date when it opens (ui/workspace.py)."""
    global _DATA_VERSION
    if _DATA_VERSION is None:
        h = hashlib.sha1()
        root_dir = countries.active().path(".")
        for fp in _shipped_files():
            try:
                h.update(str(fp.resolve().relative_to(root_dir.resolve())).encode())
            except ValueError:
                h.update(fp.name.encode())
            h.update(fp.read_bytes())
        _DATA_VERSION = h.hexdigest()[:12]
    return _DATA_VERSION


def has_current_data(wid: str) -> bool:
    """The workspace was saved with the country's current shipped data (a workspace
    from before data versions were recorded counts as not current)."""
    return (_read_json(path(wid) / "workspace.json", {}) or {}).get("data_version") == data_version()


def mark_current_data(wid: str) -> None:
    _update(wid, data_version=data_version())


def save_shipped(wid: str, signatures: Dict[str, str]) -> None:
    """How each ready-made transformation looked when shipped with the workspace's
    data (code -> signature, library_service.signature): on a data update, a
    workspace transformation still equal to it was not edited and is replaced."""
    fp = path(wid) / SHIPPED_FILENAME
    if _read_json(fp) != signatures:
        _write_json(fp, signatures)


def load_shipped(wid: str) -> Dict[str, str]:
    return _read_json(path(wid) / SHIPPED_FILENAME, {}) or {}


# ---------------------------------------------------------------------------
# saving (each part on its own, when it changes)
# ---------------------------------------------------------------------------

def save_baselines(wid: str, baselines: Dict[str, BaselineDataset], default_id: Optional[str]) -> None:
    folder = path(wid) / "baselines"
    meta = []
    for b in baselines.values():
        fp = folder / f"{b.id}.csv.gz"
        if not fp.exists():  # a baseline doesn't change once added
            _write_table(fp, b.df)
        meta.append({"id": b.id, "label": b.label, "region": b.region, "loaded_at": b.loaded_at.isoformat(),
                     "n_time_periods": b.n_time_periods, "interpolated_periods": list(b.interpolated_periods)})
    keep = {f"{b.id}.csv.gz" for b in baselines.values()}
    for fp in folder.glob("*.csv.gz") if folder.exists() else []:
        if fp.name not in keep:
            fp.unlink()
    _update(wid, baselines=meta, default_baseline_id=default_id)


def save_project(wid: str, transformations_obj, strategies_map) -> None:
    """Transformations and pathways, in sisepuede's format (replaced as a whole)."""
    from sisepuede_tool.services import persistence_service

    target = path(wid) / "project"
    tmp = path(wid) / f".project.{secrets.token_hex(4)}.tmp"
    persistence_service.export_transformations_dir(transformations_obj, strategies_map, tmp)
    old = path(wid) / f".project.{secrets.token_hex(4)}.old"
    if target.exists():
        os.replace(target, old)
    os.replace(tmp, target)
    shutil.rmtree(old, ignore_errors=True)
    _touch(wid)


def save_settings(wid: str, **settings) -> None:
    """project_links, selected_projects, custom_projects, results_custom_vars, ..."""
    _update(wid, **{"settings": {**(_read_json(path(wid) / "workspace.json", {}) or {}).get("settings", {}), **settings}})


def run_dir(wid: str, strategy_id: int, baseline_id: str) -> pathlib.Path:
    return path(wid) / "runs" / f"{int(strategy_id)}__{baseline_id}"


def write_run_input(folder, df_input: pd.DataFrame) -> None:
    """The pathway applied to the baseline (written when the run is submitted)."""
    folder = pathlib.Path(folder)
    for name in ("output.csv.gz", "run.json"):  # an earlier run of the same pathway x baseline
        (folder / name).unlink(missing_ok=True)
    _write_table(folder / "input.csv.gz", df_input)


def write_run_output(folder, result: RunResult, nemomod: bool, meta: Optional[dict] = None) -> None:
    """Written by the worker as soon as the run finishes."""
    folder = pathlib.Path(folder)
    if result.ok and result.df_output is not None:
        _write_table(folder / "output.csv.gz", result.df_output)
    _write_json(folder / "run.json", {
        "strategy_id": result.strategy_id, "baseline_id": result.baseline_id, "ok": result.ok, "error": result.error,
        "elapsed_seconds": result.elapsed_seconds, "nemomod": nemomod, "nemomod_status": result.nemomod_status,
        "base_year": result.base_year,
        "finished_at": (result.finished_at or datetime.datetime.now()).isoformat(),
        **(meta or {}),
    })


def clear_runs(wid: str) -> None:
    """Delete the runs, their history and the costs & benefits (computed
    from the runs); the baselines, pathways and settings stay."""
    shutil.rmtree(path(wid) / "runs", ignore_errors=True)
    shutil.rmtree(path(wid) / "cb", ignore_errors=True)
    (path(wid) / "history.json").unlink(missing_ok=True)
    _touch(wid)


def delete_run(wid: str, strategy_id: int, baseline_id: str) -> None:
    shutil.rmtree(run_dir(wid, strategy_id, baseline_id), ignore_errors=True)


def save_cb(wid: str, baseline_id: str, df_cb: pd.DataFrame, df_attr: pd.DataFrame,
            cb_data: Optional[pd.DataFrame]) -> None:
    folder = path(wid) / "cb" / baseline_id
    _write_table(folder / "cb.csv.gz", df_cb)
    _write_table(folder / "attr.csv.gz", df_attr)
    if cb_data is not None:
        _write_table(folder / "tableau.csv.gz", cb_data)


def delete_cb(wid: str, baseline_id: str) -> None:
    shutil.rmtree(path(wid) / "cb" / baseline_id, ignore_errors=True)


def save_history(wid: str, history: List[dict]) -> None:
    _write_json(path(wid) / "history.json", history)


# ---------------------------------------------------------------------------
# loading
# ---------------------------------------------------------------------------

def load_baselines(wid: str) -> Tuple[Dict[str, BaselineDataset], Optional[str]]:
    data = _read_json(path(wid) / "workspace.json", {}) or {}
    out = {}
    for m in data.get("baselines") or []:
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", str(m.get("id", ""))):
            continue
        fp = path(wid) / "baselines" / f"{m['id']}.csv.gz"
        if not fp.exists():
            continue
        out[m["id"]] = BaselineDataset(
            id=m["id"], label=m["label"], df=_read_table(fp), region=m["region"],
            loaded_at=datetime.datetime.fromisoformat(m["loaded_at"]), n_time_periods=m["n_time_periods"],
            interpolated_periods=list(m.get("interpolated_periods") or []),
        )
    default = data.get("default_baseline_id")
    return out, (default if default in out else next(iter(out), None))


class OutdatedWorkspace(Exception):
    """The workspace was saved with data the model no longer takes (e.g. a
    baseline to 2050 after the country's model moved to 2070)."""


def check_baselines(baselines: Dict[str, BaselineDataset], model_attributes) -> None:
    """OutdatedWorkspace unless every baseline has exactly the model's time periods."""
    from sisepuede.core.support_classes import TimePeriods

    want = set(TimePeriods(model_attributes).all_time_periods)
    for b in baselines.values():
        have = set(pd.to_numeric(b.df[model_attributes.dim_time_period], errors="coerce").dropna().astype(int))
        if have != want:
            raise OutdatedWorkspace(f"baseline {b.label!r} has {len(have)} time periods, the model {len(want)}")


def project_dir(wid: str) -> Optional[pathlib.Path]:
    fp = path(wid) / "project"
    return fp if (fp / "strategy_definitions.csv").exists() else None


def load_settings(wid: str) -> dict:
    return (_read_json(path(wid) / "workspace.json", {}) or {}).get("settings", {})


def load_runs(wid: str) -> Dict[Tuple[int, str], Tuple[RunResult, dict]]:
    """{(strategy_id, baseline_id): (RunResult, run.json)} of the finished runs."""
    out = {}
    folder = path(wid) / "runs"
    for d in sorted(folder.iterdir()) if folder.exists() else []:
        meta = _read_json(d / "run.json")
        if not meta or not (d / "input.csv.gz").exists():
            continue
        ok = bool(meta.get("ok")) and (d / "output.csv.gz").exists()
        r = RunResult(
            strategy_id=int(meta["strategy_id"]), baseline_id=meta["baseline_id"], ok=ok,
            df_input=_read_table(d / "input.csv.gz"), df_output=_read_table(d / "output.csv.gz") if ok else None,
            error=meta.get("error") if not ok else None, elapsed_seconds=float(meta.get("elapsed_seconds") or 0),
            nemomod_status=meta.get("nemomod_status"), base_year=meta.get("base_year"),
            finished_at=datetime.datetime.fromisoformat(meta["finished_at"]) if meta.get("finished_at") else None,
        )
        # saved before such runs counted as failed: electricity at 0 is not a result
        if r.ok and r.nemomod_failed:
            r.ok, r.df_output = False, None
        out[(r.strategy_id, r.baseline_id)] = (r, meta)
    return out


def load_cb(wid: str) -> Tuple[Dict[str, tuple], Dict[str, pd.DataFrame]]:
    """({baseline: (df_cb, df_attr)}, {baseline: cb_data})."""
    results, tableau = {}, {}
    folder = path(wid) / "cb"
    for d in folder.iterdir() if folder.exists() else []:
        if (d / "cb.csv.gz").exists() and (d / "attr.csv.gz").exists():
            results[d.name] = (_read_table(d / "cb.csv.gz"), _read_table(d / "attr.csv.gz"))
            if (d / "tableau.csv.gz").exists():
                tableau[d.name] = _read_table(d / "tableau.csv.gz")
    return results, tableau


def load_history(wid: str) -> List[dict]:
    return _read_json(path(wid) / "history.json", []) or []


# ---------------------------------------------------------------------------
# download / upload
# ---------------------------------------------------------------------------

def to_zip(wid: str) -> bytes:
    buf = io.BytesIO()
    base = path(wid)
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fp in sorted(base.rglob("*")):
            if fp.is_file() and not fp.name.startswith("."):
                zf.write(fp, arcname=fp.relative_to(base).as_posix())
    return buf.getvalue()


def from_zip(zip_path) -> str:
    """A downloaded workspace, unpacked as a new workspace; returns its id.
    ValueError if the file isn't a workspace of this country."""
    with zipfile.ZipFile(zip_path) as zf:
        infos = [i for i in zf.infolist() if not i.is_dir()]
        if sum(i.file_size for i in infos) > MAX_UPLOAD_BYTES:
            raise ValueError("the file is too large")
        names = [i.filename for i in infos]
        if "workspace.json" not in names:
            raise ValueError("not a workspace (no workspace.json)")
        for name in names:
            parts = pathlib.PurePosixPath(name).parts
            if name.startswith("/") or ".." in parts or "\\" in name or not name.endswith(_ALLOWED_SUFFIXES):
                raise ValueError(f"unexpected file in the workspace: {name}")
        meta = json.loads(zf.read("workspace.json").decode("utf-8"))
        if meta.get("country") not in (None, countries.active().code):
            raise ValueError(f"this workspace is for {meta.get('country')}, not {countries.active().code}")
        wid = new_id()
        target = path(wid)
        tmp = pathlib.Path(tempfile.mkdtemp(prefix=".upload_", dir=_ensure(root())))
        try:
            for info in infos:
                out = tmp / info.filename
                out.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(out, "wb") as dst:
                    shutil.copyfileobj(src, dst)
            os.replace(tmp, target)
        except Exception:
            shutil.rmtree(tmp, ignore_errors=True)
            raise
    _touch(wid)
    return wid


def _ensure(folder: pathlib.Path) -> pathlib.Path:
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def cleanup(max_days: Optional[float] = None) -> List[str]:
    """Delete workspaces untouched for `max_days` (default $SSP_WORKSPACE_MAX_DAYS; unset: keep all)."""
    if max_days is None:
        value = os.environ.get("SSP_WORKSPACE_MAX_DAYS")
        if not value:
            return []
        max_days = float(value)
    gone = []
    if not root().exists():
        return gone
    limit = time.time() - max_days * 86400
    for d in root().iterdir():
        fp = d / "workspace.json"
        if d.is_dir() and valid_id(d.name) and fp.exists() and fp.stat().st_mtime < limit:
            shutil.rmtree(d, ignore_errors=True)
            gone.append(d.name)
    return gone
