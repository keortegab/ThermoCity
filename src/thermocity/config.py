"""Configuration loading, validation, and reproducible RNG stream derivation."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict

import numpy as np
import yaml
from pydantic import BaseModel, Field, model_validator

APPROACHES = ("N", "S", "E", "W")
QUADRANTS = ("NW", "NE", "SE", "SW")


class GeometryConfig(BaseModel):
    arm_length_m: float = Field(gt=10.0, le=300.0)
    lane_width_m: float = Field(ge=2.5, le=5.0)
    lanes_per_avenue: int = Field(ge=2, le=2)
    sidewalk_width_m: float = Field(ge=1.0, le=6.0)
    crosswalk_width_m: float = Field(ge=1.0, le=5.0)
    stop_line_margin_m: float = Field(ge=0.1, le=5.0)
    midblock_crossing_offset_m: float = Field(gt=5.0, le=250.0)
    spatial_resolution_m: float = Field(ge=0.25, le=5.0)
    kernel_width_m: float = Field(ge=0.5, le=10.0)

    @property
    def road_half_width_m(self) -> float:
        return self.lane_width_m * (self.lanes_per_avenue / 2.0)

    @property
    def stop_line_offset_m(self) -> float:
        return self.road_half_width_m + self.crosswalk_width_m + self.stop_line_margin_m

    @model_validator(mode="after")
    def _validate_geometry(self) -> "GeometryConfig":
        min_midblock = self.stop_line_offset_m + 2.0
        max_midblock = self.arm_length_m - 2.0
        if not (min_midblock <= self.midblock_crossing_offset_m <= max_midblock):
            raise ValueError(
                f"midblock_crossing_offset_m={self.midblock_crossing_offset_m} must lie in "
                f"[{min_midblock}, {max_midblock}]"
            )
        return self


class SimulationTimeConfig(BaseModel):
    dt_s: float = Field(ge=0.005, le=0.2)
    observable_dt_s: float = Field(ge=0.05, le=10.0)
    economic_block_dt_s: float = Field(ge=5.0, le=600.0)
    total_duration_s: float = Field(ge=1.0, le=86400.0)
    transient_window_s: float = Field(ge=0.0, le=43200.0)
    snapshot_dt_s: float = Field(ge=0.05, le=60.0)
    seed: int = Field(ge=0, le=2147483647)

    @model_validator(mode="after")
    def _validate_times(self) -> "SimulationTimeConfig":
        if self.observable_dt_s < self.dt_s:
            raise ValueError("observable_dt_s must be >= dt_s")
        if self.snapshot_dt_s < self.dt_s:
            raise ValueError("snapshot_dt_s must be >= dt_s")
        if self.transient_window_s > self.total_duration_s:
            raise ValueError("transient_window_s must be <= total_duration_s")
        return self


def _validate_key_map(mapping: Dict[str, float], expected: tuple[str, ...], name: str, min_val: float = 0.0) -> None:
    if set(mapping.keys()) != set(expected):
        raise ValueError(f"{name} must contain exact keys {expected}, got {tuple(mapping.keys())}")
    for key, val in mapping.items():
        if val < min_val:
            raise ValueError(f"{name}[{key}]={val} must be >= {min_val}")


class ArrivalsConfig(BaseModel):
    vehicle_rate_per_approach_hz: Dict[str, float]
    pedestrian_rate_per_portal_hz: Dict[str, float]

    @model_validator(mode="after")
    def _validate_rates(self) -> "ArrivalsConfig":
        _validate_key_map(self.vehicle_rate_per_approach_hz, APPROACHES, "vehicle_rate_per_approach_hz", 0.0)
        _validate_key_map(self.pedestrian_rate_per_portal_hz, QUADRANTS, "pedestrian_rate_per_portal_hz", 0.0)
        return self


class IDMConfig(BaseModel):
    desired_speed_mean_mps: float = Field(gt=0.5, le=35.0)
    desired_speed_std_mps: float = Field(ge=0.0, le=10.0)
    desired_speed_min_mps: float = Field(gt=0.1, le=35.0)
    desired_speed_max_mps: float = Field(gt=0.5, le=40.0)
    max_accel_mps2: float = Field(gt=0.05, le=6.0)
    comfortable_decel_mps2: float = Field(gt=0.05, le=8.0)
    headway_time_s: float = Field(gt=0.1, le=5.0)
    min_gap_m: float = Field(gt=0.2, le=10.0)
    length_m: float = Field(ge=2.0, le=15.0)
    delta: float = Field(ge=1.0, le=10.0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "IDMConfig":
        if not (self.desired_speed_min_mps <= self.desired_speed_mean_mps <= self.desired_speed_max_mps):
            raise ValueError("Vehicle desired_speed_mean_mps must lie within [min, max]")
        return self


class PedestrianSocialConfig(BaseModel):
    desired_speed_mean_mps: float = Field(gt=0.1, le=3.5)
    desired_speed_std_mps: float = Field(ge=0.0, le=1.5)
    desired_speed_min_mps: float = Field(gt=0.1, le=3.0)
    desired_speed_max_mps: float = Field(gt=0.1, le=4.0)
    relaxation_time_s: float = Field(ge=0.05, le=3.0)
    repulsion_amplitude_mps2: float = Field(ge=0.0, le=20.0)
    repulsion_range_m: float = Field(gt=0.01, le=2.0)
    personal_radius_m: float = Field(ge=0.1, le=1.0)
    max_accel_mps2: float = Field(ge=0.5, le=15.0)
    obstacle_repulsion_amplitude_mps2: float = Field(ge=0.0, le=20.0)
    obstacle_repulsion_range_m: float = Field(gt=0.01, le=2.0)
    waypoint_tolerance_m: float = Field(ge=0.05, le=2.0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "PedestrianSocialConfig":
        if not (self.desired_speed_min_mps <= self.desired_speed_mean_mps <= self.desired_speed_max_mps):
            raise ValueError("Pedestrian desired_speed_mean_mps must lie within [min, max]")
        return self


class SignalsConfig(BaseModel):
    ns_green_s: float = Field(ge=5.0, le=180.0)
    ns_clearance_s: float = Field(ge=1.0, le=20.0)
    ew_green_s: float = Field(ge=5.0, le=180.0)
    ew_clearance_s: float = Field(ge=1.0, le=20.0)
    pedestrian_green_s: float = Field(ge=5.0, le=120.0)
    pedestrian_clearance_s: float = Field(ge=1.0, le=20.0)

    @property
    def cycle_duration_s(self) -> float:
        return (
            self.ns_green_s
            + self.ns_clearance_s
            + self.ew_green_s
            + self.ew_clearance_s
            + self.pedestrian_green_s
            + self.pedestrian_clearance_s
        )


class GapAcceptanceConfig(BaseModel):
    enable_unsignalized_crossings: bool = True
    gap_margin_mean_s: float = Field(ge=0.0, le=5.0)
    gap_margin_std_s: float = Field(ge=0.0, le=2.0)
    gap_margin_min_s: float = Field(ge=0.0, le=5.0)
    gap_margin_max_s: float = Field(ge=0.0, le=10.0)
    safe_margin_s: float = Field(ge=0.0, le=5.0)
    clear_margin_s: float = Field(ge=0.0, le=5.0)
    logistic_scale_s: float = Field(ge=0.05, le=5.0)

    @model_validator(mode="after")
    def _validate_bounds(self) -> "GapAcceptanceConfig":
        if not (self.gap_margin_min_s <= self.gap_margin_mean_s <= self.gap_margin_max_s):
            raise ValueError("gap_margin_mean_s must lie within [min, max]")
        return self


class ChoiceConfig(BaseModel):
    attractiveness_exponent_a: float = Field(ge=0.0, le=5.0)
    cost_sensitivity_beta_inv_s: float = Field(ge=0.0, le=1.0)
    unsignalized_penalty_s: float = Field(ge=0.0, le=300.0)


class CommerceConfig(BaseModel):
    w_ref_m2: float = Field(gt=0.0, le=10000.0)
    initial_size_w: Dict[str, float]
    base_service_rate_hz: float = Field(gt=0.0, le=5.0)
    base_queue_capacity: int = Field(ge=1, le=200)
    revenue_per_purchase: Dict[str, float]
    fixed_cost_per_s: Dict[str, float]
    proportional_cost_per_s: Dict[str, float]
    ref_profit_per_s: float = Field(gt=0.0, le=100.0)
    adaptation_rate_epsilon_inv_s: float = Field(ge=0.0, le=0.1)
    close_threshold_w: float = Field(gt=0.0, lt=1.0)

    @model_validator(mode="after")
    def _validate_commerce(self) -> "CommerceConfig":
        _validate_key_map(self.initial_size_w, QUADRANTS, "initial_size_w", min_val=0.0)
        _validate_key_map(self.revenue_per_purchase, QUADRANTS, "revenue_per_purchase", min_val=0.0)
        _validate_key_map(self.fixed_cost_per_s, QUADRANTS, "fixed_cost_per_s", min_val=0.0)
        _validate_key_map(self.proportional_cost_per_s, QUADRANTS, "proportional_cost_per_s", min_val=0.0)
        return self


class ThermoCityConfig(BaseModel):
    version: str = "0.2.0"
    geometry: GeometryConfig
    simulation: SimulationTimeConfig
    arrivals: ArrivalsConfig
    vehicle_idm: IDMConfig
    pedestrian_social: PedestrianSocialConfig
    signals: SignalsConfig
    gap_acceptance: GapAcceptanceConfig
    choice: ChoiceConfig
    commerce: CommerceConfig

    def with_overrides(self, updates: dict) -> "ThermoCityConfig":
        """Return a validated copy with nested dict overrides applied."""
        raw = self.model_dump()
        _deep_update(raw, updates)
        return ThermoCityConfig.model_validate(raw)


def _deep_update(base: dict, updates: dict) -> None:
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(base.get(key), dict):
            _deep_update(base[key], value)
        else:
            base[key] = value


@dataclass(frozen=True)
class RNGStreams:
    """Independent per-subsystem random number generators for reproducible experiments."""

    master_seed: int
    stream_seeds: Dict[str, int]
    vehicle_arrivals: np.random.Generator
    pedestrian_arrivals: np.random.Generator
    agent_heterogeneity: np.random.Generator
    destination_choice: np.random.Generator
    gap_acceptance: np.random.Generator
    commerce_service: np.random.Generator


SUBSYSTEM_STREAM_NAMES = (
    "vehicle_arrivals",
    "pedestrian_arrivals",
    "agent_heterogeneity",
    "destination_choice",
    "gap_acceptance",
    "commerce_service",
)


def derive_rng_streams(master_seed: int) -> RNGStreams:
    """Spawn independent RNG streams from a master integer seed."""
    root_seq = np.random.SeedSequence(int(master_seed))
    children = root_seq.spawn(len(SUBSYSTEM_STREAM_NAMES))
    generators = {
        name: np.random.default_rng(child)
        for name, child in zip(SUBSYSTEM_STREAM_NAMES, children)
    }
    stream_seeds = {
        name: int(child.generate_state(1, dtype=np.uint64)[0])
        for name, child in zip(SUBSYSTEM_STREAM_NAMES, children)
    }
    return RNGStreams(
        master_seed=int(master_seed),
        stream_seeds=stream_seeds,
        **generators,
    )


def default_config_path() -> Path:
    """Return path to config/baseline.yaml relative to repository root."""
    return Path(__file__).resolve().parents[2] / "config" / "baseline.yaml"


def load_config(path: str | Path | None = None) -> ThermoCityConfig:
    """Load and validate a ThermoCity YAML configuration file."""
    target = Path(path) if path is not None else default_config_path()
    with target.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    return ThermoCityConfig.model_validate(data)
