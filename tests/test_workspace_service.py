"""Workspace on disk (services/workspace_service.py): what is saved comes back the same."""

import datetime
import io
import pathlib
import zipfile

import pandas as pd
import pytest

from sisepuede_tool import config
from sisepuede_tool.models.baseline import BaselineDataset
from sisepuede_tool.models.run_result import RunResult
from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool.services import (catalog_service, input_service, library_service, pathway_service,
                                     persistence_service, strategy_service, transformation_service)
from sisepuede_tool.services import workspace_service as ws


@pytest.fixture
def wid(tmp_path, monkeypatch):
    monkeypatch.setenv("SSP_WORKSPACES_DIR", str(tmp_path))
    w = ws.new_id()
    ws.create(w)
    return w


@pytest.fixture(scope="module")
def session():
    ma = catalog_service.build_model_attributes()
    res = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), ma)
    cat = catalog_service.build_transformers_catalog(res.df)
    tobj = transformation_service.create_transformations_collection(cat)
    items = library_service.add_library_to_collection(tobj, cat)
    pw = {0: StrategyEntry(strategy=strategy_service.build_baseline_strategy(tobj), transformation_codes=[tobj.code_baseline])}
    pw = pathway_service.add_country_pathways(pw, tobj, items)
    b = BaselineDataset(id="ab12cd34", label="Example", df=res.df, region=res.region,
                        loaded_at=datetime.datetime(2026, 11, 24, 12, 0), n_time_periods=res.n_time_periods)
    return {"ma": ma, "cat": cat, "tobj": tobj, "pathways": pw, "baseline": b}


def test_ids():
    assert ws.valid_id(ws.new_id())
    for bad in ("", "short", "../../etc/passwd_xxxxxxxxxxxx", "a/b" * 10):
        assert not ws.valid_id(bad)
        with pytest.raises(ValueError):
            ws.path(bad)


def test_baselines_round_trip(wid, session):
    b = session["baseline"]
    ws.save_baselines(wid, {b.id: b}, b.id)
    back, default = ws.load_baselines(wid)
    assert default == b.id and list(back) == [b.id]
    got = back[b.id]
    assert (got.label, got.region, got.loaded_at, got.n_time_periods) == (b.label, b.region, b.loaded_at, b.n_time_periods)
    pd.testing.assert_frame_equal(got.df.reset_index(drop=True), b.df.reset_index(drop=True), check_exact=True)
    ws.save_baselines(wid, {}, None)  # removed baselines go
    assert ws.load_baselines(wid) == ({}, None)


def test_project_round_trip(wid, session):
    ws.save_project(wid, session["tobj"], session["pathways"])
    ws.save_project(wid, session["tobj"], session["pathways"])  # replaced, not merged
    tobj, pathways = persistence_service.import_transformations_dir(ws.project_dir(wid), session["cat"])
    assert {sid: (e.strategy.name, e.transformation_codes, e.base_year) for sid, e in pathways.items()} == {
        sid: (e.strategy.name, e.transformation_codes, e.base_year) for sid, e in session["pathways"].items()}


def test_run_round_trip(wid, session):
    df_in = session["baseline"].df
    df_out = pd.DataFrame({"time_period": [0, 1], "x": [0.1 + 0.2, 1e-17], "region": ["egypt", "egypt"]})
    folder = ws.run_dir(wid, 7, "ab12cd34")
    ws.write_run_input(folder, df_in)
    assert ws.load_runs(wid) == {}  # not finished yet
    r = RunResult(strategy_id=7, baseline_id="ab12cd34", ok=True, df_output=df_out, elapsed_seconds=3.5,
                  nemomod_status="OPTIMAL", base_year=2017, finished_at=datetime.datetime(2026, 11, 24, 12, 5))
    ws.write_run_output(folder, r, True, {"strategy_name": "NDC2.0"})
    (got, meta), = ws.load_runs(wid).values()
    pd.testing.assert_frame_equal(got.df_output, df_out, check_exact=True)  # floats exact
    pd.testing.assert_frame_equal(got.df_input.reset_index(drop=True), df_in.reset_index(drop=True), check_exact=True)
    assert (got.ok, got.nemomod_status, got.base_year, got.finished_at) == (True, "OPTIMAL", 2017, r.finished_at)
    assert meta["strategy_name"] == "NDC2.0" and meta["nemomod"] is True
    ws.write_run_input(folder, df_in)  # a new run of the same pair clears the old result
    assert ws.load_runs(wid) == {}


def test_settings_history_cb(wid):
    ws.save_settings(wid, project_links={"P1": "TX:A"})
    ws.save_settings(wid, custom_projects=[{"name": "x"}])
    assert ws.load_settings(wid) == {"project_links": {"P1": "TX:A"}, "custom_projects": [{"name": "x"}]}
    ws.save_history(wid, [{"strategy_id": 1, "at": datetime.datetime(2026, 1, 1)}])
    assert ws.load_history(wid)[0]["at"] == "2026-01-01 00:00:00"
    t = pd.DataFrame({"a": [1.5]})
    ws.save_cb(wid, "ab12cd34", t, t, None)
    results, tableau = ws.load_cb(wid)
    assert list(results) == ["ab12cd34"] and tableau == {}


def test_zip_round_trip_and_rejects(wid, session, tmp_path):
    b = session["baseline"]
    ws.save_baselines(wid, {b.id: b}, b.id)
    data = ws.to_zip(wid)
    zp = tmp_path / "w.zip"
    zp.write_bytes(data)
    wid2 = ws.from_zip(zp)
    assert wid2 != wid and list(ws.load_baselines(wid2)[0]) == [b.id]

    def bad_zip(files):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            for name, content in files.items():
                zf.writestr(name, content)
        fp = tmp_path / "bad.zip"
        fp.write_bytes(buf.getvalue())
        return fp

    with pytest.raises(ValueError):
        ws.from_zip(bad_zip({"other.json": "{}"}))
    with pytest.raises(ValueError):
        ws.from_zip(bad_zip({"workspace.json": "{}", "../evil.json": "{}"}))
    with pytest.raises(ValueError):
        ws.from_zip(bad_zip({"workspace.json": "{}", "runs/x/output.pkl": "x"}))
    with pytest.raises(ValueError):
        ws.from_zip(bad_zip({"workspace.json": '{"country": "atlantis"}'}))


def test_cleanup(wid, monkeypatch):
    assert ws.cleanup() == []  # no limit set: keep everything
    assert ws.cleanup(max_days=-1) == [wid]
    assert not ws.exists(wid)


def test_a_baseline_with_other_years_makes_the_workspace_outdated(wid, session):
    """A baseline saved before the model's years changed (Morocco: to 2050, then the
    model to 2070) is caught before anything is restored (ui/workspace.py)."""
    b = session["baseline"]
    ws.save_baselines(wid, {b.id: b}, b.id)
    baselines, _ = ws.load_baselines(wid)
    ws.check_baselines(baselines, session["ma"])  # the current data: fine
    short = b.df[b.df[session["ma"].dim_time_period] < len(b.df) - 5].reset_index(drop=True)
    old = BaselineDataset(id="old12345", label="Old", df=short, region=b.region, loaded_at=b.loaded_at,
                          n_time_periods=len(short))
    ws.save_baselines(wid, {b.id: b, old.id: old}, b.id)
    with pytest.raises(ws.OutdatedWorkspace):
        ws.check_baselines(ws.load_baselines(wid)[0], session["ma"])


def test_clear_runs_keeps_the_data(wid, session):
    b = session["baseline"]
    ws.save_baselines(wid, {b.id: b}, b.id)
    ws.save_project(wid, session["tobj"], session["pathways"])
    ws.save_settings(wid, project_links={"P1": "TX:A"})
    folder = ws.run_dir(wid, 7, b.id)
    ws.write_run_input(folder, b.df)
    r = RunResult(strategy_id=7, baseline_id=b.id, ok=True, df_output=pd.DataFrame({"time_period": [0]}), elapsed_seconds=1.0,
                  finished_at=datetime.datetime(2026, 11, 27, 12, 0))
    ws.write_run_output(folder, r, False, {})
    ws.save_history(wid, [{"strategy_id": 7, "at": datetime.datetime(2026, 11, 27)}])
    ws.save_cb(wid, b.id, pd.DataFrame({"a": [1.0]}), pd.DataFrame({"a": [1.0]}), None)
    assert ws.load_runs(wid)

    ws.clear_runs(wid)
    assert ws.load_runs(wid) == {} and ws.load_history(wid) == [] and ws.load_cb(wid) == ({}, {})
    assert ws.exists(wid)
    assert list(ws.load_baselines(wid)[0]) == [b.id]  # the data stays
    assert ws.load_settings(wid) == {"project_links": {"P1": "TX:A"}}
    _, pathways = persistence_service.import_transformations_dir(ws.project_dir(wid), session["cat"])
    assert set(pathways) == set(session["pathways"])


# -- the country's shipped data is updated after a workspace was saved ---------------


class _Value:
    def __init__(self, value=None):
        self.value = value

    def get(self):
        return self.value

    def set(self, value):
        self.value = value


def _state():
    import types

    return types.SimpleNamespace(transformers_catalog=_Value(), transformations_obj=_Value(), library_items=_Value(),
                                 transformations_revision=_Value(0), strategies_map=_Value(), project_links=_Value({}))


def test_a_new_workspace_has_the_current_data(wid):
    assert ws.has_current_data(wid)
    ws._update(wid, data_version="older")
    assert not ws.has_current_data(wid)
    ws.mark_current_data(wid)
    assert ws.has_current_data(wid)
    ws._update(wid, data_version=None)  # saved before data versions were recorded
    assert not ws.has_current_data(wid)


def test_old_ready_made_transformations_and_pathways_become_the_current_ones(wid, session):
    """Opening a workspace saved with other shipped data (ui/workspace.py): ready-made
    transformations not edited and the country's ready-made pathways become the
    current ones; edited ones and the user's own transformations and pathways stay."""
    import sisepuede.transformers as trf

    from sisepuede_tool.ui import workspace as ui_ws

    cat = session["cat"]
    tobj = transformation_service.create_transformations_collection(cat)
    items = library_service.add_library_to_collection(tobj, cat)
    pathways = {0: StrategyEntry(strategy=strategy_service.build_baseline_strategy(tobj), transformation_codes=[tobj.code_baseline])}
    pathways = pathway_service.add_country_pathways(pathways, tobj, items)
    fresh = {e.strategy.name: list(e.transformation_codes) for sid, e in pathways.items() if sid != 0}
    current = library_service.shipped_signatures()

    with_magnitude = [i for i in items if i.ok and isinstance((i.config.get("parameters") or {}).get("magnitude"), (int, float))
                      and i.config["parameters"]["magnitude"]]
    a, b = with_magnitude[0], with_magnitude[1]

    def variant(item, factor, code=None):
        config = {**item.config, "parameters": {**item.config["parameters"], "magnitude": item.config["parameters"]["magnitude"] * factor}}
        if code:
            config["identifiers"] = {**config["identifiers"], "transformation_code": code}
        return trf.Transformation(config, cat)

    old_a = variant(a, 0.5)            # as shipped with the workspace's (older) data, not edited
    edited_b = variant(b, 2.0)         # edited by the user
    mine = variant(a, 0.7, "TX:USER:MINE")
    tobj.dict_transformations.update({a.code: old_a, b.code: edited_b, mine.code: mine})
    recorded = {**current, a.code: library_service.signature(old_a)}

    country_sid, country_entry = next((sid, e) for sid, e in pathways.items() if sid != 0)
    pathways = pathway_service.set_pathway_codes(pathways, tobj, country_sid, country_entry.transformation_codes[1:])
    pathways, user_sid = pathway_service.create_pathway(pathways, tobj, "My pathway")
    pathways = pathway_service.set_pathway_codes(pathways, tobj, user_sid, [mine.code, b.code])

    ws.save_project(wid, tobj, pathways)
    ws.save_shipped(wid, recorded)

    state = _state()
    kept = ui_ws.init_catalog(state, session["baseline"], ws.project_dir(wid), shipped=ws.load_shipped(wid))
    got = state.transformations_obj.get().dict_transformations
    assert library_service.signature(got[a.code]) == current[a.code]       # old copy: the current one
    assert got[b.code].dict_parameters["magnitude"] == edited_b.dict_parameters["magnitude"] and kept == [b.code]
    assert mine.code in got
    got_pathways = state.strategies_map.get()
    names = {e.strategy.name: list(e.transformation_codes) for e in got_pathways.values()}
    for name, codes in fresh.items():
        assert names[name] == codes                                         # ready-made pathways as shipped
    assert names["My pathway"] == [mine.code, b.code]
    assert len(got_pathways) == len(fresh) + 2                              # BAU, ready-made, mine

    # a workspace saved before the record existed: every ready-made transformation is replaced
    state = _state()
    assert ui_ws.init_catalog(state, session["baseline"], ws.project_dir(wid), shipped={}) == []
    assert library_service.signature(state.transformations_obj.get().dict_transformations[b.code]) == current[b.code]


def test_the_example_baseline_becomes_the_current_one(session):
    from sisepuede_tool.ui import workspace as ui_ws

    b = session["baseline"]
    old = BaselineDataset(id="old12345", label="Example input", df=b.df.head(3), region=b.region,
                          loaded_at=b.loaded_at, n_time_periods=3)
    mine = BaselineDataset(id="mine1234", label="Mine", df=b.df, region=b.region, loaded_at=b.loaded_at,
                           n_time_periods=b.n_time_periods)
    out, default = ui_ws.with_current_example({old.id: old, mine.id: mine}, old.id, session["ma"], "Example input")
    (new_id, new), (mine_id, _) = out.items()
    assert new_id != old.id and mine_id == mine.id and default == new_id
    assert new.label == "Example input" and len(new.df) == len(b.df)
    assert ui_ws.with_current_example({mine.id: mine}, mine.id, session["ma"], "x") == ({mine.id: mine}, mine.id)
