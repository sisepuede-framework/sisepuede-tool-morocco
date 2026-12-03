"""Fixes to the installed sisepuede, applied when the tool builds its
transformers (catalog_service imports this module).

1. "Maximize industrial production efficiency" (TFR:INEN:INC_EFFICIENCY_PRODUCTION)
   in sisepuede's _baselib_energy.transformation_inen_maximize_production_efficiency
   sets the industrial energy demand scalar to a final value of 1 - magnitude
   with bounds (0, 1). The bounds apply to every year, so a calibrated scalar
   above 1 (Morocco: 1.33 in 2015, 2.01 in 2050) is cut to 1 from the first
   year, before the ramp starts: about 25% less industrial energy in the
   historical years, and much more than the magnitude afterwards (Morocco's
   LEDS, magnitude 0.5: -75% in 2050 instead of -50%).
   Here the magnitude is a reduction of the country's own scalar: along the
   ramp it goes from the scalar to (1 - magnitude) x the scalar's last value
   (sisepuede's own "baseline_scalar", as in TFR:AGRC:DEC_EXPORTS), with no
   cap. A scalar of 1 gives what sisepuede gives (1 at first, 1 - magnitude at
   the end of the ramp); the parameters and their meaning ("magnitude of
   energy efficiency increase") don't change. Morocco's LEDS: -16% in 2035,
   -50% in 2050. Found 2026-12-02; to report to the sisepuede maintainers.
"""

import numpy as np
import sisepuede.transformers.lib._baselib_energy as tbe

_ORIGINAL = tbe.transformation_inen_maximize_production_efficiency


def _inen_production_efficiency(
    df_input,
    magnitude,
    vec_ramp,
    model_attributes,
    categories=None,
    field_region="region",
    model_enercons=None,
    regions_apply=None,
    strategy_id=None,
    **kwargs,
):
    """sisepuede's transformation_inen_maximize_production_efficiency, as a
    reduction of the scalar it finds (baseline_scalar, no cap at 1); same arguments."""
    if model_enercons is None:
        return _ORIGINAL(df_input, magnitude, vec_ramp, model_attributes, categories=categories, field_region=field_region,
                         regions_apply=regions_apply, strategy_id=strategy_id, **kwargs)
    modvar = model_enercons.modvar_inen_demscalar
    categories_all = model_attributes.get_variable_categories(modvar)
    categories = categories_all if categories is None else [c for c in categories_all if c in categories]
    return tbe.transformation_general(
        df_input,
        model_attributes,
        {modvar: {"bounds": (0, np.inf), "categories": categories, "magnitude": 1 - magnitude,
                  "magnitude_type": "baseline_scalar", "vec_ramp": vec_ramp}},
        field_region=field_region,
        regions_apply=regions_apply,
        strategy_id=strategy_id,
    )


def apply() -> None:
    """Put the fixes in place (once; the kernels look the function up when they run)."""
    tbe.transformation_inen_maximize_production_efficiency = _inen_production_efficiency


apply()
