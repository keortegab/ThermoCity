"""Servidor web ligero (Starlette + Uvicorn + WebSockets) para ThermoCity Lab.

Desacopla la simulación física (paso fijo dt = 0.05 s) del renderizado del navegador
(requestAnimationFrame a 60 FPS), transmitiendo únicamente el estado necesario con orjson.
"""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import threading
import time
from typing import Any, Dict, List, Optional, Set
import uuid

import orjson
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Mount, Route, WebSocketRoute
from starlette.staticfiles import StaticFiles
from starlette.websockets import WebSocket, WebSocketDisconnect

from thermocity_lab import REPO_ROOT, ensure_thermocity_path
from thermocity_lab.experiments import (
    EXPERIMENT_PRESETS,
    SWEEPABLE_VARIABLES,
    list_all_saved_runs,
    load_saved_run_series,
    run_experiment_sweep,
)
from thermocity_lab.physics import (
    LabSimulationSession,
    compute_live_spatial_density,
    load_baseline_config,
    safe_with_overrides,
)
from thermocity_lab.theory_content import (
    MODEL_IMPLEMENTATION_NOTES,
    THEORY_CARDS,
    THEORY_INTRO,
    THEORY_SECTION_TITLE,
    evaluate_theory_calculator,
)

ensure_thermocity_path()

from thermocity.config import QUADRANTS, ThermoCityConfig  # noqa: E402
from thermocity.observables.commerce import economic_history_to_dataframe  # noqa: E402
from thermocity.simulation.persistence import save_simulation_result  # noqa: E402

STATIC_DIR = Path(__file__).resolve().parent / "static"


def _json_response(data: Any, status_code: int = 200) -> Response:
    return Response(
        content=orjson.dumps(data, option=orjson.OPT_NON_STR_KEYS),
        status_code=status_code,
        media_type="application/json",
    )


class SimulationCoordinator:
    """Thread-safe coordinator driving the decoupled physics loop and WebSocket clients."""

    def __init__(self) -> None:
        self.base_config: ThermoCityConfig = load_baseline_config()
        self.session: LabSimulationSession = LabSimulationSession(
            self.base_config,
            seed=self.base_config.simulation.seed,
            record_snapshots=False,
        )
        self.running: bool = False
        self.speed: float = 1.0
        self.clients: Set[WebSocket] = set()
        self._lock = threading.Lock()
        self._task: Optional[asyncio.Task[None]] = None
        self._stop_event = asyncio.Event()
        self.experiment_jobs: Dict[str, Dict[str, Any]] = {}

    def start_loop(self) -> None:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop())

    async def stop_loop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass

    async def _broadcast(self, payload: Dict[str, Any]) -> None:
        if not self.clients:
            return
        raw = orjson.dumps(payload, option=orjson.OPT_NON_STR_KEYS).decode("utf-8")
        dead: List[WebSocket] = []
        for ws in list(self.clients):
            try:
                await ws.send_text(raw)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.clients.discard(ws)

    async def _run_loop(self) -> None:
        """Advance physics at exact speed multiplier while capping WS broadcast at <=30 Hz."""
        dt_s = self.session.dt_s  # 0.05 s
        next_tick = time.perf_counter()
        no_client_since: Optional[float] = None
        while not self._stop_event.is_set():
            if not self.running:
                no_client_since = None
                next_tick = time.perf_counter()
                await asyncio.sleep(0.03)
                continue

            if len(self.clients) == 0:
                if no_client_since is None:
                    no_client_since = time.perf_counter()
                elif time.perf_counter() - no_client_since > 30.0:
                    with self._lock:
                        self.running = False
                    no_client_since = None
                    continue
            else:
                no_client_since = None

            speed = max(0.25, min(20.0, self.speed))
            # Target wall-clock broadcast interval: 50ms at 1x, 33ms at >=2x
            broadcast_interval = 0.05 if speed <= 1.0 else (0.033 if speed >= 1.5 else 0.05 / speed)
            steps_per_tick = max(1, int(round((speed * broadcast_interval) / dt_s)))
            wall_interval = (steps_per_tick * dt_s) / speed

            frame_payload: Optional[Dict[str, Any]] = None
            finished_now = False
            with self._lock:
                if self.running and not self.session.is_finished:
                    t_start = time.perf_counter()
                    done = 0
                    while done < steps_per_tick and not self.session.is_finished:
                        self.session.step_one()
                        done += 1
                    compute_ms = (time.perf_counter() - t_start) * 1000.0
                    frame = self.session.build_live_frame()
                    frame["perf"]["batch_ms"] = round(compute_ms, 3)
                    frame["perf"]["steps_batch"] = done
                    frame["perf"]["wall_interval_ms"] = round(wall_interval * 1000.0, 2)
                    frame["running"] = not self.session.is_finished
                    frame["speed"] = self.speed
                    frame_payload = {"type": "frame", "frame": frame}
                    if self.session.is_finished:
                        self.running = False
                        finished_now = True

            if frame_payload is not None:
                await self._broadcast(frame_payload)
            if finished_now:
                await self._broadcast({"type": "status", "running": False, "finished": True})

            next_tick += wall_interval
            now = time.perf_counter()
            delay = next_tick - now
            if delay < 0.001:
                # Never starve asyncio loop if CPU falls behind at extreme speed
                next_tick = now
                await asyncio.sleep(0.001)
            else:
                await asyncio.sleep(delay)

    def get_snapshot_state(self) -> Dict[str, Any]:
        with self._lock:
            frame = self.session.build_live_frame()
            frame["running"] = self.running
            frame["speed"] = self.speed
            return {
                "config": self.session.config.model_dump(),
                "geometry": self.session.build_geometry_payload(),
                "frame": frame,
            }

    def get_series_payload(self) -> Dict[str, Any]:
        with self._lock:
            obs = self.session.state.observable_series
            stride = max(1, len(obs) // 360)
            sampled = obs[::stride]
            if obs and sampled and sampled[-1] is not obs[-1]:
                sampled = list(sampled) + [obs[-1]]

            # Replace NaN with None for valid JSON
            clean_obs: List[Dict[str, Any]] = []
            for row in sampled:
                clean_row = {}
                for k, v in row.items():
                    if isinstance(v, float) and (v != v):  # NaN check
                        clean_row[k] = None
                    else:
                        clean_row[k] = v
                clean_obs.append(clean_row)

            econ_df = economic_history_to_dataframe(self.session.state.economic_history)
            econ_rows = []
            if not econ_df.empty:
                econ_rows = econ_df.where(econ_df.notna(), None).to_dict(orient="records")

            cs = self.session.state.crossing_stats
            waits = cs.pedestrian_wait_times_s[-300:]
            cross_durs = cs.pedestrian_crossing_times_s[-300:]

            # Store queue wait times
            store_waits = {
                q: (
                    round(sum(self.session.state.establishments[q].queue_wait_times_s) / len(self.session.state.establishments[q].queue_wait_times_s), 2)
                    if self.session.state.establishments[q].queue_wait_times_s
                    else 0.0
                )
                for q in QUADRANTS
            }

            return {
                "observables": clean_obs,
                "economics": econ_rows,
                "crossing_stats": {
                    "signalized_crossings": cs.signalized_crossings,
                    "unsignalized_crossings": cs.unsignalized_crossings,
                    "gaps_offered": cs.gaps_offered,
                    "gaps_accepted": cs.gaps_accepted,
                    "gaps_rejected": cs.gaps_rejected,
                    "gaps_infeasible": cs.gaps_infeasible,
                    "recent_waits_s": [round(w, 2) for w in waits],
                    "recent_cross_durs_s": [round(c, 2) for c in cross_durs],
                    "mean_wait_s": round(sum(cs.pedestrian_wait_times_s) / len(cs.pedestrian_wait_times_s), 2) if cs.pedestrian_wait_times_s else None,
                    "mean_cross_s": round(sum(cs.pedestrian_crossing_times_s) / len(cs.pedestrian_crossing_times_s), 2) if cs.pedestrian_crossing_times_s else None,
                },
                "store_mean_queue_waits_s": store_waits,
                "establishments": self.session.build_live_frame()["establishments"],
            }


coordinator = SimulationCoordinator()


@asynccontextmanager
async def lifespan(_app: Starlette):
    coordinator.start_loop()
    try:
        yield
    finally:
        await coordinator.stop_loop()


async def homepage(_request: Request) -> HTMLResponse:
    html_path = STATIC_DIR / "index.html"
    return HTMLResponse(
        html_path.read_text(encoding="utf-8"),
        headers={"Cache-Control": "no-store, no-cache, must-revalidate"},
    )


async def api_state(_request: Request) -> Response:
    return _json_response(coordinator.get_snapshot_state())


async def api_series(_request: Request) -> Response:
    return _json_response(coordinator.get_series_payload())


async def api_control(request: Request) -> Response:
    body = await request.json()
    action = body.get("action")

    with coordinator._lock:
        if action in ("start", "resume"):
            if coordinator.session.is_finished:
                cfg = coordinator.session.config
                coordinator.session = LabSimulationSession(cfg, seed=cfg.simulation.seed, record_snapshots=False)
            coordinator.running = True
        elif action == "pause":
            coordinator.running = False
        elif action == "step":
            coordinator.running = False
            seconds = float(body.get("seconds", 10.0))
            coordinator.session.step_for(max(0.05, min(300.0, seconds)))
        elif action == "reset":
            coordinator.running = False
            restore_baseline = bool(body.get("restore_baseline", False))
            cfg = load_baseline_config() if restore_baseline else coordinator.session.config
            if body.get("config_updates"):
                cfg = safe_with_overrides(cfg, body["config_updates"])
            coordinator.session = LabSimulationSession(cfg, seed=cfg.simulation.seed, record_snapshots=False)
        elif action == "set_speed":
            coordinator.speed = max(0.25, min(20.0, float(body.get("speed", 1.0))))
        else:
            return _json_response({"error": f"Acción desconocida: {action}"}, status_code=400)

        frame = coordinator.session.build_live_frame()
        frame["running"] = coordinator.running
        frame["speed"] = coordinator.speed
        cfg_dump = coordinator.session.config.model_dump()
        geom_dump = coordinator.session.build_geometry_payload()

    await coordinator._broadcast({"type": "frame", "frame": frame})
    return _json_response({"ok": True, "frame": frame, "config": cfg_dump, "geometry": geom_dump})


async def api_config(request: Request) -> Response:
    body = await request.json()
    updates = body.get("updates", {})
    reset_session = bool(body.get("reset", False))

    try:
        with coordinator._lock:
            if reset_session:
                coordinator.running = False
                new_cfg = safe_with_overrides(coordinator.session.config, updates)
                coordinator.session = LabSimulationSession(new_cfg, seed=new_cfg.simulation.seed, record_snapshots=False)
            else:
                coordinator.session.update_live_config(updates)
            frame = coordinator.session.build_live_frame()
            frame["running"] = coordinator.running
            frame["speed"] = coordinator.speed
            cfg_dump = coordinator.session.config.model_dump()
    except Exception as exc:
        return _json_response({"error": str(exc)}, status_code=400)

    await coordinator._broadcast({"type": "frame", "frame": frame})
    return _json_response({"ok": True, "config": cfg_dump, "frame": frame})


async def api_save(request: Request) -> Response:
    body = await request.json() if await request.body() else {}
    label = str(body.get("label") or "").strip() or None
    with coordinator._lock:
        result = coordinator.session.build_result()
    run_dir = save_simulation_result(result, results_dir=REPO_ROOT / "results", label=label)
    return _json_response({"ok": True, "run_id": run_dir.name, "run_dir": str(run_dir)})


async def api_export_csv(request: Request) -> Response:
    run_dir = request.query_params.get("run_dir", "").strip()
    if run_dir:
        target = Path(run_dir).resolve()
        results_root = (REPO_ROOT / "results").resolve()
        if results_root not in target.parents:
            return _json_response({"error": "Ruta fuera de results/"}, status_code=403)
        csv_file = target / "observables.csv"
        if csv_file.is_file():
            return Response(
                csv_file.read_text(encoding="utf-8"),
                media_type="text/csv",
                headers={"Content-Disposition": f"attachment; filename={target.name}_observables.csv"},
            )
    with coordinator._lock:
        obs = list(coordinator.session.state.observable_series)
    if not obs:
        return Response("time_s\n", media_type="text/csv")
    keys = list(obs[0].keys())
    lines = [",".join(keys)]
    for row in obs:
        vals = []
        for k in keys:
            v = row.get(k)
            if v is None or (isinstance(v, float) and v != v):
                vals.append("")
            else:
                vals.append(str(v))
        lines.append(",".join(vals))
    return Response(
        "\n".join(lines),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=thermocity_lab_observables.csv"},
    )


async def api_density(request: Request) -> Response:
    species = request.query_params.get("species", "pedestrians")
    if species not in ("pedestrians", "vehicles"):
        species = "pedestrians"
    with coordinator._lock:
        payload = compute_live_spatial_density(coordinator.session, species=species)
    return _json_response(payload)


async def api_experiments_presets(_request: Request) -> Response:
    return _json_response({
        "presets": EXPERIMENT_PRESETS,
        "variables": SWEEPABLE_VARIABLES,
    })


async def api_experiments_run(request: Request) -> Response:
    body = await request.json()
    variable = str(body.get("variable", "a"))
    values = body.get("values") or [0.5, 1.0, 1.5, 2.0]
    n_seeds = max(1, min(20, int(body.get("n_seeds", 2))))
    duration_s = max(60.0, min(3600.0, float(body.get("duration_s", 600.0))))
    base_seed = int(body.get("base_seed", 12345))
    extra_overrides = body.get("extra_overrides") or {}
    use_current_config = bool(body.get("use_current_config", False))

    with coordinator._lock:
        base_cfg = coordinator.session.config if use_current_config else load_baseline_config()

    job_id = str(uuid.uuid4())[:8]
    job_state: Dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "done": 0,
        "total": len(values) * n_seeds,
        "message": "Preparando experimento...",
        "cancelled": False,
        "result": None,
        "error": None,
    }
    coordinator.experiment_jobs[job_id] = job_state

    def _progress(done: int, total: int, msg: str) -> None:
        job_state["done"] = done
        job_state["total"] = total
        job_state["message"] = msg

    def _is_cancelled() -> bool:
        return bool(job_state["cancelled"])

    def _worker() -> None:
        try:
            res = run_experiment_sweep(
                base_config=base_cfg,
                variable=variable,
                values=values,
                n_seeds=n_seeds,
                base_seed=base_seed,
                duration_s=duration_s,
                extra_overrides=extra_overrides,
                progress_cb=_progress,
                cancel_flag=_is_cancelled,
                parallel=True,
            )
            job_state["result"] = res
            job_state["status"] = "completed"
            job_state["message"] = "Experimento completado."
        except InterruptedError:
            job_state["status"] = "cancelled"
            job_state["message"] = "Experimento cancelado."
        except Exception as exc:
            job_state["status"] = "failed"
            job_state["error"] = str(exc)
            job_state["message"] = f"Error: {exc}"

    threading.Thread(target=_worker, daemon=True).start()
    return _json_response({"job_id": job_id, "status": "running", "total": job_state["total"]})


async def api_experiments_status(request: Request) -> Response:
    job_id = request.path_params["job_id"]
    job = coordinator.experiment_jobs.get(job_id)
    if job is None:
        return _json_response({"error": "Experimento no encontrado"}, status_code=404)
    return _json_response({
        "job_id": job["job_id"],
        "status": job["status"],
        "done": job["done"],
        "total": job["total"],
        "message": job["message"],
        "error": job["error"],
        "result": job["result"],
    })


async def api_experiments_cancel(request: Request) -> Response:
    job_id = request.path_params["job_id"]
    job = coordinator.experiment_jobs.get(job_id)
    if job is None:
        return _json_response({"error": "Experimento no encontrado"}, status_code=404)
    job["cancelled"] = True
    return _json_response({"ok": True})


async def api_runs(_request: Request) -> Response:
    return _json_response({"runs": list_all_saved_runs()})


async def api_runs_load(request: Request) -> Response:
    run_dir = request.query_params.get("run_dir", "")
    if not run_dir:
        return _json_response({"error": "run_dir requerido"}, status_code=400)
    target = Path(run_dir).resolve()
    results_root = (REPO_ROOT / "results").resolve()
    if results_root not in target.parents:
        return _json_response({"error": "Ruta fuera de results/"}, status_code=403)
    return _json_response(load_saved_run_series(str(target)))


async def api_theory(_request: Request) -> Response:
    with coordinator._lock:
        cfg = coordinator.session.config
    defaults = {
        card["interactive_kind"]: evaluate_theory_calculator(card["interactive_kind"], {}, cfg)
        for card in THEORY_CARDS
    }
    return _json_response({
        "title": THEORY_SECTION_TITLE,
        "intro": THEORY_INTRO,
        "cards": THEORY_CARDS,
        "notes": MODEL_IMPLEMENTATION_NOTES,
        "defaults": defaults,
    })


async def api_theory_calc(request: Request) -> Response:
    body = await request.json()
    kind = str(body.get("kind", "poisson"))
    params = body.get("params") or {}
    with coordinator._lock:
        cfg = coordinator.session.config
    return _json_response(evaluate_theory_calculator(kind, params, cfg))


async def ws_endpoint(websocket: WebSocket) -> None:
    await websocket.accept()
    coordinator.clients.add(websocket)
    try:
        # Send immediate geometry + current frame
        init_payload = coordinator.get_snapshot_state()
        await websocket.send_text(orjson.dumps({"type": "init", **init_payload}, option=orjson.OPT_NON_STR_KEYS).decode("utf-8"))

        while True:
            msg_text = await websocket.receive_text()
            msg = orjson.loads(msg_text)
            mtype = msg.get("type")
            if mtype == "ping":
                await websocket.send_text(orjson.dumps({"type": "pong", "ts": msg.get("ts")}).decode("utf-8"))
            elif mtype == "set_speed":
                coordinator.speed = max(0.25, min(20.0, float(msg.get("speed", 1.0))))
                await websocket.send_text(orjson.dumps({"type": "speed", "speed": coordinator.speed}).decode("utf-8"))
    except WebSocketDisconnect:
        coordinator.clients.discard(websocket)
    except Exception:
        coordinator.clients.discard(websocket)


class NoCacheStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-store, no-cache, must-revalidate"
        return response


routes = [
    Route("/", homepage),
    Route("/api/state", api_state),
    Route("/api/series", api_series),
    Route("/api/control", api_control, methods=["POST"]),
    Route("/api/config", api_config, methods=["POST"]),
    Route("/api/save", api_save, methods=["POST"]),
    Route("/api/export/csv", api_export_csv),
    Route("/api/density", api_density),
    Route("/api/experiments/presets", api_experiments_presets),
    Route("/api/experiments/run", api_experiments_run, methods=["POST"]),
    Route("/api/experiments/status/{job_id}", api_experiments_status),
    Route("/api/experiments/cancel/{job_id}", api_experiments_cancel, methods=["POST"]),
    Route("/api/runs", api_runs),
    Route("/api/runs/load", api_runs_load),
    Route("/api/theory", api_theory),
    Route("/api/theory/calc", api_theory_calc, methods=["POST"]),
    WebSocketRoute("/ws", ws_endpoint),
    Mount("/static", NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static"),
]

app = Starlette(routes=routes, lifespan=lifespan)
