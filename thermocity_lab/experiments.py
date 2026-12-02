"""Experiment presets, parameter sweeps, multi-seed ensembles, and saved-run helpers."""

from __future__ import annotations

from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
import math
import multiprocessing
import os
import json
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import numpy as np
import pandas as pd

from thermocity_lab import REPO_ROOT, ensure_thermocity_path
from thermocity_lab.physics import LabSimulationSession, load_baseline_config, safe_with_overrides

ensure_thermocity_path()

from thermocity.analysis.symmetry import compute_distribution_metrics  # noqa: E402
from thermocity.config import QUADRANTS, ThermoCityConfig  # noqa: E402
from thermocity.observables.commerce import economic_history_to_dataframe  # noqa: E402
from thermocity.simulation.persistence import (  # noqa: E402
    list_saved_runs,
    load_saved_run,
    save_simulation_result,
)


SWEEPABLE_VARIABLES: Dict[str, Dict[str, Any]] = {
    "a": {
        "label": "Exponente de atractivo comercial (a)",
        "unit": "-",
        "description": "Controla cómo pesa el tamaño relativo w_j^a en la atracción del local.",
        "default_values": [0.5, 1.0, 1.5, 2.2],
        "min": 0.0,
        "max": 4.0,
    },
    "beta": {
        "label": "Sensibilidad al costo de desplazamiento (β)",
        "unit": "s⁻¹",
        "description": "Penaliza tiempo de caminata, espera semafórica, brechas y cola.",
        "default_values": [0.0, 0.02, 0.06, 0.12],
        "min": 0.0,
        "max": 0.5,
    },
    "lam_p": {
        "label": "Tasa de llegada peatonal uniforme (λ_p)",
        "unit": "peat/s por portal",
        "description": "Intensidad de llegadas Poisson en cada uno de los cuatro portales.",
        "default_values": [0.03, 0.06, 0.12, 0.20],
        "min": 0.0,
        "max": 0.5,
    },
    "lam_v": {
        "label": "Tasa de llegada vehicular uniforme (λ_v)",
        "unit": "veh/s por acceso",
        "description": "Intensidad de tráfico en N, S, E y W.",
        "default_values": [0.02, 0.10, 0.22, 0.35],
        "min": 0.0,
        "max": 0.8,
    },
    "w_nw": {
        "label": "Tamaño inicial del comercio NW (w_NW,0)",
        "unit": "× W_ref",
        "description": "Introduce ventaja o desventaja inicial explícita en la esquina NW.",
        "default_values": [1.0, 1.5, 2.5, 3.5],
        "min": 0.2,
        "max": 8.0,
    },
    "ped_green": {
        "label": "Duración del verde peatonal (G_ped)",
        "unit": "s",
        "description": "Tiempo protegido exclusivo para los cuatro cruces peatonales.",
        "default_values": [10.0, 18.0, 28.0, 40.0],
        "min": 5.0,
        "max": 80.0,
    },
    "veh_green": {
        "label": "Duración del verde vehicular por eje (G_NS = G_EW)",
        "unit": "s",
        "description": "Tiempo verde asignado tanto al eje N-S como al eje E-W.",
        "default_values": [15.0, 30.0, 45.0, 60.0],
        "min": 5.0,
        "max": 120.0,
    },
    "k0": {
        "label": "Capacidad base de cola comercial (K₀)",
        "unit": "clientes",
        "description": "Capacidad de atención + espera para w_j = 1 (escala como ceil(K₀·w_j)).",
        "default_values": [2, 4, 8, 16],
        "min": 1,
        "max": 60,
    },
    "mu0": {
        "label": "Tasa base de servicio (μ₀)",
        "unit": "clientes/s",
        "description": "Velocidad media de atención por unidad de tamaño (μ_j = μ₀·w_j).",
        "default_values": [0.04, 0.08, 0.12, 0.20],
        "min": 0.01,
        "max": 1.0,
    },
    "eps_h": {
        "label": "Tasa de adaptación económica (ε)",
        "unit": "h⁻¹",
        "description": "Velocidad de expansión o contracción comercial ante beneficios o pérdidas.",
        "default_values": [0.5, 1.0, 3.0, 6.0],
        "min": 0.0,
        "max": 36.0,
    },
    "unsig_enabled": {
        "label": "Cruces no señalizados de deseo (0=No, 1=Sí)",
        "unit": "booleano",
        "description": "Compara solo pasos semafóricos (0) frente a cruce mixto con brechas (1).",
        "default_values": [0, 1],
        "min": 0,
        "max": 1,
    },
}


EXPERIMENT_PRESETS: List[Dict[str, Any]] = [
    {
        "id": "E7_preference_advantage",
        "code": "E7",
        "title": "¿Qué sucede si aumenta la preferencia o tamaño inicial por una tienda?",
        "question": "¿Una ventaja inicial en NW se amplifica hacia concentración o queda limitada por las colas?",
        "description": "Compara distintos tamaños iniciales w_NW,0 manteniendo simétricos NE, SE y SW en 1.0.",
        "variable": "w_nw",
        "values": [1.0, 1.5, 2.5, 3.5],
        "duration_s": 900.0,
        "n_seeds": 2,
        "extra_overrides": {
            "choice": {"attractiveness_exponent_a": 1.5},
            "commerce": {"adaptation_rate_epsilon_inv_s": 3.0 / 3600.0},
        },
    },
    {
        "id": "E6_attractiveness_concentration",
        "code": "E6",
        "title": "¿Una tienda termina concentrando las compras al subir el atractivo (a)?",
        "question": "¿Cómo varían la entropía S_norm, Herfindahl H y el orden m al aumentar el exponente a?",
        "description": "Barre el exponente a de atractivo comercial con una pequeña asimetría inicial en NW (1.15 vs 0.95).",
        "variable": "a",
        "values": [0.5, 1.0, 1.5, 2.2],
        "duration_s": 900.0,
        "n_seeds": 2,
        "extra_overrides": {
            "commerce": {
                "initial_size_w": {"NW": 1.15, "NE": 0.95, "SE": 0.95, "SW": 0.95},
                "adaptation_rate_epsilon_inv_s": 4.0 / 3600.0,
            },
        },
    },
    {
        "id": "E2_pedestrian_demand",
        "code": "E2",
        "title": "¿Qué ocurre si aumenta la llegada de peatones (λ_p)?",
        "question": "¿Cómo responden las colas comerciales, la demanda perdida, las compras efectivas y el beneficio?",
        "description": "Barre la tasa de llegada peatonal por portal desde baja demanda hasta saturación de colas.",
        "variable": "lam_p",
        "values": [0.03, 0.06, 0.12, 0.20],
        "duration_s": 600.0,
        "n_seeds": 2,
        "extra_overrides": {},
    },
    {
        "id": "E3_signal_regimes",
        "code": "E3",
        "title": "¿Cómo cambia el tráfico y la espera si modificamos los semáforos?",
        "question": "¿Cuánto cambian la velocidad vehicular, las colas y la espera peatonal bajo distintos repartos de ciclo?",
        "description": "Compara tres planes de tiempos semafóricos manteniendo idénticas llegadas y geometría.",
        "variable": "signal_preset",
        "values": ["balanceado", "prioridad_vehicular", "prioridad_peatonal"],
        "duration_s": 600.0,
        "n_seeds": 2,
        "extra_overrides": {
            "arrivals": {
                "vehicle_rate_per_approach_hz": {"N": 0.15, "S": 0.15, "E": 0.15, "W": 0.15},
                "pedestrian_rate_per_portal_hz": {"NW": 0.08, "NE": 0.08, "SE": 0.08, "SW": 0.08},
            },
        },
    },
    {
        "id": "E1_E5_traffic_choice",
        "code": "E1/E5",
        "title": "¿La congestión vehicular afecta la elección de establecimientos?",
        "question": "¿Un mayor flujo vehicular λ_v encarece cruzar la vía y desplaza compras hacia la esquina del mismo lado?",
        "description": "Barre la tasa vehicular por acceso con sensibilidad al costo β = 0.04 s⁻¹.",
        "variable": "lam_v",
        "values": [0.02, 0.10, 0.22, 0.35],
        "duration_s": 600.0,
        "n_seeds": 2,
        "extra_overrides": {
            "choice": {"cost_sensitivity_beta_inv_s": 0.04},
        },
    },
    {
        "id": "E4_signalized_vs_mixed",
        "code": "E4",
        "title": "Cruces señalizados únicamente frente a cruces mixtos con brechas",
        "question": "¿Cuánto reducen los cruces de deseo la espera peatonal y cómo cambian las brechas aceptadas?",
        "description": "Compara deshabilitar (0) frente a habilitar (1) los cruces no señalizados a mitad de brazo.",
        "variable": "unsig_enabled",
        "values": [0, 1],
        "duration_s": 600.0,
        "n_seeds": 3,
        "extra_overrides": {},
    },
    {
        "id": "E0_E10_ensemble_seeds",
        "code": "E0/E10",
        "title": "¿Cómo cambia la distribución comercial entre distintas semillas?",
        "question": "¿Qué dispersión estocástica produce un ensamble simétrico en el orden m y el comercio ganador?",
        "description": "Ejecuta múltiples semillas independientes sobre parámetros simétricos para distinguir variabilidad de tendencia.",
        "variable": "a",
        "values": [1.0, 1.8],
        "duration_s": 900.0,
        "n_seeds": 6,
        "extra_overrides": {
            "commerce": {"adaptation_rate_epsilon_inv_s": 4.0 / 3600.0},
        },
    },
]


def apply_experiment_variable(base_cfg: ThermoCityConfig, variable: str, value: Any) -> tuple[ThermoCityConfig, str]:
    """Return a validated config with a single experimental variable applied and its display label."""
    if variable == "signal_preset":
        presets = {
            "balanceado": ({"ns_green_s": 30.0, "ew_green_s": 30.0, "pedestrian_green_s": 18.0}, "Equilibrado (30/30/18 s)"),
            "prioridad_vehicular": ({"ns_green_s": 45.0, "ew_green_s": 45.0, "pedestrian_green_s": 12.0}, "Prioridad vehicular (45/45/12 s)"),
            "prioridad_peatonal": ({"ns_green_s": 20.0, "ew_green_s": 20.0, "pedestrian_green_s": 28.0}, "Prioridad peatonal (20/20/28 s)"),
        }
        sig_upd, label = presets.get(str(value), presets["balanceado"])
        return base_cfg.with_overrides({"signals": sig_upd}), label

    v_float = float(value)
    if variable == "a":
        return base_cfg.with_overrides({"choice": {"attractiveness_exponent_a": v_float}}), f"a = {v_float:g}"
    if variable == "beta":
        return base_cfg.with_overrides({"choice": {"cost_sensitivity_beta_inv_s": v_float}}), f"β = {v_float:g} s⁻¹"
    if variable == "lam_p":
        return (
            base_cfg.with_overrides({"arrivals": {"pedestrian_rate_per_portal_hz": {q: v_float for q in QUADRANTS}}}),
            f"λ_p = {v_float:g} peat/s",
        )
    if variable == "lam_v":
        return (
            base_cfg.with_overrides({"arrivals": {"vehicle_rate_per_approach_hz": {a: v_float for a in ("N", "S", "E", "W")}}}),
            f"λ_v = {v_float:g} veh/s",
        )
    if variable == "w_nw":
        w_map = dict(base_cfg.commerce.initial_size_w)
        w_map["NW"] = v_float
        return base_cfg.with_overrides({"commerce": {"initial_size_w": w_map}}), f"w_NW,0 = {v_float:g}"
    if variable == "ped_green":
        return base_cfg.with_overrides({"signals": {"pedestrian_green_s": v_float}}), f"G_ped = {v_float:g} s"
    if variable == "veh_green":
        return base_cfg.with_overrides({"signals": {"ns_green_s": v_float, "ew_green_s": v_float}}), f"G_veh = {v_float:g} s"
    if variable == "k0":
        k_int = max(1, int(round(v_float)))
        return base_cfg.with_overrides({"commerce": {"base_queue_capacity": k_int}}), f"K₀ = {k_int} cli"
    if variable == "mu0":
        return base_cfg.with_overrides({"commerce": {"base_service_rate_hz": v_float}}), f"μ₀ = {v_float:g} cli/s"
    if variable == "eps_h":
        return base_cfg.with_overrides({"commerce": {"adaptation_rate_epsilon_inv_s": v_float / 3600.0}}), f"ε = {v_float:g} h⁻¹"
    if variable == "unsig_enabled":
        enabled = bool(int(round(v_float)))
        return (
            base_cfg.with_overrides({"gap_acceptance": {"enable_unsignalized_crossings": enabled}}),
            "Cruces mixtos (Sí)" if enabled else "Solo señalizados (No)",
        )
    raise ValueError(f"Unsupported experiment variable: {variable}")


def _run_single_experiment_job(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Worker function (picklable for ProcessPoolExecutor) executing one simulation realization."""
    cfg_dict = payload["config_dict"]
    seed = int(payload["seed"])
    scenario_idx = int(payload["scenario_idx"])
    scenario_label = str(payload["scenario_label"])
    variable_value = payload["variable_value"]

    cfg = ThermoCityConfig.model_validate(cfg_dict)
    sess = LabSimulationSession(cfg, seed=seed, record_snapshots=False, max_obs_points=600, max_events=5000)
    sess.step_for(cfg.simulation.total_duration_s)
    res = sess.build_result()

    fc = res.final_counts
    cs = res.crossing_stats
    purchases_by_store = {q: res.establishments[q].purchases_completed for q in QUADRANTS}
    choices_by_store = {q: res.establishments[q].destinations_chosen for q in QUADRANTS}
    arrivals_by_store = {q: res.establishments[q].physical_arrivals for q in QUADRANTS}
    lost_by_store = {q: res.establishments[q].lost_demand for q in QUADRANTS}
    w_by_store = {q: round(res.establishments[q].w, 5) for q in QUADRANTS}

    dist = compute_distribution_metrics({q: float(v) for q, v in purchases_by_store.items()})
    shares_by_store = dist.shares if dist.shares is not None else {q: 0.0 for q in QUADRANTS}

    # Mean transport metrics across observable series (post-transient if available, else all)
    obs = res.observable_series
    t_trans = cfg.simulation.transient_window_s
    post = [r for r in obs if r["time_s"] >= t_trans] or obs
    veh_speeds = [r["mean_veh_speed_mps"] for r in post if not math.isnan(r["mean_veh_speed_mps"])]
    mean_veh_speed = float(sum(veh_speeds) / len(veh_speeds)) if veh_speeds else None
    mean_ped_wait = float(sum(cs.pedestrian_wait_times_s) / len(cs.pedestrian_wait_times_s)) if cs.pedestrian_wait_times_s else None

    # Downsampled time series of w_j and m(t) for scenario comparison plots
    step_sub = max(1, len(obs) // 60)
    series_sampled = [
        {
            "t": r["time_s"],
            "m": None if math.isnan(r["symmetry_order_m"]) else round(r["symmetry_order_m"], 4),
            "w": {q: round(r[f"{q}_w"], 4) for q in QUADRANTS},
            "purchases": {q: r[f"{q}_purchases"] for q in QUADRANTS},
        }
        for r in obs[::step_sub]
    ]
    if obs and obs[-1] is not obs[::step_sub][-1]:
        r = obs[-1]
        series_sampled.append({
            "t": r["time_s"],
            "m": None if math.isnan(r["symmetry_order_m"]) else round(r["symmetry_order_m"], 4),
            "w": {q: round(r[f"{q}_w"], 4) for q in QUADRANTS},
            "purchases": {q: r[f"{q}_purchases"] for q in QUADRANTS},
        })

    # Economic block totals
    econ_df = economic_history_to_dataframe(res.economic_history)
    last_profit_by_store: Dict[str, float] = {q: 0.0 for q in QUADRANTS}
    last_prod_by_store: Dict[str, float] = {q: 0.0 for q in QUADRANTS}
    if not econ_df.empty:
        max_b = econ_df["block_idx"].max()
        tail = econ_df[econ_df["block_idx"] == max_b]
        for _, row in tail.iterrows():
            qid = str(row["establishment_id"])
            last_profit_by_store[qid] = round(float(row["net_profit_rate"]), 5)
            last_prod_by_store[qid] = round(float(row["productivity_pi"]), 6)

    return {
        "scenario_idx": scenario_idx,
        "scenario_label": scenario_label,
        "variable_value": variable_value,
        "seed": seed,
        "final_counts": fc,
        "total_choices": sum(choices_by_store.values()),
        "total_arrivals": sum(arrivals_by_store.values()),
        "total_purchases": sum(purchases_by_store.values()),
        "total_lost_demand": sum(lost_by_store.values()),
        "no_open_alternative_exits": res.no_open_alternative_exits,
        "choices_by_store": choices_by_store,
        "arrivals_by_store": arrivals_by_store,
        "purchases_by_store": purchases_by_store,
        "lost_by_store": lost_by_store,
        "shares_by_store": {q: round(float(shares_by_store[q]), 5) for q in QUADRANTS},
        "w_by_store": w_by_store,
        "profit_by_store": last_profit_by_store,
        "productivity_by_store": last_prod_by_store,
        "entropy_norm": round(dist.normalized_entropy, 5) if dist.normalized_entropy is not None else None,
        "herfindahl": round(dist.herfindahl_index, 5) if dist.herfindahl_index is not None else None,
        "symmetry_m": round(dist.symmetry_order_m, 5) if dist.symmetry_order_m is not None else None,
        "dominant_store": dist.dominant_store,
        "sig_crossings": cs.signalized_crossings,
        "unsig_crossings": cs.unsignalized_crossings,
        "gaps_offered": cs.gaps_offered,
        "gaps_accepted": cs.gaps_accepted,
        "mean_ped_wait_s": round(mean_ped_wait, 3) if mean_ped_wait is not None else None,
        "mean_veh_speed_mps": round(mean_veh_speed, 3) if mean_veh_speed is not None else None,
        "series": series_sampled,
    }


def _aggregate_scenario_runs(runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute ensemble mean and sample std across realizations of one scenario."""
    def _mean_std(vals: List[float | None]) -> Dict[str, float | None]:
        clean = [float(v) for v in vals if v is not None and not math.isnan(v)]
        if not clean:
            return {"mean": None, "std": None}
        mean_v = float(np.mean(clean))
        std_v = float(np.std(clean, ddof=1)) if len(clean) > 1 else 0.0
        return {"mean": round(mean_v, 5), "std": round(std_v, 5)}

    first = runs[0]
    winners: Dict[str, int] = {q: 0 for q in QUADRANTS}
    winners["Empate"] = 0
    for r in runs:
        dom = r["dominant_store"]
        if dom in winners:
            winners[dom] += 1
        else:
            winners["Empate"] += 1

    per_store = {}
    for q in QUADRANTS:
        per_store[q] = {
            "choices": _mean_std([r["choices_by_store"][q] for r in runs]),
            "arrivals": _mean_std([r["arrivals_by_store"][q] for r in runs]),
            "purchases": _mean_std([r["purchases_by_store"][q] for r in runs]),
            "lost_demand": _mean_std([r["lost_by_store"][q] for r in runs]),
            "market_share": _mean_std([r["shares_by_store"][q] for r in runs]),
            "w_final": _mean_std([r["w_by_store"][q] for r in runs]),
            "net_profit": _mean_std([r["profit_by_store"][q] for r in runs]),
        }

    return {
        "scenario_idx": first["scenario_idx"],
        "scenario_label": first["scenario_label"],
        "variable_value": first["variable_value"],
        "n_seeds": len(runs),
        "metrics": {
            "total_choices": _mean_std([r["total_choices"] for r in runs]),
            "total_arrivals": _mean_std([r["total_arrivals"] for r in runs]),
            "total_purchases": _mean_std([r["total_purchases"] for r in runs]),
            "total_lost_demand": _mean_std([r["total_lost_demand"] for r in runs]),
            "entropy_norm": _mean_std([r["entropy_norm"] for r in runs]),
            "herfindahl": _mean_std([r["herfindahl"] for r in runs]),
            "symmetry_m": _mean_std([r["symmetry_m"] for r in runs]),
            "sig_crossings": _mean_std([r["sig_crossings"] for r in runs]),
            "unsig_crossings": _mean_std([r["unsig_crossings"] for r in runs]),
            "mean_ped_wait_s": _mean_std([r["mean_ped_wait_s"] for r in runs]),
            "mean_veh_speed_mps": _mean_std([r["mean_veh_speed_mps"] for r in runs]),
        },
        "per_store": per_store,
        "winner_counts": winners,
        "realizations": runs,
    }


def _detect_safe_max_workers(total_jobs: int) -> int:
    """Choose worker count respecting container memory limits (e.g. Render 512 MB free tier)."""
    env_override = os.environ.get("THERMOCITY_EXP_WORKERS")
    if env_override is not None:
        return max(1, min(total_jobs, int(env_override)))

    # Check Linux cgroup v2 / v1 memory limit to prevent OOM spawning multiple scipy/numpy workers
    mem_bytes: int | None = None
    for cg_path in (
        Path("/sys/fs/cgroup/memory.max"),
        Path("/sys/fs/cgroup/memory/memory.limit_in_bytes"),
    ):
        try:
            raw = cg_path.read_text(encoding="utf-8").strip()
            if raw and raw != "max":
                val = int(raw)
                if 0 < val < (1 << 60):
                    mem_bytes = val
                    break
        except Exception:
            pass

    if mem_bytes is not None:
        mem_mb = mem_bytes / (1024 * 1024)
        if mem_mb <= 900:
            return 1
        if mem_mb <= 1800:
            return min(2, total_jobs)

    return min(4, max(1, (os.cpu_count() or 2) - 1), total_jobs)


def run_experiment_sweep(
    base_config: ThermoCityConfig,
    variable: str,
    values: List[Any],
    n_seeds: int = 2,
    base_seed: int = 12345,
    duration_s: float = 600.0,
    extra_overrides: Optional[Dict[str, Any]] = None,
    progress_cb: Optional[Callable[[int, int, str], None]] = None,
    cancel_flag: Optional[Callable[[], bool]] = None,
    parallel: bool = True,
) -> Dict[str, Any]:
    """Execute a controlled experiment across comparison values and paired seeds."""
    cfg_root = safe_with_overrides(base_config, {"simulation": {"total_duration_s": float(duration_s)}})
    if extra_overrides:
        cfg_root = safe_with_overrides(cfg_root, extra_overrides)

    seeds = [int(base_seed) + i * 101 for i in range(max(1, int(n_seeds)))]
    jobs: List[Dict[str, Any]] = []
    scenario_configs: List[Dict[str, Any]] = []

    for s_idx, val in enumerate(values):
        scen_cfg, label = apply_experiment_variable(cfg_root, variable, val)
        scenario_configs.append({"scenario_idx": s_idx, "label": label, "value": val, "config": scen_cfg.model_dump()})
        for seed in seeds:
            jobs.append({
                "scenario_idx": s_idx,
                "scenario_label": label,
                "variable_value": val,
                "seed": seed,
                "config_dict": scen_cfg.model_dump(),
            })

    total_jobs = len(jobs)
    results_list: List[Dict[str, Any]] = []
    done = 0

    if progress_cb:
        progress_cb(0, total_jobs, "Iniciando simulaciones experimentales...")

    max_workers = _detect_safe_max_workers(total_jobs) if (parallel and total_jobs > 1) else 1
    if max_workers > 1:
        ctx = multiprocessing.get_context("spawn")
        with ProcessPoolExecutor(max_workers=max_workers, mp_context=ctx) as pool:
            futures = {pool.submit(_run_single_experiment_job, job): job for job in jobs}
            for fut in as_completed(futures):
                if cancel_flag and cancel_flag():
                    for f in futures:
                        f.cancel()
                    raise InterruptedError("Experimento cancelado por el usuario.")
                res_item = fut.result()
                results_list.append(res_item)
                done += 1
                if progress_cb:
                    progress_cb(done, total_jobs, f"Completado {res_item['scenario_label']} (seed={res_item['seed']})")
    else:
        for job in jobs:
            if cancel_flag and cancel_flag():
                raise InterruptedError("Experimento cancelado por el usuario.")
            res_item = _run_single_experiment_job(job)
            results_list.append(res_item)
            done += 1
            if progress_cb:
                progress_cb(done, total_jobs, f"Completado {res_item['scenario_label']} (seed={res_item['seed']})")

    by_scenario: Dict[int, List[Dict[str, Any]]] = {}
    for r in results_list:
        by_scenario.setdefault(r["scenario_idx"], []).append(r)

    scenarios_out = [
        _aggregate_scenario_runs(sorted(by_scenario[idx], key=lambda x: x["seed"]))
        for idx in sorted(by_scenario.keys())
    ]

    return {
        "variable": variable,
        "variable_meta": SWEEPABLE_VARIABLES.get(variable, {"label": variable, "unit": "-"}),
        "duration_s": float(duration_s),
        "seeds": seeds,
        "scenarios": scenarios_out,
        "scenario_configs": scenario_configs,
    }


def list_all_saved_runs() -> List[Dict[str, Any]]:
    """List saved runs in ThermoCity/results/ in compact summary form."""
    runs = list_saved_runs(REPO_ROOT / "results")
    return [
        {
            "run_id": r["run_id"],
            "label": r.get("label", r["run_id"]),
            "master_seed": r.get("master_seed"),
            "duration_s": r.get("config", {}).get("simulation", {}).get("total_duration_s"),
            "final_counts": r.get("final_counts", {}),
            "distribution_summary": r.get("distribution_summary", {}),
            "establishments_summary": r.get("establishments_summary", {}),
            "run_dir": r["run_dir"],
        }
        for r in runs
    ]


def load_saved_run_series(run_dir: str) -> Dict[str, Any]:
    """Load observable & economic time series for a saved run without loading huge snapshots."""
    d = Path(run_dir)
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    obs_path = d / "observables.csv"
    econ_path = d / "economics.csv"
    obs_df = pd.read_csv(obs_path) if obs_path.exists() and obs_path.stat().st_size > 0 else pd.DataFrame()
    econ_df = pd.read_csv(econ_path) if econ_path.exists() and econ_path.stat().st_size > 0 else pd.DataFrame()

    obs_records = []
    if not obs_df.empty:
        stride = max(1, len(obs_df) // 600)
        obs_records = obs_df.iloc[::stride].where(obs_df.iloc[::stride].notna(), None).to_dict(orient="records")

    econ_records = []
    if not econ_df.empty:
        econ_records = econ_df.where(econ_df.notna(), None).to_dict(orient="records")

    return {
        "metadata": meta,
        "observables": obs_records,
        "economics": econ_records,
    }
