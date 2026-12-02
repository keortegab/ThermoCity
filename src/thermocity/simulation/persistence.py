"""Persistence for reproducible simulation runs (metadata, config, series, economics, snapshots)."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import pandas as pd

from thermocity import __version__
from thermocity.config import ThermoCityConfig
from thermocity.observables.commerce import (
    compute_cumulative_distribution,
    economic_history_to_dataframe,
    summarize_establishments,
)
from thermocity.simulation.engine import SimulationResult


def default_results_root() -> Path:
    return Path(__file__).resolve().parents[3] / "results"


def save_simulation_result(
    result: SimulationResult,
    results_dir: str | Path | None = None,
    run_id: str | None = None,
    label: str | None = None,
) -> Path:
    """Persist full configuration, seeds, series, economics, and snapshots to disk."""
    root = Path(results_dir) if results_dir is not None else default_results_root()
    root.mkdir(parents=True, exist_ok=True)

    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    effective_id = run_id or f"run_{ts}_seed{result.master_seed}"
    run_dir = root / effective_id
    run_dir.mkdir(parents=True, exist_ok=True)

    dist = compute_cumulative_distribution(result.establishments)
    metadata = {
        "run_id": effective_id,
        "label": label or effective_id,
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
        "status": result.status,
        "master_seed": result.master_seed,
        "stream_seeds": result.stream_seeds,
        "final_counts": result.final_counts,
        "no_open_alternative_exits": result.no_open_alternative_exits,
        "crossing_summary": {
            "signalized_crossings": result.crossing_stats.signalized_crossings,
            "unsignalized_crossings": result.crossing_stats.unsignalized_crossings,
            "gaps_offered": result.crossing_stats.gaps_offered,
            "gaps_accepted": result.crossing_stats.gaps_accepted,
            "gaps_rejected": result.crossing_stats.gaps_rejected,
            "gaps_infeasible": result.crossing_stats.gaps_infeasible,
        },
        "establishments_summary": summarize_establishments(result.establishments),
        "distribution_summary": {
            "total_purchases": dist.total_purchases,
            "shares": dist.shares,
            "normalized_entropy": dist.normalized_entropy,
            "herfindahl_index": dist.herfindahl_index,
            "symmetry_order_m": dist.symmetry_order_m,
            "dominant_store": dist.dominant_store,
        },
        "spatial_metadata": {
            "resolution_m": result.config.geometry.spatial_resolution_m,
            "kernel_width_m": result.config.geometry.kernel_width_m,
            "domain_min_m": result.geometry.domain_min,
            "domain_max_m": result.geometry.domain_max,
        },
        "warnings": result.warnings,
        "config": result.config.model_dump(),
    }
    (run_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    obs_df = pd.DataFrame(result.observable_series)
    obs_df.to_csv(run_dir / "observables.csv", index=False)

    econ_df = economic_history_to_dataframe(result.economic_history)
    econ_df.to_csv(run_dir / "economics.csv", index=False)

    events_payload = [
        {
            "time_s": e.time_s,
            "event_type": e.event_type,
            "agent_id": e.agent_id,
            "agent_type": e.agent_type,
            "details": e.details,
        }
        for e in result.events
    ]
    (run_dir / "events.json").write_text(json.dumps(events_payload), encoding="utf-8")
    (run_dir / "snapshots.json").write_text(json.dumps(result.snapshots), encoding="utf-8")

    return run_dir


def list_saved_runs(results_dir: str | Path | None = None) -> List[Dict[str, Any]]:
    """List saved run metadata entries sorted newest-first."""
    root = Path(results_dir) if results_dir is not None else default_results_root()
    if not root.exists():
        return []
    runs: List[Dict[str, Any]] = []
    for sub in sorted(root.iterdir(), reverse=True):
        meta_path = sub / "metadata.json"
        if sub.is_dir() and meta_path.exists():
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            meta["run_dir"] = str(sub)
            runs.append(meta)
    return runs


def load_saved_run(run_dir: str | Path) -> Dict[str, Any]:
    """Load metadata, config, observables, economics, and snapshots from a saved run directory."""
    d = Path(run_dir)
    meta = json.loads((d / "metadata.json").read_text(encoding="utf-8"))
    cfg = ThermoCityConfig.model_validate(meta["config"])
    obs_path = d / "observables.csv"
    econ_path = d / "economics.csv"
    snap_path = d / "snapshots.json"
    obs_df = pd.read_csv(obs_path) if obs_path.exists() and obs_path.stat().st_size > 0 else pd.DataFrame()
    econ_df = pd.read_csv(econ_path) if econ_path.exists() and econ_path.stat().st_size > 0 else pd.DataFrame()
    snapshots = json.loads(snap_path.read_text(encoding="utf-8")) if snap_path.exists() else []
    return {
        "metadata": meta,
        "config": cfg,
        "observables_df": obs_df,
        "economics_df": econ_df,
        "snapshots": snapshots,
    }
