"""ThermoCity Lab — Reconstrucción del laboratorio interactivo 2D de alto rendimiento."""

from __future__ import annotations

import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"


def ensure_thermocity_path() -> Path:
    """Ensure the core scientific package `thermocity` is importable regardless of CWD."""
    src_str = str(SRC_DIR)
    if src_str not in sys.path:
        sys.path.insert(0, src_str)
    return REPO_ROOT


ensure_thermocity_path()
__version__ = "0.3.0-lab"
