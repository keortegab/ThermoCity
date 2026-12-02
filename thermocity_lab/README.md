# ThermoCity Lab

Versión reconstruida del laboratorio computacional interactivo de ThermoCity con motor desacoplado, renderizado 2D en HTML Canvas (`requestAnimationFrame`), análisis cuantitativo, experimentos guiados y tarjetas teóricas didácticas.

## Ejecución desde esta subcarpeta

```bash
cd thermocity_lab
../.venv/bin/python run.py --port 8050
```

O desde la raíz del repositorio `ThermoCity/`:

```bash
.venv/bin/python thermocity_lab/run.py --port 8050
```

Abrir en el navegador: `http://127.0.0.1:8050`

## Arquitectura

- `physics.py`: sesión microscópica desacoplada (`LabSimulationSession`) que reutiliza IDM, semáforos, brechas, elección Logit, colas M/M/1/K y evolución económica de `thermocity`, añadiendo hash espacial $O(N)$ para fuerzas sociales, filtrado de rutas redundantes (`n_cross == min_cross`), enrutamiento por esquinas de acera y zonas de espera en bordillos.
- `experiments.py`: barridos paramétricos, experimentos predefinidos (E0–E7) y ensambles multi-semilla con ejecución paralela.
- `theory_content.py`: tarjetas matemáticas compactas y calculadoras analíticas conectadas a `thermocity.theory`.
- `server.py` / `run.py`: servidor Starlette + Uvicorn + WebSocket (`orjson`) que mantiene el ciclo físico independiente del renderizado.
- `static/`: interfaz web ligera (`index.html`, `styles.css`, `app.js`), renderizador ortogonal 2D (`renderer.js`) con capa estática pre-renderizada e interpolación visual a 60 FPS, y gráficas científicas en Canvas 2D (`charts.js`).
