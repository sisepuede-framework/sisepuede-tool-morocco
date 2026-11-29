# World Bank carbon pricing data

`Download_data_May_2026.xlsx` is the "Download data" export of the World Bank
Carbon Pricing Dashboard, unchanged. The prices are dated 1 April 2026; the
file was downloaded in November 2026.

- Source: https://carbonpricingdashboard.worldbank.org/about-us#download-data
- SHA-256: `ee54b2ef4a08088e0ff631e98b00e0f7d255b8c445dd4c4df96886bdf3aa24bc`

## Citation

> World Bank. 2026. *Carbon Pricing Dashboard*, "Download data" (data last
> updated 1 April 2026). Washington, DC: World Bank.
> https://carbonpricingdashboard.worldbank.org/about-us#download-data

Check the dashboard's own terms of use on that page before redistributing.

## What the tool uses

The Article 6 page's *Price benchmarks* (Advanced options) come from two sheets:

- `Compliance_Price`: price per instrument and year (US$/tCO2e, nominal, price
  on 1 April), with World Bank region and income group;
- `Compliance_Gen Info`: each instrument's status and jurisdiction (e.g.
  Morocco carbon tax, "Under consideration").

`scripts/build_carbon_price_benchmarks.py` turns them into
`src/sisepuede_tool/resources/carbon_pricing/` (read by the app):

```
python scripts/build_carbon_price_benchmarks.py   # this file by default
```

What the script changes, and nothing else:

- The last 18 rows of `Compliance_Price` have a blank "Metric" cell. They are
  kept, since every row of the sheet is in US$/tCO2e.
- The workbook writes 0 for the years before an instrument started. Those
  leading zeros are dropped as "not in force"; later zeros are kept.
- Years before 2010 are left out.

The medians shown in the tool (by region, income group, carbon tax vs ETS) are
computed from these prices, for years with at least 3 priced instruments. They
are not World Bank figures.

To update, download a new export from the link above, save it here, and run
the script with its path.
