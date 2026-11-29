"""Run page: pick baseline x pathway cells, then run.

Business as usual (strategy 0) runs automatically for every baseline that
has any pathway selected: it's the reference for Costs & Benefits. It can
also be run on its own (its column is a normal checkbox).

Runs go to the server's run pool (services/run_pool.py): worker processes,
each with its own Julia, several runs at once. The page stays usable; runs
waiting or running are listed at the top of the history, and their results
are collected as they finish (also after a reload: ui/workspace.py keeps the
workspace, and runs still in the pool are picked up). The only per-run toggle in basic mode is the
NemoMod electricity run; sector selection and the C&B reference strategy are
advanced options (the sector selection also lets users work around upstream
model bugs by excluding a sector).

Every result is appended to `state.run_history`, and failures are also
written to the server log. Costs & benefits are computed for a baseline once
none of its runs is still going.
"""

import datetime
import json
import logging
import math
import statistics
import time

from shiny import module, reactive, render, ui
from shiny.module import resolve_id

from sisepuede_tool.models.run_result import RunResult
from sisepuede_tool.services import (cost_benefit_service, i18n, pathway_service, persistence_service, run_pool,
                                     workspace_service)
from sisepuede_tool.ui import workspace
from sisepuede_tool.services import transformer_metadata_service as tms
from sisepuede_tool.ui.components.info_tip import info_tip
from sisepuede_tool.ui.state import AppState

logger = logging.getLogger(__name__)

_SECTOR_CHOICES = ["AFOLU", "Circular Economy", "Energy", "IPPU", "Socioeconomic"]  # sisepuede sector names


def _sector_choices() -> dict:
    return {s: i18n.t(f"sectors.{s.lower().replace(' ', '_')}") for s in _SECTOR_CHOICES}

_BAU = pathway_service.BAU_STRATEGY_ID
# rough per-scenario durations used until this session has its own timings
_ETA_DEFAULT_S = {True: 150.0, False: 15.0}


@module.ui
def page_run_ui():
    return ui.div(
        ui.div(
            ui.div(
                ui.div(ui.span(i18n.t("run.what_to_run"), class_="section-label"), class_="box-head"),
                ui.output_ui("matrix"),
                ui.div(i18n.t("run.bau_note"), class_="small muted"),
                ui.div(
                    ui.input_switch("run_energy_production", i18n.t("run.dispatch_switch"), value=False),
                    ui.div(i18n.t("run.dispatch_help"), class_="small muted"),
                    ui.output_ui("dispatch_advice"),
                ),
                ui.div(
                    ui.div(
                        ui.span(i18n.t("run.sectors_title"), class_="section-label"),
                        ui.span(i18n.t("run.advanced_tag"), class_="adv-tag"),
                    ),
                    ui.input_checkbox_group(
                        "sectors_run", None, choices=_sector_choices(), selected=_SECTOR_CHOICES, inline=True
                    ),
                    ui.tags.small(i18n.t("run.sectors_help"), class_="muted d-block"),
                    ui.input_select("cb_base_strategy", i18n.t("run.cb_reference"), choices={}),
                    class_="adv-only adv-box",
                ),
                ui.input_action_button("run_btn", i18n.t("run.run_button"), class_="btn-primary"),
                ui.output_ui("run_estimate"),
                ui.output_ui("workers"),
                class_="box",
            ),
            ui.div(
                ui.div(
                    ui.span(i18n.t("run.history_title"), class_="section-label"),
                    ui.output_ui("history_meta", inline=True),
                    class_="box-head",
                ),
                ui.output_ui("history"),
                class_="box",
            ),
            class_="run-grid",
        ),
    )


@module.server
def page_run_server(input, output, session, state: AppState):
    history_event_id = resolve_id("history_event")
    batch_counter = reactive.Value(0)

    def _t(key, **fmt):
        return i18n.t(f"run.{key}", state.lang(), **fmt)

    def _baseline_label(h) -> str:
        # the baseline's label now (the example's follows the language), else the one it had when run
        b = state.baselines.get().get(h["baseline_id"])
        return b.label if b is not None else h["baseline_label"]

    def _tn(key, n, **fmt):
        return i18n.tn(f"run.{key}", n, state.lang(), **fmt)

    def _strategy_name(sid, pathways) -> str:
        return i18n.baseline_name("run.bau", state.lang()) if sid == _BAU else pathways[sid].strategy.name

    @reactive.calc
    def axes():
        """(baseline ids, strategy ids) shown in the matrix; BAU first."""
        baselines = state.baselines.get()
        pathways = state.strategies_map.get()
        sids = ([_BAU] if _BAU in pathways else []) + pathway_service.pathway_ids(pathways)
        return list(baselines.keys()), sids

    def _cell_id(i: int, j: int) -> str:
        return f"cell_{i}_{j}"

    def _ticked(cell_id: str) -> bool:
        # a redraw (new pathway, renamed baseline, ...) keeps what the user ticked; new cells start ticked
        with reactive.isolate():
            return bool(input[cell_id]()) if cell_id in input else True

    @render.ui
    @i18n.keep_inputs(state.lang)
    def matrix():
        bids, sids = axes()
        baselines = state.baselines.get()
        pathways = state.strategies_map.get()
        if not bids:
            return ui.div(
                _t("load_baseline_first"),
                ui.tags.button(_t("go_baseline"), class_="link-btn d-block mt-1", onclick="mrvGoTo('data_input')"),
                class_="info-box",
            )
        if len(sids) <= 1:
            note = ui.div(
                _t("no_pathways") + " ",
                ui.tags.button(_t("build_pathway"), class_="link-btn", onclick="mrvGoTo('pathways')"),
                class_="info-box",
            )
        else:
            note = None
        head = [ui.tags.th(_t("col_baseline"))] + [ui.tags.th(_strategy_name(sid, pathways)) for sid in sids]
        rows = []
        for i, bid in enumerate(bids):
            cells = [ui.tags.td(ui.span(baselines[bid].label, class_="mono"))]
            for j, sid in enumerate(sids):
                cells.append(
                    ui.tags.td(ui.input_checkbox(_cell_id(i, j), None, value=_ticked(_cell_id(i, j))), class_="bau" if sid == _BAU else None)
                )
            rows.append(ui.tags.tr(*cells))
        return ui.TagList(note, ui.tags.table(ui.tags.thead(ui.tags.tr(*head)), ui.tags.tbody(*rows), class_="matrix"))

    def selected_combinations():
        """[(strategy_id, baseline_id)], BAU added for every baseline used."""
        bids, sids = axes()
        combos = []
        for i, bid in enumerate(bids):
            picked = []
            for j, sid in enumerate(sids):
                cid = _cell_id(i, j)
                if cid in input and input[cid]():
                    picked.append(sid)
            if picked and _BAU in state.strategies_map.get() and _BAU not in picked:
                picked.insert(0, _BAU)
            combos += [(sid, bid) for sid in picked]
        return combos

    def _eta_seconds(n: int, nemomod: bool) -> float:
        past = [h["seconds"] for h in state.run_history.get() if h["ok"] and h.get("nemomod") == nemomod]
        per = statistics.median(past) if past else _ETA_DEFAULT_S[nemomod]
        return math.ceil(n / run_pool.pool().size) * per  # the workers run side by side

    @render.ui
    def run_estimate():
        combos = selected_combinations()
        if not combos:
            return ui.div(_t("select_cell"), class_="small muted")
        eta = _eta_seconds(len(combos), bool(input.run_energy_production()))
        eta_txt = _t("eta_min", n=eta / 60) if eta >= 90 else _t("eta_s", n=max(eta, 1))
        n_bau = sum(1 for sid, _ in combos if sid == _BAU)
        return ui.div(_tn("estimate", len(combos), bau=n_bau, eta=eta_txt), class_="small muted")

    @render.ui
    def workers():
        info = run_pool.pool().info()
        if info["broken"]:
            return ui.div(_t("workers_broken", error=info["broken"]), class_="err small")
        if info["ready"] < info["workers"]:
            reactive.invalidate_later(2.0)
        if not info["ready"]:
            return ui.div(_t("workers_starting"), class_="small muted")
        return ui.div(_t("workers_ready", ready=info["ready"], n=info["workers"]), class_="small muted")

    @render.ui
    def dispatch_advice():
        """Which selected transformations need the electricity dispatch (attribute table flags)."""
        tx = state.transformations_obj.get()
        state.transformations_revision.get()
        if tx is None:
            return None
        pathways = state.strategies_map.get()
        sids = {sid for sid, _ in selected_combinations() if sid != _BAU and sid in pathways}
        if not sids:
            return None
        meta, tk = state.transformer_metadata.get(), state.transformers_catalog.get()
        cards = {}

        def card(code):
            if code not in cards:
                cards[code] = tms.get_card(code, meta, tk=tk)
            return cards[code]

        needs = pathway_service.electricity_needs([pathways[s] for s in sorted(sids)], tx, lambda c: card(c)["electricity_need"])
        n, m = len(needs["needed"]), len(needs["optional"])
        on = bool(input.run_energy_production())
        # a short explanation in the ⓘ bubble; each transformer's own note is on the Pathways page
        tip = []
        if n:
            tip.append(_t("tip_needed"))
        if m:
            tip.append(_tn("tip_optional", m))
        tip.append(_t("tip_pathways"))
        more = info_tip(" ".join(tip), class_="tip-right")
        if not n:
            return ui.div(_t("none_needs") + " ", more, class_="small muted mt-1")
        if on:
            return ui.div(_tn("covers", n) + " ", more, class_="ok-box small mt-1")
        return ui.div(
            ui.tags.b(_tn("needs", n) + " "),
            _t("missing_effect") + " ",
            more,
            class_="warn-box small mt-1",
        )

    @reactive.effect
    def _sync_cb_base_strategy_choices():
        pathways = state.strategies_map.get()
        choices = {str(sid): _strategy_name(sid, pathways) for sid in pathways}
        current = input.cb_base_strategy() if "cb_base_strategy" in input else None
        selected = current if current in choices else (str(_BAU) if str(_BAU) in choices else next(iter(choices), None))
        ui.update_select("cb_base_strategy", choices=choices, selected=selected)

    def _cb_base_id():
        raw = input.cb_base_strategy() if "cb_base_strategy" in input else None
        return int(raw) if raw else _BAU

    def _run_cost_benefit(baseline_ids, cb_base_strategy_id, run_results):
        cb_wrapper = state.cb_wrapper.get()
        strategies_map = state.strategies_map.get()
        if cb_wrapper is None or cb_base_strategy_id not in strategies_map:
            return
        code_strat_base = strategies_map[cb_base_strategy_id].strategy.code
        model_attributes = state.model_attributes.get()

        cb_results = dict(state.cb_results.get())
        cb_tableau = dict(state.cb_tableau.get())
        for baseline_id in baseline_ids:
            base_result = run_results.get((cb_base_strategy_id, baseline_id))
            if base_result is None or not base_result.ok:
                fmt = {"baseline": baseline_id, "reference": code_strat_base}
                logger.warning(i18n.t("run.cb_skipped", i18n.DEFAULT_LANG, **fmt))
                ui.notification_show(_t("cb_skipped", **fmt), type="warning")
                continue
            strategy_ids = sorted(
                sid for (sid, bid), r in run_results.items() if bid == baseline_id and r.ok and sid in strategies_map
            )
            if strategy_ids == [cb_base_strategy_id]:  # only the reference ran: nothing to compare yet
                continue
            try:
                df_wide = cost_benefit_service.build_wide_results(run_results, baseline_id, strategy_ids, model_attributes)
                df_cb, df_attr_variable, cb_data = cost_benefit_service.calculate_cost_benefit_detail(
                    cb_wrapper, df_wide, strategies_map, code_strat_base
                )
            except Exception as e:
                logger.exception("costs & benefits failed for baseline %s", baseline_id)
                ui.notification_show(_t("cb_failed", baseline=baseline_id, error=e), type="warning")
                continue
            cb_results[baseline_id] = (df_cb, df_attr_variable)
            cb_tableau[baseline_id] = cb_data
            if state.workspace_id.get():
                workspace_service.save_cb(state.workspace_id.get(), baseline_id, df_cb, df_attr_variable, cb_data)
        state.cb_results.set(cb_results)
        state.cb_tableau.set(cb_tableau)

    def _execute(combinations):
        """Queue the runs in the run pool (services/run_pool.py). The pathway is
        applied to the baseline here; the model runs in a worker. Results come
        back in _collect()."""
        baselines = state.baselines.get()
        strategies_map = state.strategies_map.get()
        pool = run_pool.pool()
        if pool.broken:
            ui.notification_show(_t("workers_broken", error=pool.broken), type="error", duration=None)
            return
        sectors = list(input.sectors_run())
        nemomod = bool(input.run_energy_production())
        cb_base = _cb_base_id()
        if cb_base in strategies_map:
            for bid in {bid for _, bid in combinations}:
                if (cb_base, bid) not in combinations:
                    combinations = [(cb_base, bid)] + combinations

        batch = batch_counter.get() + 1
        batch_counter.set(batch)
        wid = state.workspace_id.get()
        jobs = dict(state.run_jobs.get())
        failed = []
        # sisepuede's Strategies collection of the pathways (persistence_service.build_strategies)
        strategies = persistence_service.build_strategies(strategies_map, state.transformations_obj.get())
        for strategy_id, baseline_id in combinations:
            baseline = baselines[baseline_id]
            entry = strategies_map[strategy_id]
            meta = {"batch": batch, "strategy_name": _strategy_name(strategy_id, strategies_map),
                    "baseline_label": baseline.label, "nemomod": nemomod, "cb_base": cb_base}
            try:
                strategy = strategies.get_strategy(strategy_id)
                if strategy is None:
                    raise ValueError(f"sisepuede could not build pathway {strategy_id}")
                df_input = strategy(df_input=baseline.df)
            except Exception as e:  # a transformation that can't be applied: fails here, no model run
                logger.warning("run failed: strategy %s x baseline %s: %s", strategy_id, baseline.label, e)
                failed.append((RunResult(strategy_id=strategy_id, baseline_id=baseline_id, ok=False, error=str(e),
                                         finished_at=datetime.datetime.now()), meta))
                continue
            out_dir = None
            if wid:
                folder = workspace_service.run_dir(wid, strategy_id, baseline_id)
                workspace_service.write_run_input(folder, df_input)
                out_dir = str(folder)
            job_id = pool.submit(run_pool.Job(
                strategy_id, baseline_id, df_input, baseline.region, nemomod, sectors,
                base_year=entry.base_year, owner=wid, out_dir=out_dir, meta=meta,
            ))
            jobs[job_id] = {**meta, "strategy_id": strategy_id, "baseline_id": baseline_id}
        state.run_jobs.set(jobs)
        if failed:
            _finish(failed)
        n = len(combinations) - len(failed)
        if n:
            ui.notification_show(_tn("queued", n), type="message")

    def _finish(done):
        """Finished runs [(RunResult, meta)] into the results and the history; the
        costs & benefits of each baseline once none of its runs is still going."""
        run_results = dict(state.run_results.get())
        new_history = []
        for r, meta in done:
            if r.nemomod_failed:
                logger.warning("NemoMod %s: strategy %s x baseline %s; electricity outputs set to 0",
                               r.nemomod_status, r.strategy_id, meta.get("baseline_label"))
            if not r.ok:
                logger.warning("run failed: strategy %s x baseline %s: %s", r.strategy_id, meta.get("baseline_label"), r.error)
            run_results[(r.strategy_id, r.baseline_id)] = r
            new_history.append(workspace.history_entry(r, meta))
        state.run_results.set(run_results)
        state.run_history.set(sorted(new_history, key=lambda h: h["at"], reverse=True) + state.run_history.get())

        # a batch finished: its summary, as the Run page always gave it
        still = {j["batch"] for j in state.run_jobs.get().values()}
        for batch in sorted({h["batch"] for h in new_history} - still):
            rows = [h for h in state.run_history.get() if h.get("batch") == batch]
            n_ok = sum(1 for h in rows if h["ok"])
            fmt = {"ok": n_ok, "failed": len(rows) - n_ok}
            logger.info(i18n.tn("run.ran", len(rows), i18n.DEFAULT_LANG, **fmt))
            ui.notification_show(_tn("ran", len(rows), **fmt), type="message" if n_ok == len(rows) else "warning")
            # completed, but the electricity model had no solution: say so, and don't let it fade
            infeasible = [h for h in rows if h.get("nemomod_failed")]
            if infeasible:
                names = i18n.t("results.list_sep", state.lang()).join(
                    dict.fromkeys(i18n.baseline_name("run.bau", state.lang()) if h["strategy_id"] == _BAU else h["strategy_name"] for h in infeasible)
                )
                ui.notification_show(_t("nemomod_failed_notice", names=names, status=infeasible[0]["nemomod_status"]),
                                     type="error", duration=None)

        busy = {j["baseline_id"] for j in state.run_jobs.get().values()}
        ready = sorted({r.baseline_id for r, _ in done} - busy)
        if ready:
            cb_base = next((m.get("cb_base") for _, m in done if m.get("cb_base") is not None), _BAU)
            _run_cost_benefit(ready, cb_base, run_results)

    # runs in the pool: collected every second while there are any
    @reactive.effect
    def _collect():
        jobs = state.run_jobs.get()
        if not jobs:
            return
        reactive.invalidate_later(1.0)
        pool = run_pool.pool()
        known = {st.job.id for st in pool.states()}
        done, left = [], dict(jobs)
        for job_id, meta in jobs.items():
            st = pool.collect(job_id)
            if st is not None:
                r = st.result
                r.df_input = st.job.df_input
                done.append((r, meta))
                left.pop(job_id)
            elif job_id not in known:  # collected by another tab of the same workspace
                left.pop(job_id)
        if len(left) != len(jobs):
            with reactive.isolate():
                state.run_jobs.set(left)
            if done:
                with reactive.isolate():
                    _finish(done)

    # runs of this workspace still in the pool (the page was reloaded during a batch)
    @reactive.effect
    def _adopt():
        if state.workspace_status.get() != "restored":
            return
        with reactive.isolate():
            wid = state.workspace_id.get()
            jobs = dict(state.run_jobs.get())
            for st in run_pool.pool().states(owner=wid):
                if st.job.id not in jobs:
                    jobs[st.job.id] = {**st.job.meta, "strategy_id": st.job.strategy_id, "baseline_id": st.job.baseline_id}
                    batch_counter.set(max(batch_counter.get(), st.job.meta.get("batch") or 0))
            state.run_jobs.set(jobs)

    # the browser asks before closing the page while runs are in progress
    @reactive.effect
    async def _tell_browser():
        await session.send_custom_message("mrv-runs-pending", {"n": len(state.run_jobs.get())})

    @reactive.effect
    @reactive.event(input.run_btn)
    def _on_run():
        combos = selected_combinations()
        if not combos:
            ui.notification_show(_t("select_cell_error"), type="error")
            return
        _execute(combos)

    @reactive.effect
    @reactive.event(input.history_event)
    def _on_history_event():
        ev = input.history_event() or {}
        if ev.get("type") == "retry":
            sid, bid = int(ev["strategy_id"]), ev["baseline_id"]
            if sid in state.strategies_map.get() and bid in state.baselines.get():
                _execute([(sid, bid)])
            else:
                ui.notification_show(_t("no_longer_exists"), type="error")

    @render.ui
    def history_meta():
        history = state.run_history.get()
        if not history:
            return None
        return ui.span(_tn("runs_this_session", len(history)), class_="small muted")

    def _job_rows():
        """Runs waiting or running in the pool, oldest first."""
        jobs = state.run_jobs.get()
        if not jobs:
            return []
        reactive.invalidate_later(2.0)
        states = {st.job.id: st for st in run_pool.pool().states()}
        rows = []
        for job_id, meta in jobs.items():
            st = states.get(job_id)
            running = st is not None and st.status == run_pool.RUNNING
            since = (time.time() - st.started) if running and st.started else None
            name = i18n.baseline_name("run.bau", state.lang()) if meta["strategy_id"] == _BAU else meta.get("strategy_name", "")
            rows.append(ui.tags.tr(
                ui.tags.td(ui.div(
                    ui.div(name, style="font-weight:500"),
                    ui.div(meta.get("baseline_label", "") + (" · NemoMod" if meta.get("nemomod") else ""), class_="code"),
                )),
                ui.tags.td(ui.span(_t("status_running") if running else _t("status_waiting"),
                                   class_="pill pill-run" if running else "pill pill-mute")),
                ui.tags.td(_t("seconds", n=since) if since is not None else "", class_="mono"),
                ui.tags.td(""),
                ui.tags.td(""),
            ))
        return rows

    @render.ui
    def history():
        history = state.run_history.get()
        pending = _job_rows()
        if not history and not pending:
            return ui.div(_t("no_runs"), class_="small muted")
        rows = list(pending)
        for h in history:
            if not h["ok"]:
                status = ui.span(_t("status_failed"), class_="pill pill-err")
            elif h.get("nemomod_failed"):
                status = ui.span(_t("status_done_infeasible"), class_="pill pill-warn")
            else:
                status = ui.span(_t("status_done"), class_="pill pill-ok")
            if h["ok"]:
                action = ui.tags.button(_t("view_results"), class_="link-btn", onclick="mrvGoTo('output_explorer')")
            else:
                payload = json.dumps({"type": "retry", "strategy_id": h["strategy_id"], "baseline_id": h["baseline_id"]})
                action = ui.tags.button(
                    _t("retry"),
                    class_="link-btn",
                    onclick=f"Shiny.setInputValue({json.dumps(history_event_id)}, {payload}, {{priority: 'event'}});",
                )
            scenario = ui.div(
                ui.div(i18n.baseline_name("run.bau", state.lang()) if h["strategy_id"] == _BAU else h["strategy_name"], style="font-weight:500"),
                ui.div(_baseline_label(h) + (" · NemoMod" if h.get("nemomod") else ""), class_="code"),
                ui.div((h["error"] or "")[:400], class_="err") if not h["ok"] else None,
                ui.div(_t("nemomod_failed_row", status=h["nemomod_status"]), class_="err") if h.get("nemomod_failed") else None,
            )
            rows.append(
                ui.tags.tr(
                    ui.tags.td(scenario),
                    ui.tags.td(status),
                    ui.tags.td(_t("seconds", n=h["seconds"]), class_="mono"),
                    ui.tags.td(f"{h['at']:%H:%M}", class_="mono"),
                    ui.tags.td(action),
                )
            )
        cols = [_t(f"col_{c}") for c in ("scenario", "status", "time", "at")]
        head = ui.tags.tr(*[ui.tags.th(c) for c in (*cols, "")])
        return ui.tags.table(ui.tags.thead(head), ui.tags.tbody(*rows), class_="history")
