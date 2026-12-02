# ThermoCity Lab

Laboratorio computacional interactivo en 2D para estudiar la dinámica acoplada de una intersección urbana abierta: tráfico vehicular, movilidad peatonal, semáforos, aceptación de brechas, elección de destinos comerciales, colas finitas y evolución económica de cuatro establecimientos en competencia.

> **Alcance:** ThermoCity es un modelo mecanístico y estocástico con fines educativos y experimentales, no un simulador profesional de ingeniería de tránsito ni una herramienta calibrada empíricamente.

---

## Características principales

- **Simulación física desacoplada (`dt = 0.05 s`):** servidor en Python (**Starlette + Uvicorn + WebSockets + orjson**) independiente del renderizado del navegador.
- **Visualización 2D fluida a 60 FPS en HTML Canvas 2D:** vista cenital ortogonal fija con vehículos orientados y luces de freno, peatones individualizados con hash espacial $O(N)$, aceras en L, pasos cebra señalizados, cruces de deseo a mitad de brazo, zonas de espera, semáforos y cuatro comercios (`NW`, `NE`, `SE`, `SW`) con cola y escala económica $w_j$ visibles.
- **Controles interactivos en vivo:** tasas de llegada vehicular ($\lambda_v$) y peatonal ($\lambda_p$), exponente de atractivo ($a$), sensibilidad al costo ($\beta$), tamaño inicial ($w_0$), tiempos semafóricos, cruces no señalizados, colas ($K_0, \mu_0$) y parámetros económicos ($p, c_0, c_1, \epsilon$).
- **Análisis cuantitativo:** gráficas de agentes en el tiempo, espera peatonal, longitud de colas, cruces señalizados vs. brechas, embudo comercial (*elecciones → visitas → compras efectivas → demanda perdida*), participación de mercado, evolución económica $w_j(t)$ e indicadores de concentración ($S_{\rm norm}, H, m$), más exportación a CSV.
- **Experimentos guiados y ensambles:** presets listos para responder preguntas científicas (E0–E7), barridos personalizados de parámetros y ejecución paralela multi-semilla.
- **Teoría y ecuaciones:** tarjetas compactas con ecuación exacta, variables, interpretación, conexión con el simulador y calculadoras analíticas interactivas.

---

## Estructura del proyecto

```text
ThermoCity/
├── README.md                        # Esta guía
├── requirements.txt                 # Dependencias exactas para ejecutar el laboratorio y pruebas
├── pyproject.toml                   # Configuración de pytest y metadatos del paquete científico
├── config/
│   ├── baseline.yaml                # Parámetros base en unidades SI y créditos normalizados
│   └── parameter_schema.yaml        # Esquema, unidades y cotas de validación
├── src/thermocity/                  # Núcleo científico del modelo
│   ├── config.py                    # Carga, validación Pydantic y flujos RNG independientes
│   ├── geometry/                    # Carriles, aceras, esquinas, cruces y grafo peatonal
│   ├── agents/                      # Vehículos, peatones y procesos de llegada Poisson
│   ├── dynamics/                    # IDM vehicular, fuerzas sociales, semáforos y brechas
│   ├── behavior/                    # Costo inclusivo normalizado y elección Logit de destino/ruta
│   ├── commerce/                    # Establecimientos, colas M/M/1/K, contabilidad y evolución lenta
│   ├── simulation/                  # Estado, eventos y persistencia en JSON/CSV
│   ├── observables/                 # Densidad/flujo por núcleo (ρ, J) y métricas viales/comerciales
│   ├── analysis/                    # Entropía normalizada, Herfindahl y orden de simetría m
│   └── theory/                      # Soluciones analíticas, modelo reducido 4-tiendas y contraste
├── thermocity_lab/                  # Aplicación principal del laboratorio interactivo
│   ├── run.py                       # Punto de entrada CLI (Uvicorn)
│   ├── server.py                    # API HTTP + WebSocket y bucle físico independiente
│   ├── physics.py                   # Motor optimizado (hash espacial O(N) y rutas limpias)
│   ├── experiments.py               # Barridos paramétricos, presets E0–E7 y ensambles paralelos
│   ├── theory_content.py            # Tarjetas teóricas y calculadoras conectadas a thermocity.theory
│   ├── static/                      # Frontend puro sin dependencias de build (HTML/CSS/JS + Canvas 2D)
│   │   ├── index.html
│   │   ├── styles.css
│   │   ├── app.js
│   │   ├── renderer.js              # Renderizador 2D ortogonal con interpolación temporal
│   │   └── charts.js                # Gráficas científicas en Canvas 2D
│   ├── tests/
│   │   └── test_lab.py              # Pruebas de motor, servidor HTTP/WS, experimentos y rendimiento
│   └── README.md
├── tests/                           # Pruebas unitarias e integración del núcleo científico
│   ├── unit/
│   └── integration/
└── ThermoCity_Documentacion/        # Especificación matemática, experimental y de validación
```

---

## Instalación y ejecución

Requiere **Python 3.11+**.

```bash
git clone https://github.com/keortegab/ThermoCity.git
cd ThermoCity

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

### Ejecutar el laboratorio

Desde la raíz del repositorio:

```bash
python thermocity_lab/run.py --port 8050
```

O directamente desde la subcarpeta `thermocity_lab/`:

```bash
cd thermocity_lab
../.venv/bin/python run.py --port 8050
```

Abrir en el navegador: **http://127.0.0.1:8050**

---

## Ejecutar pruebas

```bash
pytest thermocity_lab/tests/test_lab.py tests -v
```

---

## Documentación científica

- [Especificación del producto](ThermoCity_Documentacion/PROJECT_SPEC.md)
- [Modelo matemático y computacional](ThermoCity_Documentacion/MATHEMATICAL_MODEL.md)
- [Protocolo experimental](ThermoCity_Documentacion/EXPERIMENTAL_FRAMEWORK.md)
- [Protocolo de verificación y validación](ThermoCity_Documentacion/VALIDATION_PROTOCOL.md)
- [Registro de decisiones de modelado](ThermoCity_Documentacion/DECISION_REGISTER.md)
