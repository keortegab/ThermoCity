"""Fixed-time protected traffic signal controller for vehicles and pedestrians."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict

from thermocity.config import SignalsConfig


@dataclass(frozen=True)
class SignalState:
    """Snapshot of traffic and pedestrian signal indications at simulation time t."""

    time_s: float
    cycle_time_s: float
    phase_name: str  # NS_GREEN | NS_CLEARANCE | EW_GREEN | EW_CLEARANCE | PED_GREEN | PED_CLEARANCE
    time_remaining_in_phase_s: float
    lane_green: Dict[str, bool]
    pedestrian_green: bool
    pedestrian_total_clear_window_s: float  # Remaining time before NS_GREEN resumes (during PED_GREEN)

    def is_lane_stop_active(self, lane_id: str) -> bool:
        """Return True if vehicles in lane_id must stop at the red/clearance stop line."""
        return not self.lane_green[lane_id]

    def time_until_lane_green(self, lane_id: str, cfg: SignalsConfig) -> float:
        """Compute exact seconds until lane_id next receives GREEN (0.0 if already GREEN)."""
        if self.lane_green[lane_id]:
            return 0.0
        t_mod = self.cycle_time_s
        cycle = cfg.cycle_duration_s
        ns_end = cfg.ns_green_s
        ew_start = ns_end + cfg.ns_clearance_s
        if lane_id in ("NB", "SB"):
            # Next NS_GREEN starts at cycle wrap-around
            return max(0.0, cycle - t_mod)
        # EW lanes ("EB", "WB")
        if t_mod < ew_start:
            return max(0.0, ew_start - t_mod)
        return max(0.0, (cycle - t_mod) + ew_start)


def evaluate_signal_state(time_s: float, cfg: SignalsConfig) -> SignalState:
    """Evaluate the deterministic 6-stage signal cycle at simulation time t."""
    cycle = cfg.cycle_duration_s
    t_mod = float(time_s % cycle)

    t1 = cfg.ns_green_s
    t2 = t1 + cfg.ns_clearance_s
    t3 = t2 + cfg.ew_green_s
    t4 = t3 + cfg.ew_clearance_s
    t5 = t4 + cfg.pedestrian_green_s
    t6 = cycle

    if t_mod < t1:
        phase = "NS_GREEN"
        rem = t1 - t_mod
        lane_green = {"NB": True, "SB": True, "EB": False, "WB": False}
        ped_green = False
        ped_window = 0.0
    elif t_mod < t2:
        phase = "NS_CLEARANCE"
        rem = t2 - t_mod
        lane_green = {"NB": False, "SB": False, "EB": False, "WB": False}
        ped_green = False
        ped_window = 0.0
    elif t_mod < t3:
        phase = "EW_GREEN"
        rem = t3 - t_mod
        lane_green = {"NB": False, "SB": False, "EB": True, "WB": True}
        ped_green = False
        ped_window = 0.0
    elif t_mod < t4:
        phase = "EW_CLEARANCE"
        rem = t4 - t_mod
        lane_green = {"NB": False, "SB": False, "EB": False, "WB": False}
        ped_green = False
        ped_window = 0.0
    elif t_mod < t5:
        phase = "PED_GREEN"
        rem = t5 - t_mod
        lane_green = {"NB": False, "SB": False, "EB": False, "WB": False}
        ped_green = True
        ped_window = t6 - t_mod  # Includes PED_GREEN remaining + PED_CLEARANCE
    else:
        phase = "PED_CLEARANCE"
        rem = t6 - t_mod
        lane_green = {"NB": False, "SB": False, "EB": False, "WB": False}
        ped_green = False
        ped_window = 0.0

    return SignalState(
        time_s=time_s,
        cycle_time_s=t_mod,
        phase_name=phase,
        time_remaining_in_phase_s=rem,
        lane_green=lane_green,
        pedestrian_green=ped_green,
        pedestrian_total_clear_window_s=ped_window,
    )
