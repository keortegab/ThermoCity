"""Punto de entrada CLI para ejecutar ThermoCity Lab desde su subcarpeta o raíz."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

# Ensure both ThermoCity/ and ThermoCity/src/ are importable even when executed inside thermocity_lab/
_LAB_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _LAB_DIR.parent
for _p in (str(_REPO_ROOT), str(_REPO_ROOT / "src")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import uvicorn  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description="ThermoCity Lab — Laboratorio interactivo 2D")
    parser.add_argument("--host", default="127.0.0.1", help="Host de escucha (por defecto 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8050, help="Puerto HTTP (por defecto 8050)")
    args = parser.parse_args()

    os.environ.setdefault("PYTHONUNBUFFERED", "1")
    print(f"ThermoCity Lab ejecutándose en http://{args.host}:{args.port}")
    uvicorn.run(
        "thermocity_lab.server:app",
        host=args.host,
        port=args.port,
        log_level="warning",
        ws_ping_interval=20.0,
        ws_ping_timeout=20.0,
    )


if __name__ == "__main__":
    main()
