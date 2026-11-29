"""Carbon price benchmarks for the Article 6 page, from the World Bank Carbon
Pricing Dashboard export (the "Download data" workbook).

    python scripts/build_carbon_price_benchmarks.py [PATH/TO/Download_data_<Month>_<Year>.xlsx]

Without a path it reads the copy kept in data/world_bank_carbon_pricing/ (source,
citation and the changes made here are in the README there).

Writes, under src/sisepuede_tool/resources/carbon_pricing/:
- wb_carbon_prices.csv: one row per instrument and year with a price, in long
  format (id, name, type, status, jurisdiction, region, income_group, year,
  price_usd). The prices are the workbook's own (US$/tCO2e, nominal, price on
  1 April of each year), kept as they are. The workbook writes 0 for the
  years before an instrument started; those leading zeros are dropped (not
  in force, not a price of zero). Later zeros are kept.
- wb_carbon_instruments.csv: every instrument in "Compliance_Gen Info", with its
  status and jurisdiction, including those with no price yet (e.g. Morocco's
  carbon tax, under consideration), so the page can say so.
- meta.yaml: the source and its "Data last updated" line.

For a new export: save it in data/world_bank_carbon_pricing/, rerun with its path.
"""

import argparse
import pathlib

import pandas as pd
import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE = ROOT / "data" / "world_bank_carbon_pricing" / "Download_data_May_2026.xlsx"
OUT = pathlib.Path(__file__).resolve().parent.parent / "src" / "sisepuede_tool" / "resources" / "carbon_pricing"
FIRST_YEAR = 2010


def _updated(path, sheet):
    first = pd.read_excel(path, sheet_name=sheet, header=None, nrows=1).iloc[0, 0]
    return str(first).strip()


def build(path: pathlib.Path) -> None:
    info = pd.read_excel(path, sheet_name="Compliance_Gen Info", header=4)
    info = info[info["Unique ID"].notna()]
    instruments = info[["Unique ID", "Instrument name", "Type", "Status", "Jurisdiction covered"]].rename(
        columns={
            "Unique ID": "id",
            "Instrument name": "name",
            "Type": "type",
            "Status": "status",
            "Jurisdiction covered": "jurisdiction",
        }
    )

    price = pd.read_excel(path, sheet_name="Compliance_Price", header=1)
    # one row per instrument, all in US$/tCO2e; the workbook leaves "Metric" blank on its last rows
    price = price[price["Unique ID"].notna() & price["Metric"].fillna("US$/tCO2e").eq("US$/tCO2e")]
    years = [c for c in price.columns if isinstance(c, int) and c >= FIRST_YEAR]
    long = price.melt(
        id_vars=["Unique ID", "Instrument Type", "Region", "Income group"],
        value_vars=years,
        var_name="year",
        value_name="price_usd",
    )
    long["price_usd"] = pd.to_numeric(long["price_usd"], errors="coerce")
    long = long.dropna(subset=["price_usd"]).sort_values(["Unique ID", "year"])
    started = long.groupby("Unique ID")["price_usd"].transform(lambda p: (p > 0).cummax())
    long = long[started]
    long = long.rename(
        columns={"Unique ID": "id", "Instrument Type": "type_price", "Region": "region", "Income group": "income_group"}
    )
    long = long.merge(instruments, on="id", how="left")
    long["type"] = long["type"].fillna(long["type_price"])
    long = long[["id", "name", "type", "status", "jurisdiction", "region", "income_group", "year", "price_usd"]]
    long = long.sort_values(["id", "year"]).reset_index(drop=True)

    OUT.mkdir(parents=True, exist_ok=True)
    long.to_csv(OUT / "wb_carbon_prices.csv", index=False, float_format="%.4f")
    instruments.sort_values("id").to_csv(OUT / "wb_carbon_instruments.csv", index=False)
    meta = {
        "source": "World Bank, Carbon Pricing Dashboard",
        "url": "https://carbonpricingdashboard.worldbank.org/about-us#download-data",
        "file": f"data/world_bank_carbon_pricing/{path.name}",
        "citation": "World Bank. 2026. Carbon Pricing Dashboard, \"Download data\" (data last updated 1 April 2026). Washington, DC: World Bank.",
        "prices_updated": _updated(path, "Compliance_Price"),
        "units": "US$/tCO2e, nominal, price on 1 April",
        "note": "Prices as published; medians shown in the tool are computed from them.",
    }
    (OUT / "meta.yaml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True), encoding="utf-8")
    print(f"{long['id'].nunique()} priced instruments, {len(long)} rows, {len(instruments)} instruments -> {OUT}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("xlsx", type=pathlib.Path, nargs="?", default=SOURCE)
    build(parser.parse_args().xlsx)
