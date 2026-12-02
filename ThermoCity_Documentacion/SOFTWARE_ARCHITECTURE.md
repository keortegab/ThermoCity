# ThermoCity — Arquitectura de software

**Versión:** 0.2  
**Principio:** el motor científico es independiente de la interfaz.

---

## 1. Tecnologías

- Python para simulación, análisis y orquestación.
- NumPy para vectores y cálculo numérico.
- SciPy para integración, distribuciones y análisis estadístico cuando proceda.
- Streamlit para la interfaz.
- Plotly para series, mapas y diagramas.
- Three.js/WebGL opcional para la escena espacial; no es requisito para validar el motor.
- pytest para pruebas.
- pandas para tablas y exportación.

No se requiere GPU.

## 2. Arquitectura por capas

### Configuración
Carga y valida geometría, parámetros, unidades, semillas y protocolos.

### Geometría
Define carriles, andenes, cruces, zonas de conflicto, comercios y portales.

### Motor microscópico
Actualiza vehículos, peatones, semáforos, brechas, rutas, colas y eventos.

### Economía
Calcula compras completadas, ingresos, costos, beneficio, productividad y evolución de superficie.

### Observables
Construye densidades, campos de flujo, series, tiempos, colas e indicadores de distribución.

### Experimentos y ensambles
Ejecuta baseline, escenarios, barridos, semillas emparejadas y agregación estadística.

### Interfaz
Controla experimentos y visualiza resultados. No contiene ecuaciones ni reglas del modelo.

## 3. Estructura propuesta

```text
ThermoCity/
├── README.md
├── PROJECT_SPEC.md
├── MATHEMATICAL_MODEL.md
├── EXPERIMENTAL_FRAMEWORK.md
├── SOFTWARE_ARCHITECTURE.md
├── VALIDATION_PROTOCOL.md
├── DECISION_REGISTER.md
├── pyproject.toml
├── Makefile
├── config/
│   ├── baseline.yaml
│   └── parameter_schema.yaml
├── src/thermocity/
│   ├── config.py
│   ├── geometry/
│   │   ├── intersection.py
│   │   ├── road_network.py
│   │   ├── sidewalks.py
│   │   └── crossings.py
│   ├── agents/
│   │   ├── vehicle.py
│   │   ├── pedestrian.py
│   │   └── arrivals.py
│   ├── dynamics/
│   │   ├── idm.py
│   │   ├── social_force.py
│   │   ├── signals.py
│   │   └── gap_acceptance.py
│   ├── behavior/
│   │   ├── route_choice.py
│   │   └── destination_choice.py
│   ├── commerce/
│   │   ├── establishment.py
│   │   ├── queue.py
│   │   ├── accounting.py
│   │   └── evolution.py
│   ├── simulation/
│   │   ├── engine.py
│   │   ├── scheduler.py
│   │   ├── state.py
│   │   └── events.py
│   ├── observables/
│   │   ├── density.py
│   │   ├── flux.py
│   │   ├── transport.py
│   │   └── commerce.py
│   ├── experiments/
│   │   ├── runner.py
│   │   ├── sweeps.py
│   │   ├── ensembles.py
│   │   └── paired_comparison.py
│   └── analysis/
│       ├── statistics.py
│       ├── symmetry.py
│       ├── stationarity.py
│       └── distinguishability.py
├── ui/
│   ├── app.py
│   ├── pages/
│   │   ├── intersection.py
│   │   ├── controls.py
│   │   ├── transport.py
│   │   ├── commerce.py
│   │   └── experiments.py
│   └── components/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── acceptance/
├── data/
└── results/
```

El agente puede modificar nombres si lo justifica, pero debe conservar la separación funcional.

## 4. Contratos de ejecución

API conceptual:

```python
config = load_config("config/baseline.yaml")
result = run_simulation(config, seed=12345)

ensemble = run_ensemble(
    config=config,
    seeds=[101, 102, 103],
)
```

`run_simulation` debe devolver:
- configuración efectiva;
- eventos;
- series de observables;
- snapshots espaciales;
- métricas finales;
- estado de ejecución y advertencias.

`run_ensemble` conserva cada realización antes de calcular agregados.

## 5. Integración temporal

El motor debe distinguir:
- paso microscópico;
- frecuencia de registro;
- intervalo de actualización económica;
- frecuencia de renderizado.

La interfaz puede mostrar menos cuadros que los calculados. No puede modificar las trayectorias científicas para hacer la animación más fluida.

Las actualizaciones de agentes deben seguir un orden explícito y determinista:
1. actualizar señales;
2. generar llegadas;
3. actualizar movimiento vehicular;
4. actualizar decisiones/esperas/cruces peatonales;
5. procesar llegadas a comercios y servicio;
6. registrar eventos;
7. calcular observables;
8. al cerrar el bloque económico, actualizar \(w_j\).

El orden exacto debe documentarse y probarse porque afecta sistemas acoplados.

## 6. Aleatoriedad reproducible

No usar generadores aleatorios globales ocultos. Crear flujos RNG independientes por subsistema. Registrar semilla maestra y semillas derivadas.

Para comparaciones pareadas, usar números aleatorios comunes cuando sea posible. Si el número de eventos cambia, la correspondencia debe definirse por agente/evento y no depender solamente del orden de llamadas.

## 7. Rendimiento

- El motor no depende de Streamlit.
- No recalcular todo el historial en cada frame.
- Guardar snapshots a frecuencia configurable.
- Renderizar una submuestra de agentes si es necesario, sin submuestrear los observables.
- Ensambles en procesos/tareas separados cuando convenga.
- Mostrar progreso y permitir cancelación segura.
- Mantener la aplicación ejecutable al final de cada hito.

## 8. Persistencia

Cada experimento guarda:
- ID;
- configuración completa;
- versión de código;
- dependencias;
- semilla(s);
- fecha;
- estado de finalización;
- series y snapshots;
- métricas;
- advertencias.

Formato mínimo: JSON para configuración/metadatos y CSV/Parquet para resultados.

## 9. Reglas obligatorias para el agente

1. Leer los seis documentos antes de programar.
2. Implementar primero el experimento mínimo end-to-end.
3. No crear módulos huérfanos.
4. No inventar calibraciones ni afirmar validación empírica.
5. No cambiar ecuaciones sin registrar la modificación y su consecuencia.
6. Mantener una aplicación funcional por hito.
7. Ejecutar pruebas y reportar salidas reales.
8. No presentar datos de demostración como resultados de simulación.
9. Mantener la documentación sincronizada con el código.
10. No requerir GPU.
