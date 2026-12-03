"""Fixes to the installed sisepuede (services/sisepuede_fixes.py)."""

import numpy as np
import pytest

from sisepuede_tool import config
from sisepuede_tool.services import catalog_service, input_service

COL = "scalar_inen_energy_demand_cement"


@pytest.fixture(scope="module")
def catalog_and_input():
    if not config.EXAMPLE_INPUT_PATH.exists():
        pytest.skip("no example input")
    ma = catalog_service.build_model_attributes()
    res = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), ma)
    return catalog_service.build_transformers_catalog(res.df), res.df


def test_production_efficiency_reduces_the_countrys_own_scalar(catalog_and_input):
    """TFR:INEN:INC_EFFICIENCY_PRODUCTION: the calibrated scalar (above 1 for
    Morocco) is left as it is before the ramp, then goes to (1 - magnitude) x
    its last value (sisepuede's baseline_scalar), not capped at 1 from the
    first year (sisepuede's bounds (0, 1))."""
    catalog, df = catalog_and_input
    base = df[COL].to_numpy()
    if base.max() <= 1:
        pytest.skip("the scalar is not above 1 in this baseline")
    fn = catalog.get_tkernel("TFR:INEN:INC_EFFICIENCY_PRODUCTION").function
    ramp = {"tp_0_ramp": 10, "n_tp_ramp": 25}
    out = fn(df_input=df.copy(), magnitude=0.5, vec_implementation_ramp=ramp)[COL].to_numpy()
    vec = catalog.build_implementation_ramp_vector(**ramp)
    assert np.allclose(out[vec == 0], base[vec == 0])  # the historical years untouched
    assert np.allclose(out, base * (1 - vec) + 0.5 * base[-1] * vec)
    assert out[-1] == pytest.approx(0.5 * base[-1])  # -50% at the end of the ramp
    assert (out[vec > 0] < base[vec > 0]).all()
