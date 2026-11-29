"""Compare two snapshot folders made by scripts/country_snapshot.py.

Every file must be in both folders. CSVs must have the same columns and rows
(row order and dtypes included); numbers may differ by at most --tol
(relative and absolute). Other files must be byte-identical. Exit code 1 when
anything differs.

Usage:
    python scripts/compare_snapshots.py snapshots/before snapshots/after [--tol 1e-9]
"""

import argparse
import pathlib
import sys

import numpy as np
import pandas as pd


def compare_csv(a: pathlib.Path, b: pathlib.Path, tol: float) -> list:
    da, db = pd.read_csv(a, low_memory=False), pd.read_csv(b, low_memory=False)
    if list(da.columns) != list(db.columns):
        only_a, only_b = set(da.columns) - set(db.columns), set(db.columns) - set(da.columns)
        return [f"columns differ (only in reference: {sorted(only_a)[:10]}, only in new: {sorted(only_b)[:10]}, "
                f"or order changed)"]
    if len(da) != len(db):
        return [f"{len(da)} rows in reference, {len(db)} in new"]
    problems = []
    for col in da.columns:
        x, y = da[col], db[col]
        if pd.api.types.is_numeric_dtype(x) and pd.api.types.is_numeric_dtype(y):
            xv, yv = x.to_numpy(dtype=float), y.to_numpy(dtype=float)
            same = np.isclose(xv, yv, rtol=tol, atol=tol, equal_nan=True)
        else:
            # empty in both counts as equal (string columns keep NA, and NA == NA is not True)
            same = ((x.isna() & y.isna()) | (x.astype(str) == y.astype(str)).fillna(False)).to_numpy(dtype=bool)
        if not same.all():
            i = int(np.argmin(same))
            problems.append(f"column {col!r}: {int((~same).sum())} row(s) differ, first at row {i}: "
                            f"{x.iloc[i]!r} -> {y.iloc[i]!r}")
    return problems


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("reference", type=pathlib.Path)
    parser.add_argument("new", type=pathlib.Path)
    parser.add_argument("--tol", type=float, default=1e-9)
    args = parser.parse_args()

    files_a = {p.relative_to(args.reference) for p in args.reference.rglob("*") if p.is_file()}
    files_b = {p.relative_to(args.new) for p in args.new.rglob("*") if p.is_file()}
    n_bad = 0
    for rel in sorted(files_a - files_b):
        print(f"MISSING in new   {rel}")
        n_bad += 1
    for rel in sorted(files_b - files_a):
        print(f"EXTRA in new     {rel}")
        n_bad += 1
    for rel in sorted(files_a & files_b):
        a, b = args.reference / rel, args.new / rel
        if rel.name.endswith((".csv", ".csv.gz")):
            problems = compare_csv(a, b, args.tol)
        else:
            problems = [] if a.read_bytes() == b.read_bytes() else ["contents differ"]
        if problems:
            n_bad += 1
            print(f"DIFFERENT        {rel}")
            for p in problems[:10]:
                print(f"                 {p}")
        else:
            print(f"same             {rel}")
    print(f"\n{len(files_a)} reference files, {n_bad} problem(s)")
    sys.exit(1 if n_bad else 0)


if __name__ == "__main__":
    main()
