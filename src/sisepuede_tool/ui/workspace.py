"""The session's workspace (services/workspace_service.py) in the app.

- Handshake: the browser keeps the workspace id per country in localStorage
  and sends it when it connects (`workspace_id`). A known id is restored; else
  a new workspace is made and its id stored in the browser. Until then
  `state.workspace_status` is "pending": nothing is saved and the example
  baseline isn't preloaded (page_data_input waits for "new").
- Restore: baselines, transformations and pathways (sisepuede's format), project
  links and settings, runs, history, costs & benefits. Runs still in the run
  pool for this workspace are picked up by the Run page.
- Autosave: each part when it changes (runs are written by the run pool).
- A workspace saved with other shipped data (the country's example baseline,
  library or cost factors were updated since: workspace_service.data_version) is
  brought up to date when it opens: the example baseline becomes the current one,
  the ready-made transformations the user didn't edit and the country's ready-made
  pathways become the shipped ones, and the runs (made with the old data) are
  deleted, with a message. The user's own baselines, transformations, pathways
  and edited ready-made transformations stay.
- A workspace saved with data the model no longer takes (a baseline with other
  years, e.g. to 2050 after Morocco's model moved to 2070) is not restored: a new
  one is started, with a message. A restore that fails leaves nothing behind
  (_reset_session), so the new workspace starts like any new session.
- Dialog (sidebar button): download the workspace (.zip), open one, clear it
  (after confirmation): the runs, their history and costs & benefits are
  deleted; baselines, pathways and settings stay, and the default data (the
  example baseline) is loaded again if it was removed (page_data_input). Not
  while runs are in progress (they would be saved when they finish).
- While runs are in progress, closing or reloading the page asks first.
"""

import datetime
import logging
import uuid
from typing import List

from shiny import reactive, render, ui

from sisepuede_tool import config, countries
from sisepuede_tool.models.baseline import BaselineDataset
from sisepuede_tool.models.strategy_entry import StrategyEntry
from sisepuede_tool.services import (catalog_service, i18n, input_service, library_service, pathway_service,
                                     persistence_service, strategy_service, transformation_service)
from sisepuede_tool.services import workspace_service as ws
from sisepuede_tool.ui.state import new_app_state

logger = logging.getLogger(__name__)

STORAGE_KEY = f"mrv.workspace.{countries.active().code}"

# what _restore sets: put back to a new session's values when a restore fails
_RESTORED_FIELDS = (
    "baselines", "default_baseline_id", "transformers_catalog", "transformations_obj", "library_items",
    "strategies_map", "project_links", "selected_projects", "custom_projects", "results_custom_vars",
    "run_results", "run_history", "cb_results", "cb_tableau",
)

JS = """
$(document).on('shiny:connected', function() {
  Shiny.addCustomMessageHandler('mrv-workspace', function(msg) {
    try { localStorage.setItem('%(key)s', msg.id); } catch (err) {}
    if (msg.reload) { window.mrvRunsPending = 0; window.location.reload(); }
  });
  Shiny.addCustomMessageHandler('mrv-runs-pending', function(msg) { window.mrvRunsPending = msg.n; });
});
// the id goes once the session is initialized (an input sent before that closes the session)
$(document).on('shiny:sessioninitialized', function() {
  var id = '';
  try { id = localStorage.getItem('%(key)s') || ''; } catch (err) {}
  Shiny.setInputValue('workspace_id', id, {priority: 'event'});
});
// closing or reloading while runs are in progress: the browser asks first (runs go on, results are saved)
window.addEventListener('beforeunload', function(e) {
  if (window.mrvRunsPending > 0) { e.preventDefault(); e.returnValue = ''; }
});
""" % {"key": STORAGE_KEY}


def controls_ui() -> ui.Tag:
    """Sidebar button that opens the workspace dialog."""
    return ui.input_action_link("workspace_open_dialog", i18n.t("shell.workspace"), class_="foot-link")


def init_catalog(state, baseline, project_dir=None, shipped=None) -> List[str]:
    """Transformers from the first baseline, then the transformations and pathways:
    from a saved project folder, or new (the library and the country's pathways).

    `shipped` (a project saved with other shipped data): the signatures of the
    ready-made transformations as shipped with the project's data
    (workspace_service.load_shipped). The project's copies still equal to them were
    not edited and become the current ones, as do the country's ready-made
    pathways; a project without that record has all of them replaced. Returns the
    codes of edited ready-made transformations that were kept as they were."""
    transformers_catalog = catalog_service.build_transformers_catalog(baseline.df)
    state.transformers_catalog.set(transformers_catalog)
    if project_dir is not None:
        transformations_obj, pathways = persistence_service.import_transformations_dir(project_dir, transformers_catalog)
    else:
        transformations_obj = transformation_service.create_transformations_collection(transformers_catalog)
        pathways = None
    kept: List[str] = []
    replace = None
    if shipped is not None:
        def replace(code, existing) -> bool:
            old = shipped.get(code)
            if old is None or library_service.signature(existing) == old:
                return True
            kept.append(code)
            return False
    # ready-made transformations (those not in the project come from the shipped library);
    # unusable ones are kept with an error for display
    library_items = library_service.add_library_to_collection(transformations_obj, transformers_catalog,
                                                              replace=replace)
    state.library_items.set(library_items)
    unusable = {i.code for i in library_items if not i.ok}
    links = state.project_links.get()
    state.project_links.set({k: (None if v in unusable else v) for k, v in links.items()})
    state.transformations_obj.set(transformations_obj)
    state.transformations_revision.set(state.transformations_revision.get() + 1)
    if pathways is None:
        baseline_strategy = strategy_service.build_baseline_strategy(transformations_obj)
        pathways = {0: StrategyEntry(strategy=baseline_strategy, transformation_codes=[transformations_obj.code_baseline])}
        # the country's ready-made pathways (country.yaml), ready to run or edit; for
        # Egypt NDC2.0 (strategy 6003 in ssp_egypt btr_invent) and LEP (6005: NDC +
        # LEP transformations, the example used to demonstrate Article 6 opportunities)
        pathways = pathway_service.add_country_pathways(pathways, transformations_obj, library_items)
    else:
        pathways = pathway_service.rebuild_pathways(pathways, transformations_obj)
        if shipped is not None:
            pathways = pathway_service.refresh_country_pathways(pathways, transformations_obj, library_items)
    state.strategies_map.set(pathways)
    return kept


def example_labels() -> set:
    """The example baseline's label in every language (a baseline labelled so is
    the shipped example; one the user renamed is theirs)."""
    return {i18n.t("data_input.example_label", code) for code in i18n.LANGUAGES}


def with_current_example(baselines: dict, default_id, model_attributes, label: str):
    """(baselines, default id) with the shipped example baseline(s) replaced by the
    current example input, in the same place; the user's own baselines stay."""
    examples = example_labels()
    old = [k for k, b in baselines.items() if b.label in examples]
    if not old:
        return baselines, default_id
    result = input_service.validate_baseline(input_service.load_csv(config.EXAMPLE_INPUT_PATH), model_attributes)
    if not result.ok:
        raise RuntimeError(f"the example input is not valid: {result.error}")
    new = BaselineDataset(id=uuid.uuid4().hex[:8], label=label, df=result.df, region=result.region,
                          loaded_at=datetime.datetime.now(), n_time_periods=result.n_time_periods,
                          interpolated_periods=result.interpolated_periods)
    out = {}
    for k, b in baselines.items():
        if k == old[0]:
            out[new.id] = new
        elif k not in old:
            out[k] = b
    return out, (new.id if default_id in old or default_id not in out else default_id)


def history_entry(result, meta: dict) -> dict:
    """A Run page history row from a finished run and its job's meta."""
    at = result.finished_at or datetime.datetime.now()
    return {
        "batch": meta.get("batch"), "strategy_id": result.strategy_id, "strategy_name": meta.get("strategy_name", ""),
        "baseline_id": result.baseline_id, "baseline_label": meta.get("baseline_label", ""), "ok": result.ok,
        "seconds": result.elapsed_seconds, "at": at, "error": result.error, "nemomod": bool(meta.get("nemomod")),
        "nemomod_status": result.nemomod_status, "nemomod_failed": result.nemomod_failed, "base_year": result.base_year,
    }


def _history_from_disk(wid, runs) -> list:
    """history.json, plus runs that finished while no page was open (newest first)."""
    history = []
    for h in ws.load_history(wid):
        try:
            h["at"] = datetime.datetime.fromisoformat(str(h["at"]))
        except (KeyError, ValueError):
            continue
        history.append(h)
    seen = {(h["strategy_id"], h["baseline_id"], h["at"]) for h in history}
    for (sid, bid), (r, meta) in runs.items():
        if r.finished_at is not None and (sid, bid, r.finished_at) not in seen:
            history.append(history_entry(r, meta))
    return sorted(history, key=lambda h: h["at"], reverse=True)


def server(input, session, state) -> None:
    def _t(key, **fmt):
        return i18n.t(f"shell.{key}", state.lang(), **fmt)

    def ready() -> bool:
        return state.workspace_status.get() in ("new", "restored")

    # -- handshake and restore ------------------------------------------------

    @reactive.effect
    @reactive.event(input.workspace_id)
    async def _connect():
        if state.workspace_status.get() != "pending":
            return
        wid = input.workspace_id()
        if ws.exists(wid):
            try:
                _restore(wid)
                state.workspace_id.set(wid)
                state.workspace_status.set("restored")
                return
            except ws.OutdatedWorkspace as e:
                logger.warning("workspace %s is outdated (%s); starting a new one", wid, e)
                _reset_session()
                ui.notification_show(_t("workspace_outdated"), type="warning", duration=None)
            except Exception:
                logger.exception("workspace %s could not be restored; starting a new one", wid)
                _reset_session()
                ui.notification_show(_t("workspace_restore_failed"), type="error", duration=None)
        wid = ws.new_id()
        ws.create(wid)
        state.workspace_id.set(wid)
        state.workspace_status.set("new")
        await session.send_custom_message("mrv-workspace", {"id": wid})

    def _reset_session() -> None:
        """Back to a new session's values: nothing of a workspace that failed to
        restore stays (a new workspace would save it, and the example baseline
        would not load)."""
        fresh = new_app_state()
        for name in _RESTORED_FIELDS:
            getattr(state, name).set(getattr(fresh, name).get())

    def _restore(wid: str) -> None:
        baselines, default_id = ws.load_baselines(wid)
        model_attributes = state.model_attributes.get() or catalog_service.build_model_attributes()
        ws.check_baselines(baselines, model_attributes)  # before any state is set
        # saved with other shipped data (the country's data was updated): the example
        # baseline, the ready-made transformations not edited and the ready-made
        # pathways become the current ones; the runs, made with the old data, go
        update = bool(baselines) and not ws.has_current_data(wid)
        kept: List[str] = []
        if update:
            baselines, default_id = with_current_example(baselines, default_id, model_attributes,
                                                         i18n.t("data_input.example_label", state.lang()))
            ws.clear_runs(wid)
        settings = ws.load_settings(wid)
        if settings.get("project_links") is not None:
            state.project_links.set(settings["project_links"])
        if baselines:
            state.baselines.set(baselines)
            state.default_baseline_id.set(default_id)
            kept = init_catalog(state, baselines[default_id] if default_id else next(iter(baselines.values())),
                                ws.project_dir(wid), shipped=ws.load_shipped(wid) if update else None)
        if update:
            ws.save_baselines(wid, baselines, default_id)
            ws.save_project(wid, state.transformations_obj.get(), state.strategies_map.get())
            ws.save_shipped(wid, library_service.shipped_signatures())
            ws.mark_current_data(wid)
            logger.info("workspace %s brought up to the current data (%s); %d edited transformations kept",
                        wid, ws.data_version(), len(kept))
        known = set(state.transformations_obj.get().dict_transformations) if state.transformations_obj.get() else set()
        if settings.get("project_links") is not None:
            state.project_links.set({k: (v if v in known else None) for k, v in settings["project_links"].items()})
        if settings.get("selected_projects") is not None:
            state.selected_projects.set(settings["selected_projects"])
        if settings.get("custom_projects") is not None:
            state.custom_projects.set(settings["custom_projects"])
        if settings.get("results_custom_vars") is not None:
            state.results_custom_vars.set(settings["results_custom_vars"])
        pathways = state.strategies_map.get()
        runs = {k: v for k, v in ws.load_runs(wid).items() if k[1] in baselines and k[0] in pathways}
        state.run_results.set({k: r for k, (r, _) in runs.items()})
        state.run_history.set(_history_from_disk(wid, runs))
        cb_results, cb_tableau = ws.load_cb(wid)
        state.cb_results.set({b: v for b, v in cb_results.items() if b in baselines})
        state.cb_tableau.set({b: v for b, v in cb_tableau.items() if b in baselines})
        if update:
            text = _t("workspace_data_updated")
            if kept:
                text += " " + _t("workspace_data_kept", n=len(kept))
            ui.notification_show(text, type="warning", duration=None)
        elif baselines:
            ui.notification_show(_t("workspace_restored"), type="message")

    # -- autosave ---------------------------------------------------------------

    @reactive.effect
    def _save_baselines():
        baselines, default_id = state.baselines.get(), state.default_baseline_id.get()
        with reactive.isolate():
            if ready():
                ws.save_baselines(state.workspace_id.get(), baselines, default_id)

    @reactive.effect
    def _save_project():
        state.transformations_revision.get()
        pathways = state.strategies_map.get()
        with reactive.isolate():
            tobj = state.transformations_obj.get()
            if ready() and tobj is not None and pathways:
                ws.save_project(state.workspace_id.get(), tobj, pathways)
                ws.save_shipped(state.workspace_id.get(), library_service.shipped_signatures())

    @reactive.effect
    def _save_settings():
        settings = {
            "project_links": state.project_links.get(), "selected_projects": state.selected_projects.get(),
            "custom_projects": state.custom_projects.get(), "results_custom_vars": state.results_custom_vars.get(),
        }
        with reactive.isolate():
            if ready():
                ws.save_settings(state.workspace_id.get(), **settings)

    @reactive.effect
    def _save_history():
        history = state.run_history.get()
        with reactive.isolate():
            if ready():
                ws.save_history(state.workspace_id.get(), history)

    # the first save after the handshake (a new workspace saves what the session has)
    @reactive.effect
    @reactive.event(state.workspace_status)
    def _first_save():
        if state.workspace_status.get() == "new":
            wid = state.workspace_id.get()
            ws.save_baselines(wid, state.baselines.get(), state.default_baseline_id.get())

    # -- dialog -------------------------------------------------------------------

    @reactive.effect
    @reactive.event(input.workspace_open_dialog)
    def _dialog():
        ui.modal_show(ui.modal(
            ui.p(_t("workspace_saved")),
            ui.div(ui.download_button("workspace_download", _t("workspace_download"), class_="btn-sm"), class_="mb-3"),
            ui.input_file("workspace_upload", _t("workspace_open"), accept=[".zip"], button_label=_t("workspace_choose")),
            ui.hr(),
            ui.p(_t("workspace_new_body"), class_="small muted"),
            ui.input_action_button("workspace_new", _t("workspace_new"), class_="btn-sm btn-outline-danger"),
            title=_t("workspace"), easy_close=True, footer=ui.modal_button(_t("close")),
        ))

    @render.download(filename=lambda: f"workspace_{countries.active().code}_{datetime.date.today():%Y%m%d}.zip")
    def workspace_download():
        wid = state.workspace_id.get()
        yield ws.to_zip(wid) if wid and ws.exists(wid) else b""

    @reactive.effect
    @reactive.event(input.workspace_new)
    def _confirm_new():
        ui.modal_show(ui.modal(
            ui.p(_t("workspace_new_body")),
            title=_t("workspace_new_title"),
            footer=ui.TagList(ui.modal_button(_t("cancel")),
                              ui.input_action_button("workspace_new_confirm", _t("workspace_new_confirm"),
                                                     class_="btn-danger")),
        ))

    @reactive.effect
    @reactive.event(input.workspace_new_confirm)
    def _clear():
        ui.modal_remove()
        if state.run_jobs.get():
            ui.notification_show(_t("workspace_clear_busy"), type="warning")
            return
        wid = state.workspace_id.get()
        if wid and ready():
            ws.clear_runs(wid)
        state.run_results.set({})
        state.run_history.set([])
        state.cb_results.set({})
        state.cb_tableau.set({})
        state.workspace_cleared.set(state.workspace_cleared.get() + 1)
        ui.notification_show(_t("workspace_cleared"), type="message")

    @reactive.effect
    @reactive.event(input.workspace_upload)
    async def _open():
        files = input.workspace_upload()
        if not files:
            return
        try:
            wid = ws.from_zip(files[0]["datapath"])
        except Exception as e:
            ui.notification_show(_t("workspace_open_failed", error=e), type="error", duration=None)
            return
        state.workspace_status.set("pending")
        await session.send_custom_message("mrv-workspace", {"id": wid, "reload": True})
