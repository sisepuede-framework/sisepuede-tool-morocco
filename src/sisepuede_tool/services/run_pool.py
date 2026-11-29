"""Model runs in worker processes, several at once (docs/RUNS_PLAN.md).

Julia runs one model at a time inside a Python process, so each worker is a
process with its own SISEPUEDEModels and Julia. One pool per server process,
shared by every session:

- The first worker starts alone: it connects Julia (the very first time, the
  ~4 min install) and does a warm-up run with NemoMod on the country's
  example baseline, so Julia compiles the solver once (a worker's first
  NemoMod run takes ~30 s longer). Then the other workers start and warm up
  together.
- A run is prepared in the session (the pathway applied to the baseline, no
  Julia needed) and submitted as a Job; the next free worker runs the model.
  Each worker has its own NemoMod database (sisepuede names it at random).
- When a job carries `out_dir` (the session's workspace), the worker writes
  its output there as soon as it finishes, so the result is kept even if the
  page was closed (workspace_service reads it back).
- A worker that dies (e.g. Julia crashes) fails its job and is replaced.
  Workers stop when the server process goes away.

Each worker writes what it prints (sisepuede, Julia, NemoMod) to its own file,
logs/run_workers/worker-<n>.log (SSP_LOGS_DIR to put logs elsewhere), with a line
per job; run.json in the workspace says which worker ran it.

SSP_RUN_WORKERS sets the number of workers (default from the machine: ~2.5 GB
of memory per running worker); SSP_RUN_WARMUP=0 skips the warm-up.
"""

import dataclasses
import datetime
import itertools
import logging
import multiprocessing as mp
import os
import pathlib
import queue
import threading
import time
import traceback
from typing import Dict, List, Optional

import pandas as pd

from sisepuede_tool.models.run_result import RunResult

logger = logging.getLogger(__name__)

SECTORS = ["AFOLU", "Circular Economy", "Energy", "IPPU", "Socioeconomic"]

QUEUED, RUNNING, DONE = "queued", "running", "done"


def default_workers() -> int:
    """From the machine: half the cores, ~4 GB of memory each, at most 4."""
    try:
        mem_gb = os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 1e9
    except (ValueError, OSError, AttributeError):
        mem_gb = 8.0
    return max(1, min(4, (os.cpu_count() or 2) // 2, int(mem_gb // 4)))


def n_workers() -> int:
    value = os.environ.get("SSP_RUN_WORKERS")
    return max(1, int(value)) if value else default_workers()


def warmup_enabled() -> bool:
    return os.environ.get("SSP_RUN_WARMUP", "1") not in ("0", "false", "no")


@dataclasses.dataclass
class Job:
    """One model run: the pathway already applied to the baseline (`df_input`)."""

    strategy_id: int
    baseline_id: str
    df_input: pd.DataFrame
    region: str
    nemomod: bool
    sectors: List[str]
    base_year: Optional[int] = None
    owner: Optional[str] = None  # who to give the result to (the workspace id)
    out_dir: Optional[str] = None  # where the worker writes the output (workspace run folder)
    meta: dict = dataclasses.field(default_factory=dict)  # carried back as is (names for the history)
    id: str = ""


@dataclasses.dataclass
class JobState:
    job: Job
    status: str = QUEUED
    worker: Optional[int] = None
    submitted: float = dataclasses.field(default_factory=time.time)
    started: Optional[float] = None
    result: Optional[RunResult] = None


# ---------------------------------------------------------------------------
# worker process
# ---------------------------------------------------------------------------

def _warmup(models, run_service) -> None:
    """A NemoMod run on the country's example baseline, results discarded."""
    from sisepuede_tool import config
    from sisepuede_tool.services import input_service

    if not config.EXAMPLE_INPUT_PATH.exists():
        return
    res = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), models.model_attributes)
    if res.ok:
        run_service.run_combination(models, lambda df_input: df_input, res.df, res.region, True, 0, "warmup",
                                    models_run=SECTORS)


def worker_log_path(wid: int) -> pathlib.Path:
    from sisepuede_tool import config

    base = os.environ.get("SSP_LOGS_DIR")
    return (pathlib.Path(base) if base else config.REPO_ROOT / "logs") / "run_workers" / f"worker-{wid}.log"


def _log_to_file(wid: int) -> pathlib.Path:
    """The worker's stdout and stderr (Python and Julia write to the same
    descriptors) go to its log file."""
    fp = worker_log_path(wid)
    fp.parent.mkdir(parents=True, exist_ok=True)
    f = open(fp, "a", buffering=1, encoding="utf-8")
    os.dup2(f.fileno(), 1)
    os.dup2(f.fileno(), 2)
    print(f"\n==== worker {wid} started {datetime.datetime.now():%Y-%m-%d %H:%M:%S} (pid {os.getpid()})", flush=True)
    return fp


def _worker_main(wid: int, jobs, results, warmup: bool, parent_pid: int) -> None:
    t0 = time.time()
    try:
        log_path = _log_to_file(wid)
    except OSError:
        log_path = None
    try:
        from sisepuede_tool.services import catalog_service, run_service

        models = run_service.build_models(catalog_service.build_model_attributes())
        if warmup:
            _warmup(models, run_service)
    except Exception:
        results.put(("broken", wid, traceback.format_exc()))
        return
    results.put(("ready", wid, time.time() - t0))
    while True:
        if os.getppid() != parent_pid:  # the server went away
            return
        try:
            job = jobs.get(timeout=2)
        except queue.Empty:
            continue
        if job is None:
            return
        results.put(("started", wid, job.id))
        print(f"\n---- {datetime.datetime.now():%H:%M:%S} {job.id}: strategy {job.strategy_id} x baseline "
              f"{job.baseline_id}, NemoMod {job.nemomod}", flush=True)
        r = run_service.run_combination(models, lambda df_input: df_input, job.df_input, job.region, job.nemomod,
                                        job.strategy_id, job.baseline_id, models_run=job.sectors,
                                        base_year=job.base_year, fresh=True)  # run_service docstring
        r.df_input = None  # the session has it
        r.finished_at = datetime.datetime.now()
        print(f"---- {r.finished_at:%H:%M:%S} {job.id}: ok={r.ok} NemoMod={r.nemomod_status} "
              f"{r.elapsed_seconds:.0f}s {r.error or ''}", flush=True)
        if job.out_dir:
            try:
                from sisepuede_tool.services import workspace_service

                workspace_service.write_run_output(job.out_dir, r, job.nemomod,
                                                   {**job.meta, "worker": wid, "worker_log": str(log_path or "")})
            except Exception:
                logger.exception("could not save run %s", job.id)
        results.put(("done", wid, job.id, r))


# ---------------------------------------------------------------------------
# pool (server process)
# ---------------------------------------------------------------------------

class RunPool:
    def __init__(self, workers: Optional[int] = None, warmup: Optional[bool] = None):
        self.size = workers or n_workers()
        self.warmup = warmup_enabled() if warmup is None else warmup
        self._ctx = mp.get_context("spawn")
        self._jobs = self._ctx.Queue()
        self._results = self._ctx.Queue()
        self._lock = threading.Lock()
        self._states: Dict[str, JobState] = {}
        self._procs: Dict[int, mp.Process] = {}
        self._ready: set = set()
        self._running: Dict[int, str] = {}  # worker -> job id
        self._ids = itertools.count(1)
        self._started = False
        self._stopped = False
        self.broken: Optional[str] = None  # the first worker couldn't start (message)

    # -- lifecycle --------------------------------------------------------

    def start(self) -> "RunPool":
        with self._lock:
            if self._started:
                return self
            self._started = True
        self._spawn(0)  # alone first; the rest when it's ready (_supervise)
        threading.Thread(target=self._supervise, name="run-pool", daemon=True).start()
        return self

    def stop(self) -> None:
        self._stopped = True
        for _ in self._procs:
            self._jobs.put(None)
        for p in self._procs.values():
            p.join(timeout=5)
            if p.is_alive():
                p.terminate()

    def _spawn(self, wid: int) -> None:
        p = self._ctx.Process(target=_worker_main, args=(wid, self._jobs, self._results, self.warmup, os.getpid()),
                              name=f"sisepuede-worker-{wid}", daemon=True)
        p.start()
        self._procs[wid] = p

    def _supervise(self) -> None:
        while not self._stopped:
            try:
                msg = self._results.get(timeout=1)
            except queue.Empty:
                self._check_workers()
                continue
            kind, wid = msg[0], msg[1]
            with self._lock:
                if kind == "ready":
                    first = not self._ready
                    self._ready.add(wid)
                    logger.info("run worker %s ready in %.0f s", wid, msg[2])
                    if first and wid == 0:
                        for w in range(1, self.size):
                            self._spawn(w)
                elif kind == "broken":
                    logger.error("run worker %s could not start:\n%s", wid, msg[2])
                    if not self._ready:
                        self.broken = msg[2].strip().splitlines()[-1]
                elif kind == "started":
                    st = self._states.get(msg[2])
                    if st is not None:
                        st.status, st.worker, st.started = RUNNING, wid, time.time()
                    self._running[wid] = msg[2]
                elif kind == "done":
                    st = self._states.get(msg[2])
                    self._running.pop(wid, None)
                    if st is not None:
                        st.status, st.result = DONE, msg[3]

    def _check_workers(self) -> None:
        """A dead worker fails its job and is replaced."""
        with self._lock:
            for wid, p in list(self._procs.items()):
                if p.is_alive() or self._stopped:
                    continue
                job_id = self._running.pop(wid, None)
                self._ready.discard(wid)
                logger.error("run worker %s stopped (exit code %s)", wid, p.exitcode)
                if job_id and job_id in self._states:
                    st = self._states[job_id]
                    st.status = DONE
                    st.result = RunResult(strategy_id=st.job.strategy_id, baseline_id=st.job.baseline_id, ok=False,
                                          error=f"the model process stopped (exit code {p.exitcode})")
                if self.broken is None or self._ready:
                    self._spawn(wid)

    # -- jobs ---------------------------------------------------------------

    def submit(self, job: Job) -> str:
        self.start()
        job.id = f"job{next(self._ids)}"
        with self._lock:
            self._states[job.id] = JobState(job=job)
        self._jobs.put(job)
        return job.id

    def states(self, owner: Optional[str] = None) -> List[JobState]:
        """Jobs not collected yet (of `owner` only, if given), oldest first."""
        with self._lock:
            return [s for s in self._states.values() if owner is None or s.job.owner == owner]

    def collect(self, job_id: str) -> Optional[JobState]:
        """A finished job, removed from the pool; None if it isn't finished."""
        with self._lock:
            st = self._states.get(job_id)
            if st is None or st.status != DONE:
                return None
            return self._states.pop(job_id)

    def info(self) -> dict:
        with self._lock:
            return {"workers": self.size, "ready": len(self._ready), "running": len(self._running),
                    "queued": sum(1 for s in self._states.values() if s.status == QUEUED), "broken": self.broken}


_POOL: Optional[RunPool] = None
_POOL_LOCK = threading.Lock()


def pool() -> RunPool:
    """The server's pool (created on first use; start() it to bring the workers up)."""
    global _POOL
    with _POOL_LOCK:
        if _POOL is None:
            _POOL = RunPool()
        return _POOL
