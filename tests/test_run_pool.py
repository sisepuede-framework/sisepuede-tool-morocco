"""Runs in worker processes (services/run_pool.py): same result as a run in
the session's process; a worker that dies fails its job and is replaced.
Without NemoMod and without warm-up, to keep it short (~1 min)."""

import time

import numpy as np
import pytest

from sisepuede_tool import config
from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool.services import (catalog_service, input_service, library_service, pathway_service, run_pool,
                                     run_service, strategy_service, transformation_service)
from sisepuede_tool.services import workspace_service as ws


@pytest.fixture(scope="module")
def ndc():
    ma = catalog_service.build_model_attributes()
    res = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), ma)
    cat = catalog_service.build_transformers_catalog(res.df)
    tobj = transformation_service.create_transformations_collection(cat)
    items = library_service.add_library_to_collection(tobj, cat)
    pw = {0: StrategyEntry(strategy=strategy_service.build_baseline_strategy(tobj), transformation_codes=[tobj.code_baseline])}
    pw = pathway_service.add_country_pathways(pw, tobj, items)
    sid = next(s for s in pw if s != 0)  # the country's first ready-made pathway (Egypt: NDC2.0)
    return {"ma": ma, "res": res, "entry": pw[sid], "sid": sid}


@pytest.fixture(scope="module")
def pool():
    p = run_pool.RunPool(workers=1, warmup=False).start()
    yield p
    p.stop()


def _wait(p, job_id, timeout=300):
    t0 = time.time()
    while time.time() - t0 < timeout:
        st = p.collect(job_id)
        if st is not None:
            return st
        time.sleep(0.5)
    raise TimeoutError(job_id)


def test_default_workers():
    assert 1 <= run_pool.default_workers() <= 4


def test_worker_run_equals_direct_run(pool, ndc, tmp_path, monkeypatch):
    monkeypatch.setenv("SSP_WORKSPACES_DIR", str(tmp_path))
    res, entry = ndc["res"], ndc["entry"]
    df_in = entry.strategy(df_input=res.df)
    wid = ws.new_id()
    ws.create(wid)
    folder = ws.run_dir(wid, ndc["sid"], "b1")
    ws.write_run_input(folder, df_in)
    job_id = pool.submit(run_pool.Job(ndc["sid"], "b1", df_in, res.region, False, run_pool.SECTORS,
                                      owner=wid, out_dir=str(folder), meta={"strategy_name": "NDC2.0"}))
    st = _wait(pool, job_id)
    assert st.result.ok, st.result.error
    direct = run_service.run_combination(run_service.build_models(ndc["ma"]), entry.strategy, res.df, res.region, False,
                                         ndc["sid"], "b1", models_run=run_pool.SECTORS)
    a, b = st.result.df_output, direct.df_output
    num = a.select_dtypes("number").columns
    assert list(a.columns) == list(b.columns)
    assert np.allclose(a[num].to_numpy(), b[num].to_numpy(), rtol=1e-9, atol=1e-9, equal_nan=True)
    # and the worker saved it in the workspace
    (saved, meta), = ws.load_runs(wid).values()
    assert saved.ok and meta["strategy_name"] == "NDC2.0"
    assert np.allclose(saved.df_output[num].to_numpy(), a[num].to_numpy(), rtol=0, atol=0, equal_nan=True)


def test_dead_worker_fails_its_job_and_is_replaced(pool, ndc):
    res = ndc["res"]
    job_id = pool.submit(run_pool.Job(0, "b1", res.df, res.region, False, run_pool.SECTORS))
    t0 = time.time()
    while not any(s.job.id == job_id and s.status == run_pool.RUNNING for s in pool.states()):
        assert time.time() - t0 < 120
        time.sleep(0.2)
    worker = next(s.worker for s in pool.states() if s.job.id == job_id)
    pool._procs[worker].kill()
    st = _wait(pool, job_id, timeout=60)
    assert not st.result.ok and "stopped" in st.result.error
    t0 = time.time()
    while pool.info()["ready"] < 1:  # replaced
        assert time.time() - t0 < 120
        time.sleep(0.5)
