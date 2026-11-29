"""Bring a country's files up to date from the repos they come from.

country.yaml lists them under `sources` (file in the country folder -> where it
comes from); for Morocco:

    sources:
      baseline.csv:
        repo: sisepuede-framework/ssp_morocco
        branch: main
        path: ssp_modeling/input_data/mar_calibrated_sspv2_latest.csv
        region: morocco     # baselines only: written as the region column if the file has none
        last_year: 2050     # baselines only: later years are left out (the model runs to 2050)

A folder (name ending in "/") takes the files of a folder in the repo that
match `files`; files of the local folder that match and are gone upstream are
removed:

      library/ssp_v2/:
        repo: sisepuede-framework/ssp_morocco
        path: ssp_modeling/transformations_ssp_v2
        files: ["transformation_*.yaml", "strategy_definitions.csv"]

The copy is kept in this repo (the app works offline and git shows when an
input changed); sources.lock.json records the commit each file came from.
A baseline is checked with the tool's validation before it replaces the old one.

    python scripts/update_country_data.py --country morocco [--only baseline.csv] [--dry-run]

GITHUB_TOKEN, if set, is sent to GitHub (needed for a private repo).
"""

import argparse
import datetime
import fnmatch
import io
import json
import os
import pathlib
import sys
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from sisepuede_tool import countries  # noqa: E402

os.environ[countries.ENV_VAR] = countries.requested(sys.argv)


def _get(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": "sisepuede-tool-data-update"})
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def _commit(src: dict) -> dict:
    """The last commit that changed the file."""
    url = (f"https://api.github.com/repos/{src['repo']}/commits"
           f"?path={src['path']}&sha={src.get('branch', 'main')}&per_page=1")
    c = json.loads(_get(url))[0]
    return {"sha": c["sha"], "date": c["commit"]["committer"]["date"], "message": c["commit"]["message"].splitlines()[0]}


def _update_folder(country, name: str, src: dict, commit: dict, dry_run: bool) -> list:
    """Sync folder `name` with the matching files of the repo folder; notes."""
    url = f"https://api.github.com/repos/{src['repo']}/contents/{src['path']}?ref={commit['sha']}"
    listing = [e for e in json.loads(_get(url)) if e["type"] == "file"
               and any(fnmatch.fnmatch(e["name"], pat) for pat in src["files"])]
    if not listing:
        raise SystemExit(f"{name}: no file of {src['path']} matches {src['files']}")
    target = country.path(name)
    local = {f.name for f in target.glob("*") if any(fnmatch.fnmatch(f.name, pat) for pat in src["files"])} \
        if target.exists() else set()
    added, changed = [], []
    for e in listing:
        data = _get(f"https://raw.githubusercontent.com/{src['repo']}/{commit['sha']}/{e['path']}")
        f = target / e["name"]
        if not f.exists():
            added.append(e["name"])
        elif f.read_bytes() != data:
            changed.append(e["name"])
        else:
            continue
        if not dry_run:
            target.mkdir(parents=True, exist_ok=True)
            f.write_bytes(data)
    removed = sorted(local - {e["name"] for e in listing})
    if not dry_run:
        for n in removed:
            (target / n).unlink()
    return [f"{len(listing)} files: {len(added)} added, {len(changed)} changed, {len(removed)} removed"] + \
        [f"{k}: {', '.join(v)}" for k, v in (("added", added), ("changed", changed), ("removed", removed)) if v and len(v) <= 20]


def _prepare_baseline(data: bytes, src: dict):
    """(csv bytes, notes): region added, years cut, validated with the tool."""
    import pandas as pd

    from sisepuede_tool.services import catalog_service, input_service

    df = pd.read_csv(io.BytesIO(data))
    notes = [f"source: {len(df)} rows ({df['year'].min()}-{df['year'].max()}), {df.shape[1]} columns"]
    if "region" not in df.columns and src.get("region"):
        df.insert(0, "region", src["region"])
        notes.append(f"region column added: {src['region']}")
    if src.get("last_year") is not None and df["year"].max() > src["last_year"]:
        df = df[df["year"] <= src["last_year"]].reset_index(drop=True)
        notes.append(f"years after {src['last_year']} left out: {len(df)} rows")
    result = input_service.validate_baseline(df, catalog_service.build_model_attributes())
    if not result.ok:
        raise SystemExit(f"the baseline doesn't validate: {result.error}")
    notes.append(f"validated: region {result.region}, {result.n_time_periods} time periods")
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    return buf.getvalue().encode("utf-8"), notes


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--country", default=countries.requested())
    p.add_argument("--only", help="one file of `sources`")
    p.add_argument("--dry-run", action="store_true", help="download and check, don't write")
    args = p.parse_args()
    country = countries.load(args.country)
    sources = country.get("sources") or {}
    if args.only:
        sources = {args.only: sources[args.only]}
    if not sources:
        raise SystemExit(f"{country.code}: no `sources` in country.yaml")
    lock_path = country.path("sources.lock.json")
    lock = json.loads(lock_path.read_text()) if lock_path.exists() else {}
    for name, src in sources.items():
        commit = _commit(src)
        if name.endswith("/"):
            notes = _update_folder(country, name, src, commit, args.dry_run)
            print(f"{name}: {src['repo']}@{commit['sha'][:10]} ({commit['date']})")
            for n in notes:
                print(f"  {n}")
            lock[name] = {"repo": src["repo"], "path": src["path"], "files": src["files"], "commit": commit["sha"],
                          "commit_date": commit["date"], "commit_message": commit["message"],
                          "updated": datetime.date.today().isoformat(), "notes": notes}
            continue
        url = f"https://raw.githubusercontent.com/{src['repo']}/{commit['sha']}/{src['path']}"
        data = _get(url)
        notes = []
        if name == country.get("baseline"):
            data, notes = _prepare_baseline(data, src)
        target = country.path(name)
        changed = not target.exists() or target.read_bytes() != data
        print(f"{name}: {src['repo']}@{commit['sha'][:10]} ({commit['date']}) {'changed' if changed else 'same'}")
        for n in notes:
            print(f"  {n}")
        if args.dry_run:
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        lock[name] = {"repo": src["repo"], "path": src["path"], "commit": commit["sha"], "commit_date": commit["date"],
                      "commit_message": commit["message"], "updated": datetime.date.today().isoformat(), "notes": notes}
    if not args.dry_run:
        lock_path.write_text(json.dumps(lock, indent=1, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
