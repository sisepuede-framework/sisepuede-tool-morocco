"""Construction of the session-wide ModelAttributes / TransformerKernels catalog.

Both are safe to build once and reuse: `ModelAttributes` is independent of
any user-uploaded data, and `TransformerKernels` was empirically confirmed
(see tests/test_catalog_service.py) to produce an identical catalog (same
codes, names, descriptions) regardless of which baseline DataFrame's
*values* it's built from -- only the input's shape matters. Note this shape
dependency is real, not just column names: some `_trfunc_*` implementations
(e.g. `transformation_entc_renewable_target`) index ramp vectors sized to
the full time-period range, so `df_input` must cover every time period in
`attribute_dim_time_period.csv` (confirmed: a row-trimmed baseline raises a
`ValueError` on broadcast shape mismatch during construction). Every
baseline this app accepts is validated via `input_service` against that
same full time-period range before being usable, so this holds in practice
-- the catalog only needs to be built once, from whichever baseline was
loaded first.
"""

import functools
from typing import Optional

import numpy as np
import pandas as pd
import sisepuede.transformers as trf
from sisepuede.core.attribute_table import AttributeTable
from sisepuede.core.model_attributes import ModelAttributes

from sisepuede_tool import config, countries
from sisepuede_tool.services import sisepuede_fixes  # noqa: F401  (fixes to sisepuede, applied on import)


def build_model_attributes() -> ModelAttributes:
    """sisepuede's ModelAttributes, with the active country's years
    (country.yaml `last_year`, e.g. Morocco to 2070; none: sisepuede's 2015-2050)."""
    ma = ModelAttributes(
        dir_attributes=str(config.ATTRIBUTES_DIR),
        fp_config=str(config.DEFAULT_CONFIG_PATH),
    )
    table = time_period_table()
    if table is not None:
        ma.update_dimensional_attribute_table(table)
    return ma


@functools.cache
def _default_years() -> tuple:
    ma = ModelAttributes(dir_attributes=str(config.ATTRIBUTES_DIR), fp_config=str(config.DEFAULT_CONFIG_PATH))
    t = ma.get_dimensional_attribute_table(ma.dim_time_period).table
    return ma.dim_time_period, ma.field_dim_year, int(t[ma.field_dim_year].min())


def time_period_table(last_year: Optional[int] = None) -> Optional[AttributeTable]:
    """The time period table first year..`last_year` (default: the country's),
    as ssp's notebooks build it; None when the country keeps sisepuede's own."""
    last_year = last_year or countries.active().last_year
    if last_year is None:
        return None
    key, field_year, first = _default_years()
    years = np.arange(first, int(last_year) + 1).astype(int)
    return AttributeTable(pd.DataFrame({key: range(len(years)), field_year: years}), key)


def build_transformers_catalog(df_reference_baseline: pd.DataFrame) -> trf.TransformerKernels:
    table = time_period_table()
    if table is None:
        return trf.TransformerKernels({}, df_input=df_reference_baseline)
    return trf.TransformerKernels({}, attr_time_period=table, df_input=df_reference_baseline)
