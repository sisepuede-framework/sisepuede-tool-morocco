"""Eager SISEPUEDEModels construction and per-(strategy, baseline) execution.

Julia is connected at construction time (`initialize_julia=True`), not
deferred to first run -- confirmed working via a standalone spike (~70s on
a cold Julia environment; much faster once Julia's packages are installed
and precompiled). The only per-run toggle is `include_nemo_fuel_production`,
which controls whether the Energy Production (NemoMod electricity)
sub-model actually executes on a given call -- it does not affect whether
Julia itself is loaded.

Known caveat from the M0 spike: NemoMod.jl currently throws a
"Method overwriting is not permitted during Module precompilation" error
during Julia precompilation. It did not prevent `SISEPUEDEModels`
construction, but electricity-production runs (M4) should be verified
end-to-end since this could affect NemoMod's actual solve step.

NemoMod status: when NemoMod finds no solution (e.g. INFEASIBLE) sisepuede
doesn't raise. It fills the electricity outputs with 0 and the run completes,
saying so only through its logger ("NemoMod run failed with result ...").
The models get SISEPUEDE_LOGGER, and run_combination() reads that message
into RunResult.nemomod_status. Such a run is not valid (no power sector, and
e.g. Article 6 credits that don't exist), so it is a failed run: no output,
ok=False. Before that it is tried once more, unless NemoMod found the problem
infeasible (that would fail the same way): TIME_LIMIT, OTHER_ERROR, numerical
errors... come from a busy machine or the solver itself and usually pass the
second time.

Solver threads: each run gives HiGHS config.NEMOMOD_SOLVER_THREADS threads
(sisepuede's project(dict_optimizer_attributes=...)), so runs side by side
don't compete for the cores.

Time limit: build_models() gives NemoMod's solver config.NEMOMOD_TIME_LIMIT_SECONDS
per optimization instead of sisepuede's 30 s (set_solver_time_limit()).

Base year: NemoMod optimizes the time periods in `time_periods_base` first and
keeps them fixed for the rest of the run (SISEPUEDEModels.project). The tool
always passes the list (time_periods_base()):
- the pathway's last historical year (StrategyEntry.base_year), when it has one
  (Egypt: NDC 2017, LEP 2026);
- else the country's rule, country.yaml `nemomod_base`: "time_period_u0" fixes the
  periods up to sisepuede's time_period_u0 (unset in sisepuede_config.yaml: the
  year after the current one), as SISEPUEDE.project_scenarios does for every
  strategy (ssp_morocco's runs); none: sisepuede's default, the first period only.
The last fixed year is kept with the run (RunResult.base_year).

One SISEPUEDEModels per run: sisepuede's results can depend on the runs made
before with the same SISEPUEDEModels (Morocco: every 3rd call, the forest
biomass scalar at the first period comes out 1 - 2e-16 instead of 1 + 2e-16;
AFOLU.get_bcl_adjusted_hwp_inputs tests `< 1` without a tolerance and then
writes the scalar as the initial paper and wood production: about -2 Mt in
2015, up to -5.5 Mt later). The run workers and the snapshot script build a
new one for each run (new_models; 0.5 s with Julia loaded), so every run equals
a first run in a fresh process, whatever ran before it.
"""

import logging
import re
import time
from typing import List, Optional

import pandas as pd
import sisepuede.transformers as trf
from sisepuede.core.model_attributes import ModelAttributes
from sisepuede.core.support_classes import TimePeriods
from sisepuede.manager.sisepuede_models import SISEPUEDEModels

from sisepuede_tool import config, countries
from sisepuede_tool.models.run_result import RunResult

# sisepuede's own log: kept apart from the tool's (it logs every model step at
# INFO); its warnings and errors still reach the console
SISEPUEDE_LOGGER = logging.getLogger("sisepuede")
logger = logging.getLogger(__name__)
SISEPUEDE_LOGGER.setLevel(logging.INFO)
SISEPUEDE_LOGGER.propagate = False
if not SISEPUEDE_LOGGER.handlers:
    _console = logging.StreamHandler()
    _console.setLevel(logging.WARNING)
    _console.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    SISEPUEDE_LOGGER.addHandler(_console)

# messages of sisepuede's EnergyProduction.project() after NemoMod runs; the
# result is Julia's status as text (e.g. "OPTIMAL", "INFEASIBLE",
# "INFEASIBLE::TerminationStatusCode = 2"; "None" when NemoMod raised)
_NEMOMOD_OK = re.compile(r"NemoMod ran successfully with the following status: (.+)$", re.S)
_NEMOMOD_FAILED = re.compile(r"NemoMod run failed with result (.+?)\. Populating", re.S)


def _status_name(text: str) -> str:
    """'INFEASIBLE::TerminationStatusCode = 2' -> 'INFEASIBLE'; 'None' -> 'NO_RESULT'."""
    m = re.search(r"[A-Z][A-Z_]{3,}", text)
    return m.group(0) if m else ("NO_RESULT" if text.strip() in ("", "None") else text.strip())


class _NemoModStatus(logging.Handler):
    """Collects the NemoMod statuses sisepuede logs while it is attached
    (a failure is never OPTIMAL, whatever its text)."""

    def __init__(self):
        super().__init__(level=logging.INFO)
        self.statuses: List[str] = []

    def emit(self, record):
        msg = record.getMessage()
        m = _NEMOMOD_OK.search(msg)
        if m:
            self.statuses.append(_status_name(m.group(1)))
            return
        m = _NEMOMOD_FAILED.search(msg)
        if m:
            name = _status_name(m.group(1))
            self.statuses.append("FAILED" if name == "OPTIMAL" else name)


def nemomod_status(statuses: List[str]) -> Optional[str]:
    """One status for a run (NemoMod can run once per region): the first that
    isn't OPTIMAL, else OPTIMAL; None when NemoMod didn't run."""
    bad = [s for s in statuses if s.upper() != "OPTIMAL"]
    return bad[0] if bad else (statuses[0] if statuses else None)


def build_models(model_attributes: ModelAttributes) -> SISEPUEDEModels:
    models = SISEPUEDEModels(
        model_attributes,
        allow_electricity_run=True,
        fp_julia=str(config.JULIA_DIR),
        fp_nemomod_reference_files=str(config.NEMOMOD_REFERENCE_DIR),
        initialize_julia=True,
        logger=SISEPUEDE_LOGGER,
    )
    set_solver_time_limit(models, config.NEMOMOD_TIME_LIMIT_SECONDS)
    return models


def set_solver_time_limit(models, seconds: int) -> None:
    """NemoMod's solver time limit per optimization. sisepuede reads
    EnergyProduction.solver_time_limit each time it sets up the optimizer, so
    changing it after construction applies to every later run."""
    if getattr(models, "model_enerprod", None) is not None:
        models.model_enerprod.solver_time_limit = int(seconds)


NEMOMOD_BASE_U0 = "time_period_u0"


def time_periods_base(model_attributes: ModelAttributes, base_year: Optional[int]) -> List[int]:
    """The time periods NemoMod keeps fixed (module docstring), mapped with
    sisepuede's TimePeriods. With `base_year` (a pathway's last historical
    year): the periods up to it, e.g. 2017 -> [0, 1, 2] when period 0 is 2015.
    Without: the country's rule (`nemomod_base`), else the first period."""
    tps = TimePeriods(model_attributes)
    first = [min(tps.all_time_periods)]
    if base_year is not None:
        return [tp for tp in tps.all_time_periods if tps.tp_to_year(tp) <= base_year] or first
    if countries.active().get("nemomod_base") == NEMOMOD_BASE_U0:
        u0 = model_attributes.configuration.get(NEMOMOD_BASE_U0)
        return [tp for tp in tps.all_time_periods if tp <= u0] or first
    return first


def last_base_year(model_attributes: ModelAttributes, periods: List[int]) -> int:
    return int(TimePeriods(model_attributes).tp_to_year(max(periods)))


# NemoMod statuses not worth a second try: the problem itself has no solution
NO_RETRY_STATUSES = ("INFEASIBLE", "DUAL_INFEASIBLE", "INFEASIBLE_OR_UNBOUNDED", "LOCALLY_INFEASIBLE")


def worth_retrying(status: Optional[str]) -> bool:
    return bool(status) and status.upper() != "OPTIMAL" and status.upper() not in NO_RETRY_STATUSES


def optimizer_attributes(models) -> Optional[dict]:
    """Solver options for NemoMod (HiGHS: its threads)."""
    enerprod = getattr(models, "model_enerprod", None)
    if enerprod is not None and getattr(enerprod, "solver", None) == "highs":
        return {"threads": config.NEMOMOD_SOLVER_THREADS}
    return None


def reject_failed_nemomod(result: RunResult) -> RunResult:
    """A run whose electricity model has no solution is a failed run."""
    if result.ok and result.nemomod_failed:
        result.ok = False
        result.df_output = None
    return result


def new_models(model_attributes: ModelAttributes) -> SISEPUEDEModels:
    """A SISEPUEDEModels for one run (module docstring); quiet, as Julia is
    already loaded in the process by then."""
    return build_models(model_attributes)


def run_combination(
    models: SISEPUEDEModels,
    strategy: trf.Strategy,
    df_baseline: pd.DataFrame,
    region: str,
    run_energy_production: bool,
    strategy_id: int,
    baseline_id: str,
    models_run: Optional[List[str]] = None,
    base_year: Optional[int] = None,
    retries: int = 1,
    fresh: bool = False,
) -> RunResult:
    """Run once; a NemoMod TIME_LIMIT is tried again up to `retries` times, and
    a run whose NemoMod still has no solution comes back failed (module docstring).
    `fresh`: a new SISEPUEDEModels for the run and for each retry (module docstring)."""
    t0 = time.time()
    if fresh:
        models = new_models(models.model_attributes)
    result = _run_once(models, strategy, df_baseline, region, run_energy_production, strategy_id, baseline_id,
                       models_run, base_year)
    while retries > 0 and result.nemomod_failed and worth_retrying(result.nemomod_status):
        retries -= 1
        logger.warning("NemoMod %s for strategy %s x baseline %s: trying once more", result.nemomod_status,
                       strategy_id, baseline_id)
        if fresh:
            models = new_models(models.model_attributes)
        result = _run_once(models, strategy, df_baseline, region, run_energy_production, strategy_id, baseline_id,
                           models_run, base_year)
    result.elapsed_seconds = time.time() - t0
    return reject_failed_nemomod(result)


def _run_once(
    models: SISEPUEDEModels,
    strategy: trf.Strategy,
    df_baseline: pd.DataFrame,
    region: str,
    run_energy_production: bool,
    strategy_id: int,
    baseline_id: str,
    models_run: Optional[List[str]] = None,
    base_year: Optional[int] = None,
) -> RunResult:
    """Apply `strategy` to `df_baseline` and run it through the model.

    Never raises -- any failure (including a bug in a specific transformer's
    math, or in a sector model itself, per the known upstream issues) is
    captured into the returned RunResult so one failing combination in a
    batch doesn't lose the others. `models_run` lets a caller exclude a
    known-broken sector (e.g. AFOLU, see the LivestockDietEstimator issue)
    without abandoning the whole run. `base_year`: the pathway's last
    historical year for NemoMod (module docstring).
    """
    t0 = time.time()
    status = _NemoModStatus()
    SISEPUEDE_LOGGER.addHandler(status)
    try:
        df_transformed = strategy(df_input=df_baseline)
        kwargs = {}
        base = time_periods_base(models.model_attributes, base_year) if run_energy_production else None
        if base is not None:
            kwargs["time_periods_base"] = base
            base_year = last_base_year(models.model_attributes, base)
        attributes = optimizer_attributes(models) if run_energy_production else None
        if attributes:
            kwargs["dict_optimizer_attributes"] = attributes
        df_output = models.project(
            df_transformed,
            regions=[region],
            include_nemo_fuel_production=run_energy_production,
            check_results=True,
            models_run=models_run,
            **kwargs,
        )
        return RunResult(
            strategy_id=strategy_id,
            baseline_id=baseline_id,
            ok=True,
            df_output=df_output,
            df_input=df_transformed,
            elapsed_seconds=time.time() - t0,
            nemomod_status=nemomod_status(status.statuses),
            base_year=base_year if run_energy_production else None,
        )
    except Exception as e:
        return RunResult(
            strategy_id=strategy_id,
            baseline_id=baseline_id,
            ok=False,
            error=str(e),
            elapsed_seconds=time.time() - t0,
            nemomod_status=nemomod_status(status.statuses),
            base_year=base_year if run_energy_production else None,
        )
    finally:
        SISEPUEDE_LOGGER.removeHandler(status)
