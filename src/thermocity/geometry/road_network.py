"""Road network and directed lane definitions for the four-approach intersection."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Tuple

import numpy as np

from thermocity.config import GeometryConfig


@dataclass(frozen=True)
class Lane:
    """Directed single lane running straight through the intersection."""

    lane_id: str
    approach: str
    axis: str  # "NS" or "EW"
    direction: Tuple[float, float]
    start_pos: Tuple[float, float]
    end_pos: Tuple[float, float]
    length_m: float
    width_m: float
    stop_line_s: float
    conflict_intervals_s: Dict[str, Tuple[float, float]]

    def position_at(self, s: float) -> np.ndarray:
        """Convert 1D longitudinal coordinate s in [0, length_m] to 2D (x, y)."""
        return np.array(
            [
                self.start_pos[0] + self.direction[0] * s,
                self.start_pos[1] + self.direction[1] * s,
            ],
            dtype=float,
        )

    def velocity_vector(self, speed: float) -> np.ndarray:
        """Return 2D velocity vector (vx, vy) from scalar longitudinal speed."""
        return np.array([self.direction[0] * speed, self.direction[1] * speed], dtype=float)


def build_lanes(cfg: GeometryConfig) -> Dict[str, Lane]:
    """Construct the four directed lanes (NB, SB, EB, WB) from geometry config."""
    arm = cfg.arm_length_m
    half_lane = cfg.lane_width_m / 2.0
    total_len = 2.0 * arm
    stop_s = arm - cfg.stop_line_offset_m
    road_half = cfg.road_half_width_m
    cw_half = cfg.crosswalk_width_m / 2.0
    cw_center = road_half + cw_half
    mid_off = cfg.midblock_crossing_offset_m

    def _intervals(near_desire: str, near_cross: str, far_cross: str, far_desire: str) -> Dict[str, Tuple[float, float]]:
        return {
            near_desire: (arm - mid_off - cw_half, arm - mid_off + cw_half),
            near_cross: (arm - cw_center - cw_half, arm - cw_center + cw_half),
            "intersection_box": (arm - road_half, arm + road_half),
            far_cross: (arm + cw_center - cw_half, arm + cw_center + cw_half),
            far_desire: (arm + mid_off - cw_half, arm + mid_off + cw_half),
        }

    return {
        "NB": Lane(
            lane_id="NB",
            approach="S",
            axis="NS",
            direction=(0.0, 1.0),
            start_pos=(half_lane, -arm),
            end_pos=(half_lane, arm),
            length_m=total_len,
            width_m=cfg.lane_width_m,
            stop_line_s=stop_s,
            conflict_intervals_s=_intervals("desire_S", "cross_S", "cross_N", "desire_N"),
        ),
        "SB": Lane(
            lane_id="SB",
            approach="N",
            axis="NS",
            direction=(0.0, -1.0),
            start_pos=(-half_lane, arm),
            end_pos=(-half_lane, -arm),
            length_m=total_len,
            width_m=cfg.lane_width_m,
            stop_line_s=stop_s,
            conflict_intervals_s=_intervals("desire_N", "cross_N", "cross_S", "desire_S"),
        ),
        "EB": Lane(
            lane_id="EB",
            approach="W",
            axis="EW",
            direction=(1.0, 0.0),
            start_pos=(-arm, -half_lane),
            end_pos=(arm, -half_lane),
            length_m=total_len,
            width_m=cfg.lane_width_m,
            stop_line_s=stop_s,
            conflict_intervals_s=_intervals("desire_W", "cross_W", "cross_E", "desire_E"),
        ),
        "WB": Lane(
            lane_id="WB",
            approach="E",
            axis="EW",
            direction=(-1.0, 0.0),
            start_pos=(arm, half_lane),
            end_pos=(-arm, half_lane),
            length_m=total_len,
            width_m=cfg.lane_width_m,
            stop_line_s=stop_s,
            conflict_intervals_s=_intervals("desire_E", "cross_E", "cross_W", "desire_W"),
        ),
    }


APPROACH_TO_LANE = {
    "S": "NB",
    "N": "SB",
    "W": "EB",
    "E": "WB",
}
