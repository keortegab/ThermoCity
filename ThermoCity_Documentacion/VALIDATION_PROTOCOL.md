# ThermoCity — Protocolo de verificación y validación

**Versión:** 0.2

---

## 1. Distinción conceptual

- **Verificación:** comprobar que el código implementa correctamente el modelo especificado.
- **Validación de componente:** comprobar si un submodelo representa razonablemente el fenómeno para el que se usa.
- **Validación del sistema acoplado:** evaluar si la combinación produce resultados compatibles con observaciones pertinentes.

Una prueba unitaria aprobada no demuestra validez empírica.

## 2. Verificación geométrica y contable

- Los carriles tienen dirección y límites correctos.
- Los cruces conectan las aceras previstas.
- Las rutas solo usan segmentos habilitados.
- Los agentes no atraviesan obstáculos por errores geométricos.
- Entradas − salidas = cambio de ocupación.
- Ningún agente desaparece sin evento registrado.

## 3. Verificación vehicular

- Un vehículo libre tiende a su velocidad deseada.
- La aceleración y desaceleración respetan los parámetros.
- Un líder más próximo reduce la velocidad de seguimiento.
- La línea de detención roja impide invadir el cruce.
- Vehículos no se solapan.
- Reducir \(\Delta t\) no altera sustancialmente las métricas agregadas.
- Las llegadas observadas concuerdan con la tasa Poisson dentro de incertidumbre.

## 4. Verificación peatonal

- Un peatón aislado sigue los waypoints a velocidad deseada.
- La repulsión evita solapamientos en el régimen de parámetros de referencia.
- Los peatones respetan barreras, bordes y estados semafóricos.
- Un peatón no entra al cruce señalizado en fase prohibida.
- En el cruce no señalizado, el intervalo disponible se calcula considerando todos los carriles que atraviesa.
- Las decisiones de aceptación aumentan con la brecha disponible y varían con la heterogeneidad individual.
- Todos los intentos y cruces quedan registrados.

## 5. Verificación de elección

- Las probabilidades son no negativas y suman uno.
- Igual atractivo e igual costo producen elección simétrica.
- Aumentar \(w_j\) no reduce \(P(j|i)\) manteniendo los demás factores.
- Aumentar el costo de acceso no aumenta la elección del destino correspondiente.
- La normalización del log-sum evita favorecer un comercio solo por duplicar una ruta idéntica.
- Casos extremos no producen NaN o infinito.

## 6. Verificación de colas y economía

- Las llegadas a tienda se distinguen de compras completadas.
- La tasa de servicio crece con \(w_j\) según \(\mu_j=\mu_0w_j\).
- La capacidad de sistema sigue \(K_j=\max(1,\lceil K_0w_j\rceil)\).
- Si la cola está llena, se registra demanda perdida.
- Ingreso = ingreso unitario × compras completadas.
- Beneficio = ingreso − costos.
- Productividad = compras completadas/(superficie física).
- La actualización económica mantiene \(w_j>0\).
- La actualización económica usa promedios por bloque, no eventos individuales instantáneos.
- La actualización numérica converge al reducir el paso/intervalo económico.

## 7. Pruebas de invariantes y casos límite

- Sin vehículos.
- Sin peatones.
- Sin ambos tipos.
- Llegadas simétricas.
- Llegadas asimétricas.
- Comercio con atractivo muy bajo.
- Tráfico intenso.
- Cola comercial saturada.
- Semáforo con fase peatonal muy corta.
- Todos los comercios con beneficio negativo.
- Beneficio positivo para los cuatro comercios.
- Una esquina con perturbación inicial.

Las expectativas se expresan como invariantes o tendencias cualitativas justificadas; no se inventan resultados numéricos.

## 8. Verificación del resultado analítico reducido

Implementar una prueba independiente del modelo reducido de cuatro comercios:
- calcular el equilibrio simétrico \(w^*\);
- calcular autovalores analíticos;
- estimar numéricamente el Jacobiano;
- comparar autovalores;
- verificar estabilidad transversal a ambos lados del umbral \(a_c\).

Esta prueba es separada del simulador espacial completo.

## 9. Verificación de campos espaciales

- El núcleo espacial está normalizado.
- La densidad integra aproximadamente al número de agentes dentro del dominio.
- El campo de flujo usa las velocidades reales.
- La densidad alta con flujo bajo puede aparecer cuando los agentes están detenidos.
- La resolución de la malla y el ancho del núcleo se guardan como metadatos.
- Los resultados no cambian cualitativamente por pequeños cambios razonables de resolución.

## 10. Reproducibilidad y ensambles

- Misma versión, configuración y semilla: misma ejecución dentro de tolerancia.
- Semillas distintas: realizaciones independientes.
- Flujos RNG separados por subsistema.
- Baseline y tratamiento emparejados cuando se compare un efecto.
- Se guardan resultados individuales y agregados.
- No se infiere simetría del promedio de ensamble sin revisar cada realización y el orden \(m\).

## 11. Validación empírica por componente

Fuentes metodológicas iniciales:
- IDM y estados de tráfico: Treiber, Hennecke & Helbing (2000), DOI 10.1103/PhysRevE.62.1805.
- Fuerza social peatonal: Helbing & Molnár (1995), DOI 10.1103/PhysRevE.51.4282.
- Aceptación de brechas: revisión y metaanálisis, Journal of Transport & Health (2021), DOI 10.1016/j.jth.2021.101108.
- Elección discreta/logit: McFadden (1974), Conditional Logit Analysis of Qualitative Choice Behavior.
- Cola M/M/1: proceso de llegadas Poisson y servicio exponencial; la validez de estacionariedad requiere condiciones de estabilidad.

Antes de afirmar validez empírica:
1. seleccionar datos compatibles;
2. documentar sitio, período y condiciones;
3. separar calibración y evaluación;
4. cuantificar error e incertidumbre;
5. informar parámetros calibrados y transferibilidad.

Sin datos adecuados, el resultado se presenta como exploratorio.

## 12. Validación estadística de conclusiones

Para cada comparación:
- declarar métrica y ventana;
- usar ensambles;
- reportar intervalos y tamaños de efecto;
- comprobar sensibilidad a semillas y condiciones iniciales;
- usar intervalos simultáneos para afirmaciones conjuntas sobre cuatro comercios;
- fijar márgenes de equivalencia antes de afirmar equivalencia;
- corregir comparaciones múltiples cuando corresponda.

## 13. Criterios de liberación

No liberar una versión si:
- el experimento central no corre desde la interfaz;
- controles no llegan al motor;
- las gráficas usan datos ficticios;
- no se guardan configuraciones/semillas;
- hay errores críticos;
- se confunden indicadores de conflicto con riesgo real;
- se denomina validado un componente no contrastado;
- las ecuaciones implementadas difieren de la especificación.
