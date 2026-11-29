"""NemoMod status read from sisepuede's log (services/run_service.py): a run
whose electricity model has no solution completes, but is flagged."""

import functools
import logging

from sisepuede_tool import countries
from sisepuede_tool.models.run_result import RunResult
from sisepuede_tool.services import run_service as rs


@functools.lru_cache(maxsize=1)
def _model_attributes():
    from sisepuede_tool.services import catalog_service

    return catalog_service.build_model_attributes()


def _statuses(*messages):
    h = rs._NemoModStatus()
    for m in messages:
        h.emit(logging.LogRecord("sisepuede", logging.INFO, "", 0, m, None, None))
    return h.statuses


def test_reads_sisepuede_messages():
    assert _statuses("NemoMod ran successfully with the following status: OPTIMAL") == ["OPTIMAL"]
    assert _statuses("NemoMod run failed with result INFEASIBLE. Populating missing data with value 0.0.") == ["INFEASIBLE"]
    assert _statuses("NemoMod run failed with result INFEASIBLE::TerminationStatusCode = 2. Populating missing data with value 0.") == ["INFEASIBLE"]
    assert _statuses("NemoMod run failed with result None. Populating missing data with value 0.") == ["NO_RESULT"]
    assert _statuses("Running AFOLU model", "Unable to retrieve energy demand by fuel in ENTC.") == []


def test_one_status_per_run():
    assert rs.nemomod_status([]) is None
    assert rs.nemomod_status(["OPTIMAL"]) == "OPTIMAL"
    assert rs.nemomod_status(["OPTIMAL", "INFEASIBLE"]) == "INFEASIBLE"


def test_solver_time_limit():
    import types

    from sisepuede_tool import config

    models = types.SimpleNamespace(model_enerprod=types.SimpleNamespace(solver_time_limit=30))
    rs.set_solver_time_limit(models, 300)
    assert models.model_enerprod.solver_time_limit == 300
    rs.set_solver_time_limit(types.SimpleNamespace(model_enerprod=None), 300)  # no electricity model: nothing to set
    assert config.NEMOMOD_TIME_LIMIT_SECONDS >= 30


def test_run_result_flag():
    assert not RunResult(0, "b", True).nemomod_failed  # NemoMod off
    assert not RunResult(0, "b", True, nemomod_status="OPTIMAL").nemomod_failed
    assert RunResult(0, "b", True, nemomod_status="INFEASIBLE").nemomod_failed


def test_time_periods_base_from_the_last_historical_year():
    ma = _model_attributes()
    if countries.active().get("nemomod_base") == "time_period_u0":  # Morocco: as SISEPUEDE.project_scenarios
        u0 = ma.configuration.get("time_period_u0")
        assert rs.time_periods_base(ma, None) == list(range(u0 + 1))
    else:
        assert rs.time_periods_base(ma, None) == [0]  # sisepuede's default, passed explicitly
    assert rs.time_periods_base(ma, 2017) == [0, 1, 2]  # NDC
    assert rs.time_periods_base(ma, 2026) == list(range(12))  # LEP


class _Models:
    """Records what project() is called with."""

    def __init__(self, model_attributes):
        self.model_attributes = model_attributes
        self.kwargs = None

    def project(self, df, **kwargs):
        self.kwargs = kwargs
        return df


def test_run_passes_time_periods_base_only_with_nemomod():
    import pandas as pd

    models = _Models(_model_attributes())
    df = pd.DataFrame({"time_period": [0, 1]})
    r = rs.run_combination(models, lambda df_input: df_input, df, "egypt", True, 1, "b", base_year=2017)
    assert r.ok and models.kwargs["time_periods_base"] == [0, 1, 2] and r.base_year == 2017
    r = rs.run_combination(models, lambda df_input: df_input, df, "egypt", True, 1, "b")
    base = rs.time_periods_base(models.model_attributes, None)  # always passed: the country's rule
    assert models.kwargs["time_periods_base"] == base and r.base_year == 2015 + max(base)
    r = rs.run_combination(models, lambda df_input: df_input, df, "egypt", False, 1, "b", base_year=2017)
    assert "time_periods_base" not in models.kwargs and r.base_year is None  # no NemoMod: nothing to fix


class _FlakyNemoMod(_Models):
    """project() logs the NemoMod results given, one per call (as sisepuede does)."""

    def __init__(self, model_attributes, results):
        super().__init__(model_attributes)
        self.results, self.calls = list(results), 0

    def project(self, df, **kwargs):
        self.calls += 1
        result = self.results.pop(0)
        msg = (f"NemoMod ran successfully with the following status: {result}" if result == "OPTIMAL"
               else f"NemoMod run failed with result {result}. Populating missing data with value 0.0.")
        rs.SISEPUEDE_LOGGER.info(msg)
        return df


def _df():
    import pandas as pd

    return pd.DataFrame({"time_period": [0, 1]})


def test_time_limit_is_tried_once_more():
    models = _FlakyNemoMod(_model_attributes(), ["TIME_LIMIT", "OPTIMAL"])
    r = rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", True, 1, "b")
    assert models.calls == 2 and r.ok and r.nemomod_status == "OPTIMAL" and r.df_output is not None


def test_no_electricity_solution_is_a_failed_run():
    models = _FlakyNemoMod(_model_attributes(), ["TIME_LIMIT", "TIME_LIMIT"])
    r = rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", True, 1, "b")
    assert models.calls == 2 and not r.ok and r.df_output is None and r.nemomod_status == "TIME_LIMIT"
    models = _FlakyNemoMod(_model_attributes(), ["INFEASIBLE"])  # would fail the same way: not tried again
    r = rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", True, 1, "b")
    assert models.calls == 1 and not r.ok and r.nemomod_failed


def test_solver_errors_are_tried_once_more():
    models = _FlakyNemoMod(_model_attributes(), ["OTHER_ERROR", "OPTIMAL"])  # as seen with 3 runs side by side
    r = rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", True, 1, "b")
    assert models.calls == 2 and r.ok and r.nemomod_status == "OPTIMAL"
    assert rs.worth_retrying("NUMERICAL_ERROR") and not rs.worth_retrying("INFEASIBLE") and not rs.worth_retrying("OPTIMAL")


def test_highs_gets_its_threads():
    import types

    from sisepuede_tool import config

    models = _Models(_model_attributes())
    models.model_enerprod = types.SimpleNamespace(solver="highs")
    rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", True, 1, "b")
    assert models.kwargs["dict_optimizer_attributes"] == {"threads": config.NEMOMOD_SOLVER_THREADS}
    rs.run_combination(models, lambda df_input: df_input, _df(), "egypt", False, 1, "b")
    assert "dict_optimizer_attributes" not in models.kwargs  # no NemoMod, no solver
