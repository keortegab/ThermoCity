# ThermoCity — Registro de decisiones de modelado

**Versión:** 0.2  
**Función:** evitar que el agente de programación tenga que inventar decisiones científicas.

---

## 1. Decisiones cerradas para el MVP

| Tema | Decisión | Razón |
|---|---|---|
| Naturaleza del sistema | Sistema abierto estocástico fuera del equilibrio | Las entradas/salidas y el forzamiento no implican equilibrio gran canónico |
| Tasa peatonal | \(\lambda_p\), no potencial químico \(\mu\) | Parámetro operativo con unidad peatones/s |
| Vehículos | IDM longitudinal | Modelo microscópico interpretable y con parámetros calibrables |
| Peatones | Fuerza social simplificada sobre grafo de rutas | Incluye velocidad deseada, repulsión interpersonal y obstáculos |
| Señales | Dos fases vehiculares y una fase peatonal protegida | Reduce conflictos y hace explícita la lógica del MVP |
| Cruce no señalizado | Aceptación probabilística de brechas | Representa heterogeneidad de decisión |
| Elección comercial | Logit/Boltzmann con costo temporal de ruta | Mantiene la formulación estadística inicial con costos computables |
| Costo de tráfico | Tiempo de viaje/espera local de la ruta | Evita usar una densidad global como sustituto de todas las condiciones |
| Servicio comercial | Cola M/M/1/K con tasa \(\mu_j=\mu_0w_j\) | Introduce capacidad y demanda perdida con estructura simple |
| Variable comercial | Superficie normalizada \(w_j=W_j/W_{\rm ref}\) | Permite definir productividad física por m² |
| Evolución | Crecimiento multiplicativo proporcional al beneficio neto | Consistencia dimensional y signo económico interpretable |
| Flujo espacial | Densidad y campo vectorial por núcleo | Separa acumulación de transporte efectivo |
| Estadística | Ensambles con semillas y comparación pareada | Distingue tendencia de fluctuación |
| Simetría | Orden por realización y frecuencia de ganadores | Evita ocultar ruptura espontánea en el promedio del ensamble |

## 2. Decisiones que no deben revertirse sin autorización

- No sustituir IDM por velocidad constante independiente.
- No hacer que los semáforos sean solo elementos visuales.
- No permitir que el peatón cruce una señal roja por una decisión de utilidad.
- No identificar \(D_j\) simultáneamente como clientes, ingresos y beneficio.
- No llamar temperatura física a \(1/\beta\).
- No llamar entropía termodinámica a la entropía de participaciones comerciales.
- No afirmar transición de fase termodinámica en un sistema de cuatro comercios.
- No inferir coexistencia de una media de ensamble simétrica.
- No interpretar TTC/PET como probabilidad de accidente.
- No usar valores provisionales como si fueran mediciones reales.

## 3. Parámetros provisionales

Los valores del baseline se consideran inicializadores de exploración. Se pueden modificar tras pruebas de estabilidad numérica o calibración, pero cada cambio debe quedar registrado.

El agente no debe optimizarlos silenciosamente para producir un resultado deseado.

## 4. Extensiones fuera del MVP

- cambios de carril y giros vehiculares;
- señales actuadas o adaptativas;
- múltiples intersecciones;
- datos reales de Bogotá u otra ciudad;
- calibración multiobjetivo;
- modelos de elección con memoria y aprendizaje;
- heterogeneidad socioeconómica;
- competencia comercial con interacciones directas adicionales;
- análisis de bifurcaciones y continuación numérica;
- escalamiento del número de comercios para estudiar límites de tamaño.

## 5. Regla de cambio

Toda propuesta de cambio debe incluir:
1. decisión actual;
2. problema detectado;
3. alternativa propuesta;
4. consecuencia matemática;
5. consecuencia computacional;
6. pruebas que deben actualizarse.

El cambio debe aprobarse antes de alterar el comportamiento del modelo.
