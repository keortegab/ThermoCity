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
    env_port = os.environ.get("PORT")
    default_port = int(env_port) if env_port else 8050
    default_host = "0.0.0.0" if env_port else "127.0.0.1"

    parser = argparse.ArgumentParser(description="ThermoCity Lab — Laboratorio interactivo 2D")
    parser.add_argument("--host", default=default_host, help=f"Host de escucha (por defecto {default_host})")
    parser.add_argument("--port", type=int, default=default_port, help=f"Puerto HTTP (por defecto {default_port})")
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
