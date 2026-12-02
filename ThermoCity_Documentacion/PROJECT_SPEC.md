# ThermoCity — Especificación maestra del producto

**Versión:** 0.2  
**Estado:** especificación científica y funcional para implementación  
**Reemplaza:** documentación ThermoCity v0.1  
**Unidades físicas:** SI, salvo magnitudes económicas normalizadas.

---

## 1. Definición del producto

ThermoCity es un laboratorio computacional interactivo para estudiar una intersección urbana abierta en la que interactúan:

- vehículos que atraviesan dos avenidas perpendiculares en doble sentido;
- peatones que ingresan desde cuatro accesos, caminan por andenes y cruzan las vías;
- cuatro establecimientos comerciales, uno en cada esquina;
- semáforos peatonales y vehiculares;
- decisiones estocásticas de movilidad, cruce y destino;
- una dinámica económica lenta que modifica el tamaño comercial en función del beneficio.

El producto debe permitir establecer un **estado de referencia**, modificar parámetros y observar cómo cambian simultáneamente:

1. la distribución espacial y temporal del transporte;
2. la distribución espacial y temporal de los peatones;
3. la demanda, productividad y evolución de cada comercio.

El resultado central es un experimento reproducible y visualmente interpretable. Los módulos internos solo se justifican si contribuyen a este resultado.

## 2. Pregunta central

¿Cómo modifican las tasas de llegada, la congestión, las reglas de cruce y la sensibilidad de elección la distribución espacial de los flujos y la estructura económica de cuatro establecimientos que compiten por una población peatonal finita?

Pregunta económica específica:

**¿Bajo qué condiciones pueden los cuatro establecimientos aumentar simultáneamente su productividad por unidad de superficie, y bajo cuáles la demanda se concentra de forma persistente en uno o varios de ellos?**

No se presupone que el sistema tenga que producir coexistencia, dominancia o una transición. Esos resultados deben emerger de las reglas y medirse.

## 3. Geometría del sistema

La primera versión usa una intersección 2D con:

- cuatro aproximaciones: norte, sur, este y oeste;
- una avenida norte-sur y otra este-oeste;
- una calzada por avenida con un carril por sentido;
- cuatro andenes de esquina y cuatro establecimientos: NW, NE, SE y SW;
- cuatro cruces peatonales señalizados, uno por brazo de la intersección;
- cuatro enlaces de cruce no señalizado tipo *desire line*, uno por aproximación, situados a mitad del brazo y separados del paso señalizado;
- cuatro portales peatonales externos, uno por cuadrante/sector de andén, conectados a la red de aceras;
- cuatro conjuntos de señalización ubicados en las esquinas, con indicaciones vehiculares y peatonales;
- fronteras abiertas de entrada y salida.

Los peatones pueden llegar al comercio por el paso señalizado o por un enlace no señalizado de deseo, cuando exista una ruta geométricamente conectada. Los vehículos circulan rectos a través de la intersección. Los giros vehiculares y los cambios de carril quedan fuera del alcance de la primera versión. Esta simplificación evita introducir conflictos de giro antes de validar la dinámica fundamental.

La geometría debe ser parametrizable y estar definida en metros. Se utilizará una geometría de referencia ilustrativa, no calibrada a una intersección real:

| Magnitud | Valor inicial | Estado |
|---|---:|---|
| Longitud de cada brazo desde el centro | 60 m | Provisional |
| Ancho de cada carril | 3.25 m | Provisional |
| Carriles por avenida | 2, uno por sentido | Definición del MVP |
| Ancho de andén | 2.0 m | Provisional |
| Ancho de calzada a cruzar | 6.5 m | Derivado de dos carriles |
| Resolución de mapa espacial | 1 m | Parámetro numérico |
| Ancho del núcleo de suavizado | 2 m | Provisional |

Todos estos valores deben vivir en `config/baseline.yaml`, no en constantes dispersas.

## 4. Agentes y escalas

### 4.1 Vehículos
Ingresan mediante procesos de llegada por aproximación, circulan en carriles fijos, obedecen el control semafórico y salen por la aproximación opuesta.

### 4.2 Peatones
Ingresan por cuatro portales peatonales. Cada peatón posee velocidad deseada, tolerancia individual a las brechas, origen, destino comercial, ruta y estado (caminar, esperar, cruzar, hacer fila, comprar, salir).

### 4.3 Comercios
Cada comercio tiene una superficie normalizada \(w_j=W_j/W_{\rm ref}\), una atracción comercial, una cola de servicio, una tasa de servicio, ingresos, costos y productividad. \(w_j=1\) representa la superficie de referencia \(W_{\rm ref}=100\,\mathrm{m^2}\).

### 4.4 Escalas temporales
- Movimiento y decisiones: paso microscópico \(\Delta t=0.05\,\mathrm{s}\) como valor inicial.
- Registro de observables: cada \(0.5\,\mathrm{s}\).
- Actualización económica: cada \(\Delta T_e=60\,\mathrm{s}\).
- La condición de separación de escalas es \(\epsilon\Delta T_e\ll1\).

La economía se actualiza con tasas de demanda/servicio promediadas durante cada bloque, no con el ruido de un único evento.

## 5. Experimento mínimo obligatorio

La aplicación debe permitir:

1. cargar `baseline`;
2. iniciar la intersección con cuatro comercios iguales;
3. observar vehículos y peatones en movimiento;
4. modificar tasas de llegada, velocidades, sensibilidad al costo, tiempos semafóricos y parámetros económicos;
5. observar mapas de densidad y campos vectoriales de flujo;
6. observar conteos y flujos por acceso y cruce;
7. observar demanda, productividad, beneficio y superficie de cada comercio;
8. comparar baseline y escenario modificado;
9. repetir escenarios mediante ensambles;
10. exportar datos y configuración.

## 6. Visualizaciones obligatorias

### A. Intersección animada
Vehículos, peatones, carriles, andenes, cruces, semáforos, comercios, rutas y colas comerciales.

### B. Campos espaciales
Para vehículos y peatones:
- densidad espacial suavizada;
- campo vectorial de flujo;
- mapas de ocupación por celda;
- secciones de medición configurables.

Deben distinguirse densidad y flujo: una zona puede tener densidad alta y flujo bajo por congestión.

### C. Series temporales
- flujo vehicular por aproximación;
- densidad vehicular por aproximación;
- velocidad vehicular media;
- flujo peatonal por acceso y cruce;
- densidad peatonal;
- tiempo de espera y de recorrido;
- elecciones, llegadas y compras completadas por comercio;
- productividad, beneficio y superficie por comercio;
- tamaño de cola y demanda perdida.

### D. Experimentos comparativos
Curvas baseline/escenario, diferencias pareadas, medias de ensamble, bandas de incertidumbre y mapas de parámetros.

## 7. Parámetros que el usuario puede modificar

**Transporte**
- tasa de llegada vehicular por aproximación;
- velocidad deseada media y dispersión;
- parámetros IDM: aceleración, desaceleración cómoda, tiempo de avance, distancia mínima.

**Peatones**
- tasa de llegada por portal;
- velocidad deseada media y dispersión;
- parámetros de relajación y repulsión del modelo peatonal.

**Cruces**
- duración de fases;
- habilitación de cruces no señalizados;
- brecha crítica media y dispersión;
- margen de seguridad temporal.

**Elección**
- exponente de atractivo \(a\);
- sensibilidad al tiempo generalizado \(\beta\);
- penalización temporal de rutas no señalizadas, si se calibra.

**Comercio**
- ingreso por compra;
- costo fijo y costo proporcional a superficie;
- tasa de adaptación económica \(\epsilon\);
- tasa de servicio por unidad de superficie;
- capacidad de cola por unidad de superficie.

**Experimento**
- duración;
- semilla;
- número de realizaciones;
- ventana de promediado;
- parámetros de barrido.

Los controles deben mostrar unidades y límites. No mostrar parámetros que no estén conectados al motor.

## 8. Alcance del MVP

Incluye:
- una intersección;
- movimiento vehicular IDM sin giros ni cambios de carril;
- movimiento peatonal por rutas y modelo de fuerza social simplificado;
- semáforos protegidos con fases exclusivas;
- cruce no señalizado con aceptación de brechas;
- elección probabilística de destino;
- colas comerciales y servicio;
- evolución económica de los cuatro comercios;
- campos espaciales y series temporales;
- comparación de escenarios y ensambles.

Fuera del MVP:
- red urbana completa;
- giros y cambios de carril;
- calibración para una ciudad real;
- predicción de tráfico real;
- optimización automática de señales;
- emisiones;
- modelos psicológicos individuales complejos;
- aprendizaje automático.

## 9. Criterios de aceptación

La aplicación no se considera terminada hasta que:
- un usuario puede ejecutar el experimento completo desde la interfaz;
- los controles modifican realmente el motor;
- los agentes entran y salen por fronteras abiertas;
- no hay colisiones vehiculares debidas a errores de integración;
- las señales gobiernan los movimientos previstos;
- los peatones no cruzan un paso señalizado durante fase prohibida;
- los cruces no señalizados verifican las brechas;
- los clientes se registran como atendidos solo al completar servicio;
- las variables económicas respetan la ecuación documentada;
- densidad y flujo se calculan con unidades correctas;
- se comparan escenarios bajo condiciones controladas;
- semillas y configuraciones se guardan;
- los ensambles no se confunden con una sola trayectoria;
- los resultados son exportables;
- pasan las pruebas unitarias, de integración y aceptación.

## 10. Alcance científico de las conclusiones

ThermoCity v0.2 es un modelo exploratorio y mecanístico. No es un gemelo digital ni una herramienta certificada de seguridad o ingeniería de tránsito.

Con cuatro comercios y una población finita, se hablará de **regímenes, concentración y ruptura de simetría**, no de transición de fase termodinámica en sentido estricto. Una transición de fase requeriría un análisis de límite de tamaño/escala y evidencia adicional.

El término «monopolio» se reservará para una dominancia operacional definida por un umbral explícito; la métrica primaria será concentración de demanda.

---

## 11. Referencias metodológicas principales

- Treiber, Hennecke & Helbing (2000), *Congested Traffic States in Empirical Observations and Microscopic Simulations*, Physical Review E 62, 1805. DOI: https://doi.org/10.1103/PhysRevE.62.1805
- Helbing & Molnár (1995), *Social force model for pedestrian dynamics*, Physical Review E 51, 4282. DOI: https://doi.org/10.1103/PhysRevE.51.4282
- McFadden (1974), *Conditional Logit Analysis of Qualitative Choice Behavior*. https://escholarship.org/content/qt0p99072q/qt0p99072q.pdf
- *To cross or not to cross? Review and meta-analysis of pedestrian gap acceptance decisions at midblock street crossings* (2021), Journal of Transport & Health 22, 101108. DOI: https://doi.org/10.1016/j.jth.2021.101108
