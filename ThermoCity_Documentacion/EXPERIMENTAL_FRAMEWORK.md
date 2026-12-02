# ThermoCity — Protocolo experimental

**Versión:** 0.2  
**Regla:** todos los experimentos parten de una configuración registrada y se ejecutan con parámetros controlados.

---

## 1. Objetivo

Cuantificar cómo los cambios de transporte, movilidad, cruce y economía alteran:
- densidad y flujo espacial de vehículos;
- densidad y flujo espacial de peatones;
- espera, tiempos de recorrido y modalidad de cruce;
- visitas, compras completadas y colas;
- productividad, beneficio y superficie de los cuatro comercios.

## 2. Estado de referencia (`baseline`)

Valores iniciales ilustrativos, diseñados para que el modelo pueda ejecutarse y no presentados como calibración empírica:

### Geometría
| Parámetro | Valor |
|---|---:|
| Longitud de cada brazo desde centro | 60 m |
| Ancho de carril | 3.25 m |
| Carriles por avenida | 2, uno por sentido |
| Ancho de andén | 2.0 m |
| Resolución del mapa | 1 m |
| Ancho del núcleo espacial gaussiano | 2 m |

### Llegadas y movimiento
| Parámetro | Valor |
|---|---:|
| Llegada vehicular por aproximación | 0.10 veh/s |
| Llegada peatonal por portal | 0.05 peat/s |
| Velocidad deseada vehicular | Normal(11.1, 1.0) m/s, truncada [8.0, 13.9] |
| Velocidad peatonal | Normal(1.30, 0.15) m/s, truncada [0.8, 1.8] |
| Paso microscópico | 0.05 s |
| Registro de observables | 0.5 s |
| Horizonte total | 3600 s |
| Ventana transitoria de transporte | 600 s |
| Actualización económica | cada 60 s |

### IDM
| Parámetro | Valor |
|---|---:|
| Aceleración \(a\) | 1.0 m/s² |
| Desaceleración cómoda \(b\) | 2.0 m/s² |
| Tiempo de avance \(T\) | 1.2 s |
| Distancia mínima \(s_0\) | 2.0 m |
| Longitud vehicular | 4.5 m |
| Exponente \(\delta\) | 4 |

### Peatones y aceptación de brechas
| Parámetro | Valor |
|---|---:|
| Tiempo de relajación social \(\tau\) | 0.5 s |
| Amplitud de repulsión peatonal \(A_{\rm soc}\) | 2.0 m/s² |
| Alcance de repulsión \(B_{\rm soc}\) | 0.30 m |
| Radio personal | 0.30 m |
| Aceleración peatonal máxima | 3.0 m/s² |
| Margen individual adicional de brecha \(h_i\) | Normal(1.0, 0.25) s, truncada [0.5, 1.5] |
| Margen duro de despeje \(t_{safe}\) | 0.5 s |
| Tiempo adicional de despeje \(t_{clear}\) | 0.5 s |
| Dispersión logística de aceptación \(\sigma_g\) | 0.5 s |
| Umbral operacional de cierre \(w_{close}\) | 0.10 |

### Semáforos
Ciclo de 90 s: 30 s norte-sur, 3 s despeje, 30 s este-oeste, 3 s despeje, 18 s peatonal, 6 s despeje peatonal.

### Elección y comercio
| Parámetro | Valor |
|---|---:|
| Tamaño inicial \(w_j\) | 1.0 en los cuatro locales |
| Superficie de referencia \(W_{\rm ref}\) | 100 m² |
| Sensibilidad al atractivo \(a\) | 1.0 |
| Sensibilidad al costo \(\beta\) | 0.02 s\(^{-1}\) |
| Tasa de servicio base \(\mu_0\) | 0.10 clientes/s |
| Capacidad base de sistema \(K_0\) | 8 clientes |
| Ingreso por compra \(p_j\) | 1 crédito/cliente |
| Costo fijo \(c_{0,j}\) | 0.01 créditos/s |
| Costo proporcional \(c_{1,j}\) | 0.02 créditos/s |
| Beneficio de referencia \(\mathcal P_{\rm ref}\) | 0.05 créditos/s |
| Adaptación económica \(\epsilon\) | \(1/3600\) s\(^{-1}\) |
| Bloque económico \(\Delta T_e\) | 60 s |

Todos los parámetros de esta tabla son valores de arranque exploratorios, no datos medidos ni parámetros calibrados. Los parámetros sociales y de brecha deben exponerse en `baseline.yaml` y poder variarse en el modo avanzado. El umbral de cierre también es provisional y debe quedar registrado. La distribución truncada se muestrea una vez por agente y queda registrada en la semilla.

El baseline debe ser simétrico: mismas tasas y distribuciones en aproximaciones equivalentes, cuatro comercios iguales y semáforos simétricos.

## 3. Protocolo general

Cada experimento:
1. carga una configuración base;
2. cambia únicamente los parámetros especificados;
3. registra semilla y versión;
4. ejecuta un período transitorio;
5. mide durante una ventana definida;
6. guarda series completas y métricas;
7. repite con ensambles cuando se requiera inferencia.

Para comparar escenarios se utilizan semillas emparejadas y flujos aleatorios independientes por subsistema. No se deben comparar una realización de baseline con otra realización aleatoria sin controlar la variabilidad.

## 4. Experimentos obligatorios

### E0 — Baseline
Ejecutar el estado de referencia y comprobar simetría estadística en el conjunto de parámetros simétricos. No exigir que una realización individual tenga cuatro curvas idénticas: el ruido puede romper simetría instantáneamente.

### E1 — Barrido de flujo vehicular
Variar \(\lambda_v\) manteniendo los demás parámetros fijos.

Medir:
- densidad por carril;
- flujo por sección;
- velocidad media;
- longitud de colas vehiculares;
- espera peatonal;
- proporción de cruces señalizados/no señalizados;
- distribución de destinos y productividad.

### E2 — Barrido de flujo peatonal
Variar \(\lambda_p\).

Medir:
- densidad peatonal;
- flujo por andén y cruce;
- tiempos de recorrido;
- visitas, compras completadas y demanda perdida;
- colas comerciales;
- productividad y beneficio.

### E3 — Control semafórico
Comparar el ciclo protegido de referencia con ciclos alternativos. Mantener igual el flujo de llegada y la geometría.

Medir retraso vehicular, espera peatonal, flujo completado y distribución comercial. No presentar un ciclo como óptimo sin una función objetivo explícita.

### E4 — Cruce señalizado frente a cruce mixto
Comparar:
- solo cruces señalizados;
- cruces señalizados más rutas no señalizadas con aceptación de brechas.

Medir tiempo de espera, modalidad de cruce, brechas aceptadas/rechazadas y proxies TTC/PET. No interpretar esos proxies como probabilidad de accidente.

### E5 — Sensibilidad a la accesibilidad
Variar \(\beta\) y la tasa vehicular. Estudiar cómo el costo temporal de cruzar modifica el reparto de peatones y compradores.

### E6 — Sensibilidad al atractivo comercial
Variar \(a\) desde valores menores hasta mayores que uno. Comparar con el resultado analítico reducido de la sección 12 de `MATHEMATICAL_MODEL.md`, sin asumir que el umbral \(a=1\) persiste en el sistema completo.

### E7 — Ruptura de simetría
Ejecutar:
- cuatro comercios idénticos;
- perturbación pequeña en una esquina;
- perturbaciones equivalentes aplicadas por separado a las cuatro esquinas;
- diferentes semillas.

Medir orden de simetría \(m\), concentración, distribución de ganadores y persistencia de la ventaja.

### E8 — Barridos bidimensionales
Como mínimo:
- \((\lambda_v,\beta)\);
- \((\lambda_p,a)\);
- \((a,\beta)\).

Representar métricas continuas (productividad, entropía, concentración, espera) sobre el espacio de parámetros. No forzar categorías discretas si no hay un criterio físico/estadístico definido.

### E9 — Productividad colectiva
Comparar baseline y escenarios modificados mediante:

\[
\Delta\Pi_j^{(m)}
=\Pi_{j,\rm escenario}^{(m)}
-\Pi_{j,\rm baseline}^{(m)}.
\]

Responder:
- ¿mejoran los cuatro comercios simultáneamente?
- ¿mejoran algunos y otros empeoran?
- ¿aumenta la superficie pero disminuye productividad por m²?
- ¿el aumento es robusto entre realizaciones?

Para afirmar mejora simultánea, construir intervalos simultáneos de confianza para el vector de cuatro diferencias (por ejemplo, bootstrap max-\(t\)) y exigir que los cuatro límites inferiores superen un margen práctico \(\delta_j\) fijado antes del análisis. Reportar también la probabilidad empírica de que las cuatro diferencias sean positivas. No inferir mejora conjunta a partir de cuatro medias positivas.

### E10 — Ensambles y distinguibilidad
Repetir E0–E9 con múltiples semillas. Reportar medias, desviaciones, intervalos, tamaños de efecto y distribuciones de resultados finales.

## 5. Observables

### Transporte
- entradas/salidas por aproximación;
- flujo por sección (veh/s/carril);
- densidad longitudinal por carril (veh/m/carril);
- densidad areal suavizada (veh/m²);
- velocidad media;
- tiempo de viaje;
- cola vehicular.

### Peatones
- entradas/salidas;
- densidad areal (peat/m²);
- campo de flujo (peat/(m·s));
- flujo por cruce (peat/s);
- tiempo de espera;
- tiempo de recorrido;
- brechas ofrecidas/aceptadas/rechazadas;
- TTC/PET proxy.

### Comercio
Por establecimiento:
- destinos elegidos;
- llegadas;
- cola;
- compras completadas;
- demanda perdida;
- tasa de compras \(Q_j\);
- productividad \(\Pi_j\);
- ingresos;
- costos;
- beneficio;
- superficie \(W_j\).

### Distribución colectiva
- participaciones \(p_j\);
- entropía normalizada;
- Herfindahl \(H\);
- orden de simetría \(m\);
- distribución de ganadores por realización.

## 6. Estacionariedad y tendencias

No se etiquetará una ejecución como estacionaria por inspección visual. Se guardarán:
- series instantáneas;
- medias móviles;
- medias por bloques;
- pendientes de medias móviles;
- variabilidad entre bloques.

Una ventana se podrá marcar como aproximadamente estacionaria si la pendiente de la media por bloques es menor que una tolerancia relativa predefinida y no hay tendencia persistente en las ventanas consecutivas. La tolerancia debe ser parámetro de análisis, no una constante oculta.

La dinámica comercial puede no alcanzar estacionariedad durante el horizonte de una ejecución. En ese caso se reporta tendencia transitoria, no equilibrio.

## 7. Ensambles y reproducibilidad

Configuración de análisis:
- modo exploratorio: \(M=20\) realizaciones;
- modo robustez: \(M=100\) realizaciones o más, sujeto a convergencia de estimadores;
- semillas y configuraciones guardadas por realización.

Estos números son puntos de partida computacionales, no garantías estadísticas. El tamaño final se determina por precisión deseada y estabilidad de los intervalos.

Usar flujos RNG separados para:
- llegadas vehiculares;
- llegadas peatonales;
- heterogeneidad de agentes;
- decisiones de destino;
- aceptación de brechas;
- servicio comercial.

## 8. Distinguibilidad

Separar:
- diferencia visual;
- diferencia estimada;
- diferencia estadísticamente respaldada;
- equivalencia práctica.

Para comparaciones pareadas:
- diferencia media e intervalo de confianza;
- tamaño de efecto;
- bootstrap por realización;
- corrección por comparaciones múltiples si se prueban muchas métricas;
- prueba de equivalencia si se afirma que dos resultados son prácticamente iguales.

La ausencia de significancia no demuestra igualdad.

## 9. Criterios de aceptación

- Todos los experimentos se pueden ejecutar desde la interfaz o un runner documentado.
- Los parámetros no estudiados permanecen constantes.
- Cada resultado conserva configuración, semilla y versión.
- Los mapas y gráficas se generan a partir de observables del motor.
- Los ensambles guardan las realizaciones individuales.
- Los diagramas de parámetros se basan en métricas continuas reproducibles.
- Los resultados exportados permiten rehacer el análisis.
