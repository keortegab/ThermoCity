# ThermoCity — Formulación matemática y computacional

**Versión:** 0.2  
**Propósito:** fijar el modelo del MVP con consistencia dimensional y reglas computables.  
**Convención:** magnitudes físicas en SI; parámetros económicos en unidades monetarias normalizadas.

---

## 1. Naturaleza del sistema

ThermoCity es un sistema estocástico, espacial, abierto y conducido fuera del equilibrio. Tiene:
- entradas y salidas de agentes;
- interacciones vehiculares y peatonales;
- decisiones probabilísticas;
- colas y servicio comercial;
- variables económicas que evolucionan lentamente.

No se denominará «ensamble gran canónico» en sentido termodinámico. Las fronteras abiertas describen un proceso de inmigración y salida de agentes, pero no implican equilibrio con un reservorio. Se hablará de **sistema abierto de agentes**.

La tasa de llegada peatonal se denota \(\lambda_p\), no potencial químico \(\mu\). Un potencial químico termodinámico solo podría introducirse mediante una relación estadística explícita que aquí no se necesita.

## 2. Geometría, grafo de movilidad y agentes

El dominio es una intersección cartesiana con cuatro aproximaciones \(N,S,E,W\). Hay cuatro comercios \(j\in\{NW,NE,SE,SW\}\).

La geometría se representa mediante:
- regiones de calzada y carriles dirigidos;
- regiones de andén;
- segmentos de cruce señalizado;
- segmentos de cruce no señalizado;
- zonas de espera y zonas comerciales;
- portales de entrada y salida.

La red peatonal se representa como un grafo embebido en el plano. Hay cuatro portales externos, uno por cuadrante/sector de andén; cuatro cruces señalizados en el perímetro de la intersección; y cuatro enlaces no señalizados de deseo, uno por aproximación, ubicados a mitad de cada brazo. Cada ruta factible \(r\) es una secuencia de segmentos de andén y enlaces de cruce. La animación y el cálculo usan la misma geometría. Los cruces no señalizados conectan las dos aceras opuestas de la misma aproximación y atraviesan ambos carriles; por tanto, su brecha debe ser común a los dos sentidos de circulación.

Cada agente conserva identificador, tipo, posición, velocidad, estado, origen, destino, ruta y marcas temporales relevantes.

## 3. Procesos de llegada y fronteras abiertas

Para cada aproximación vehicular \(r\), las llegadas siguen inicialmente un proceso de Poisson homogéneo:

\[
N_{v,r}(t+\Delta t)-N_{v,r}(t)
\sim \operatorname{Poisson}(\lambda_{v,r}\Delta t).
\]

Para cada portal peatonal \(i\):

\[
N_{p,i}(t+\Delta t)-N_{p,i}(t)
\sim \operatorname{Poisson}(\lambda_{p,i}\Delta t).
\]

Las tasas \(\lambda\) tienen unidades de agentes/s. Los procesos se podrán sustituir por llegadas empíricas o no homogéneas en extensiones futuras.

Los agentes que cruzan una frontera de salida se eliminan y registran. En todo instante debe cumplirse:

\[
N_{\rm presente}(t)=N_{\rm inicial}+N_{\rm entrada}(0,t)-N_{\rm salida}(0,t).
\]

No hay rebote en los límites exteriores.

## 4. Dinámica vehicular: Intelligent Driver Model

Se implementa IDM longitudinal por carril, sin cambios de carril ni giros en el MVP. Para vehículo \(n\):

\[
\dot x_n=v_n,
\]

\[
\dot v_n=a_n\left[
1-\left(\frac{v_n}{v_n^0}\right)^\delta
-\left(\frac{s_n^*}{s_n}\right)^2
\right],
\]

\[
s_n^*=s_0+\max\left(
0,\,
v_nT+\frac{v_n\Delta v_n}{2\sqrt{a_nb}}
\right).
\]

Aquí:
- \(v_n^0\): velocidad deseada (m/s);
- \(a_n\): aceleración máxima confortable (m/s²);
- \(b\): desaceleración confortable (m/s²);
- \(T\): tiempo de avance (s);
- \(s_0\): distancia mínima (m);
- \(\delta\): exponente adimensional;
- \(s_n\): distancia neta al líder (m);
- \(\Delta v_n=v_n-v_{\rm líder}\).

Un semáforo rojo o una fase de despeje se representa mediante una línea de detención como líder virtual estacionario. La implementación debe limitar la integración para evitar atravesar la línea de detención o colisionar por un paso temporal excesivo.

Las cuatro corrientes vehiculares opuestas se agrupan en dos fases: norte-sur y este-oeste. No se modelan giros vehiculares en el MVP.

## 5. Dinámica peatonal: fuerza social simplificada

La trayectoria deseada se construye mediante waypoints sobre el grafo peatonal. Para peatón \(i\):

\[
\dot{\mathbf x}_i=\mathbf v_i,
\]

\[
\dot{\mathbf v}_i=
\frac{v_i^0\mathbf e_i-\mathbf v_i}{\tau_i}
+\sum_{j\ne i}\mathbf f_{ij}
+\sum_B\mathbf f_{iB}.
\]

Donde:
- \(v_i^0\) es velocidad deseada (m/s);
- \(\mathbf e_i\) es dirección al siguiente waypoint;
- \(\tau_i\) es tiempo de relajación (s);
- \(\mathbf f_{ij}\) representa repulsión entre peatones;
- \(\mathbf f_{iB}\) representa repulsión de bordes/obstáculos.

Una forma inicial de repulsión entre peatones es:

\[
\mathbf f_{ij}
=A_{\rm soc}\exp\left(\frac{r_{ij}-d_{ij}}{B_{\rm soc}}\right)\mathbf n_{ij},
\]

con \(d_{ij}=\|\mathbf x_i-\mathbf x_j\|\), \(r_{ij}\) suma de radios personales, \(\mathbf n_{ij}\) dirección de separación, \(A_{\rm soc}\) en m/s² y \(B_{\rm soc}\) en m. Se usa una forma análoga para bordes, o bien una restricción geométrica dura.

Estas fuerzas son términos fenomenológicos de aceleración, no fuerzas mecánicas newtonianas medidas. Se limitará la aceleración y la velocidad para mantener estabilidad numérica. Los parámetros son provisionales hasta calibración.

Los peatones no pueden abandonar el grafo ni cruzar una barrera por efecto de una fuerza. Las restricciones geométricas y semafóricas prevalecen sobre el integrador.

## 6. Semáforos y control de conflicto

El MVP usa un controlador fijo, protegido y deliberadamente simplificado. Un ciclo de referencia de 90 s contiene:

| Etapa | Duración |
|---|---:|
| Vehículos norte-sur | 30 s |
| Despeje todo-rojo | 3 s |
| Vehículos este-oeste | 30 s |
| Despeje todo-rojo | 3 s |
| Peatones: cuatro cruces habilitados | 18 s |
| Despeje peatonal todo-rojo | 6 s |
| **Total** | **90 s** |

Los cuatro conjuntos de señalización de esquina muestran la indicación correspondiente. Durante la fase peatonal, los vehículos permanecen detenidos. Durante las fases vehiculares, los peatones no inician un cruce señalizado. El modelo no incluye giros vehiculares, por lo que no hay conflictos de giro en el MVP.

Los tiempos son valores ilustrativos. La secuencia es una abstracción para estudiar accesibilidad y espera, no un diseño de señalización apto para construcción.

## 7. Cruce no señalizado y aceptación de brechas

Para un cruce no señalizado se evalúa el intervalo temporal disponible \(g\) en la zona de conflicto. En una calzada de dos sentidos, la brecha debe ser compatible con los vehículos que se aproximan por ambos carriles; no basta con comprobar un solo sentido.

El tiempo de ocupación peatonal se estima como:

\[
T_{\rm cross,i}=\frac{L_{\rm cross}}{v_i^0}+t_{\rm clear},
\]

donde \(L_{\rm cross}\) es la distancia efectiva de cruce y \(t_{\rm clear}=0.5\,\mathrm{s}\) es el margen de despeje inicial.

La brecha crítica individual es:

\[
g_{c,i}=T_{\rm cross,i}+h_i,
\]

donde \(h_i\) es un margen individual adicional.

La probabilidad de aceptar una brecha factible se modela mediante:

\[
P_{\rm acc}(g\mid i)=
\frac{1}{1+\exp[-(g-g_{c,i})/\sigma_g]},
\]

con \(\sigma_g\) en segundos. La variable \(h_i\) puede muestrearse de una distribución truncada común a todos los agentes; su media y dispersión son parámetros configurables.

El motor predice para cada vehículo el intervalo durante el cual ocupará la franja de conflicto. Se toma la unión temporal de esos intervalos en todos los carriles atravesados; sus complementos son las brechas comunes disponibles. Un peatón solo puede iniciar el cruce si \(g\ge T_{\rm cross,i}+t_{\rm safe}\). Dentro del conjunto factible, la probabilidad logística anterior modela la decisión individual. Así se evita que una realización numérica permita iniciar un cruce físicamente imposible bajo la envolvente cinemática prevista.

El motor calcula \(g\) a partir de los tiempos de llegada previstos de vehículos a la zona de conflicto en todos los carriles relevantes. Debe registrar:
- brechas ofrecidas;
- brechas aceptadas/rechazadas;
- espera;
- tiempo de cruce;
- conflictos temporales (por ejemplo, TTC/PET simplificados).

Los indicadores TTC/PET serán **proxies de conflicto**, no probabilidades de accidente ni certificación de seguridad. La decisión de cruce debe estar separada de la elección de comercio.

## 8. Elección de comercio y ruta: modelo de utilidad aleatoria

La formulación inicial combina atractivo comercial y costo de desplazamiento. Se conserva esa idea, pero el costo se calcula a partir de rutas físicamente factibles.

Sea \(w_j=W_j/W_{\rm ref}>0\) el tamaño normalizado del comercio. Su atractivo es \(A_j=w_j\).

Para cada origen \(i\), comercio \(j\) y ruta factible \(r\), se estima el costo temporal:

\[
C_{ijr}=
T^{\rm walk}_{ijr}
+E[T^{\rm signal}_{ijr}]
+E[T^{\rm gap}_{ijr}]
+E[T^{\rm queue}_{j}].
\]

Todos los términos se miden en segundos. El costo incluye caminar, esperar señal, esperar una brecha aceptable y esperar en el comercio. El costo por riesgo no se mezcla en esta primera versión porque necesitaría una calibración y una conversión de utilidad independientes.

Para evitar que un comercio sea favorecido artificialmente por tener más rutas enumeradas, se define el costo inclusivo normalizado:

\[
C^*_{ij}=
-\frac{1}{\beta}
\ln\left[
\frac{1}{|\mathcal R_{ij}|}
\sum_{r\in\mathcal R_{ij}}
e^{-\beta C_{ijr}}
\right].
\]

La elección de destino es:

\[
P(j\mid i)=
\frac{w_j^a e^{-\beta C^*_{ij}}}
{\sum_{k\in\mathcal J_i}w_k^a e^{-\beta C^*_{ik}}},
\]

donde \(\mathcal J_i\) contiene los comercios accesibles desde \(i\) que están operativos y no tienen la cola llena en el instante de decisión. Si un local se llena después de que el peatón ya eligió destino, el cliente se registra como demanda perdida al llegar.

Una vez elegido \(j\), la ruta se elige condicionalmente:

\[
P(r\mid i,j)=
\frac{e^{-\beta C_{ijr}}}
{\sum_{s\in\mathcal R_{ij}}e^{-\beta C_{ijs}}}.
\]

Por tanto \(P(j,r\mid i)=P(j\mid i)P(r\mid i,j)\).

Interpretación:
- \(a\ge0\): sensibilidad al atractivo;
- \(\beta\ge0\): sensibilidad al tiempo generalizado;
- \(\beta\) tiene unidades s\(^{-1}\), porque \(C\) está en segundos;
- \(1/\beta\) es una escala de dispersión de elección, **no una temperatura termodinámica**.

Los comercios con \(w_j\) próximo a cero pierden atractivo. Se define un umbral operacional provisional \(w_{\rm close}=0.10\): cuando \(w_j\le w_{\rm close}\), el local pasa a estado cerrado, se retira del conjunto de elección y no se reabre en el MVP. El umbral representa una hipótesis de viabilidad mínima, no una ley física. Al cruzarlo, se registra un evento de cierre, se fija el estado del local como cerrado y se detiene su evolución económica en el MVP; no existe reapertura endógena. Si no hay alternativas abiertas, el peatón toma una opción exterior/no compra y sale por una ruta definida.

Si \(\beta=0\), se usa el límite continuo \(C^*_{ij}=|\mathcal R_{ij}|^{-1}\sum_r C_{ijr}\). La elección se realiza al ingresar o al alcanzar el punto de decisión. El destino queda fijado en el MVP; el reencaminamiento dinámico queda para una extensión.

## 9. Demanda, colas y servicio comercial

Deben distinguirse cuatro conteos:
1. elección de destino;
2. llegada física al comercio;
3. entrada a la cola;
4. compra completada.

Solo una compra completada cuenta como venta.

Cada comercio se modela como una cola finita de un servidor, con servicio exponencial y capacidad total \(K_j(w_j)=\max(1,\lceil K_0w_j\rceil)\), incluyendo al cliente en servicio. La tasa de servicio efectiva es \(\mu_j(w_j)=\mu_0w_j\) (clientes/s). Es una abstracción de capacidad comercial efectiva: una superficie mayor permite procesar clientes a mayor tasa.

La notación \(M/M/1/K\) es una aproximación de referencia, pero en el simulador las llegadas a cada comercio son endógenas y dependen de la elección de ruta/destino; por ello no se debe aplicar automáticamente la distribución estacionaria cerrada de una cola M/M/1/K. La simulación procesa los eventos de llegada, servicio y bloqueo explícitamente.

La tasa de servicio aumenta linealmente con la superficie normalizada como hipótesis de capacidad efectiva. Si el sistema está lleno, el cliente no entra y se registra como demanda perdida. Se mide el tiempo de espera observado, no se sustituye por una fórmula estacionaria cuando el sistema no está estacionario.

La tasa de compras completadas durante el bloque económico \(k\) es:

\[
Q_j^{(k)}=
\frac{N^{\rm served}_{j,k}}{\Delta T_e}
\quad [\text{clientes/s}].
\]

La tasa de llegadas, la tasa de servicio, la ocupación de cola y la demanda perdida se registran por separado. Si hay \(n_j\) clientes en el sistema, la aproximación de costo de tienda para una nueva elección puede usar \(E[T_{\rm shop,j}]\approx(n_j+1)/\mu_j\), siempre que haya capacidad disponible; es una estimación instantánea de tiempo de finalización bajo servicio exponencial, no una fórmula estacionaria.

La aproximación \(M/M/1/K\) supone llegadas Poisson y servicios exponenciales. Si los datos o las pruebas rechazan estas hipótesis, el proceso de servicio deberá sustituirse por una distribución empírica; la arquitectura debe permitirlo.

## 10. Productividad, ingresos y beneficio

La superficie física es \(W_j=W_{\rm ref}w_j\), con \(W_{\rm ref}=100\,\mathrm{m^2}\).

Productividad por unidad de superficie:

\[
\Pi_j(t)=\frac{Q_j(t)}{W_{\rm ref}w_j(t)}
\quad [\text{clientes}\,\mathrm{s}^{-1}\mathrm{m}^{-2}].
\]

Ingreso bruto:

\[
R_j(t)=p_jQ_j(t)
\quad [\text{créditos/s}],
\]

donde \(p_j\) es ingreso medio por compra [créditos/cliente].

Costo operativo:

\[
C_j^{\rm op}(t)=c_{0,j}+c_{1,j}w_j(t)
\quad [\text{créditos/s}].
\]

Beneficio neto:

\[
\mathcal P_j(t)=R_j(t)-C_j^{\rm op}(t)
\quad [\text{créditos/s}].
\]

No se debe confundir:
- más clientes con mayor productividad;
- mayor productividad con mayor beneficio;
- crecimiento de superficie con mejora de productividad.

## 11. Evolución económica lenta

Se utiliza \(w_j=W_j/W_{\rm ref}\), adimensional. La ecuación de evolución es:

\[
\frac{dw_j}{dt}
=
\epsilon w_j\frac{\mathcal P_j}{\mathcal P_{\rm ref}},
\]

donde:
- \(\epsilon\) tiene unidades s\(^{-1}\);
- \(\mathcal P_{\rm ref}\) tiene unidades créditos/s;
- el término entre corchetes es adimensional.

Si el beneficio es positivo, la superficie crece; si es negativo, se contrae. La forma multiplicativa conserva \(w_j>0\) en tiempo continuo.

Durante cada bloque económico se aproxima el beneficio por su promedio y se usa la actualización positiva:

\[
w_j^{k+1}
=
w_j^k
\exp\left(
\epsilon\Delta T_e
\frac{\overline{\mathcal P}_j^k}{\mathcal P_{\rm ref}}
\right).
\]

Esto evita tamaños negativos y reduce el acoplamiento directo del ruido microscópico con la economía.

La ecuación original \(\dot W_j=\epsilon(D_j-KW_j)W_j\) se recupera como una forma particular si \(D_j\) y \(KW_j\) se reinterpretan como contribuciones de crecimiento con unidades s\(^{-1}\). En el MVP se prefiere la formulación de beneficio porque distingue explícitamente ingresos, costos y unidades.

## 12. Resultado analítico de referencia: estabilidad de la simetría

Se considera un límite reducido para entender cuándo puede romperse la simetría. Supuestos:
- cuatro comercios idénticos;
- costos de acceso idénticos;
- todos los clientes completan una compra;
- tasa total de compras \(\Lambda\) constante;
- sin colas ni capacidad limitante;
- atractivo \(A_j=w_j\);
- beneficio \(\mathcal P_j=pQ_j-c_0-c_1w_j\), con \(p,c_0,c_1>0\).

La elección produce:

\[
Q_j=\Lambda\frac{w_j^a}{\sum_{k=1}^{4}w_k^a}.
\]

El estado simétrico \(w_j=w^*\) tiene:

\[
Q^*=\frac{\Lambda}{4},
\qquad
w^*=\frac{p\Lambda/4-c_0}{c_1}.
\]

Existe un equilibrio interior positivo si \(p\Lambda/4>c_0\).

Linealizando la dinámica económica alrededor de este estado, aparecen:
- un modo simétrico (los cuatro tamaños cambian juntos), con autovalor

\[
\lambda_{\rm sym}=
-\frac{\epsilon w^*c_1}{\mathcal P_{\rm ref}}<0;
\]

- tres modos transversales de ruptura de simetría (redistribuyen tamaño entre comercios manteniendo la perturbación total nula), con autovalor degenerado

\[
\lambda_{\rm asym}=
\frac{\epsilon}{\mathcal P_{\rm ref}}
\left[
\frac{p\Lambda}{4}(a-1)+c_0
\right].
\]

La simetría es linealmente estable frente a perturbaciones transversales si:

\[
a< a_c=1-\frac{4c_0}{p\Lambda}.
\]

En el caso especial \(c_0=0\), el umbral se reduce a \(a_c=1\). Por tanto, \(a=1\) **no es un umbral universal**: depende de la estructura de costos y de los supuestos del modelo reducido.

Este resultado es una referencia analítica, no una predicción directa del sistema espacial completo. Con accesibilidad desigual, colas, semáforos, heterogeneidad y demanda dependiente del tráfico, la estabilidad debe estudiarse mediante el Jacobiano del sistema reducido apropiado o mediante ensambles del simulador.

## 13. Densidad y campos de flujo

Para una especie \(\alpha\) (vehículos o peatones), se define una densidad espacial suavizada:

\[
\rho_\alpha(\mathbf x,t)=
\sum_{n\in\alpha}K_h(\mathbf x-\mathbf x_n(t)),
\]

y un campo de flujo:

\[
\mathbf J_\alpha(\mathbf x,t)=
\sum_{n\in\alpha}
\mathbf v_n(t)K_h(\mathbf x-\mathbf x_n(t)).
\]

\(K_h\) es un núcleo espacial normalizado con integral unitaria y ancho \(h\). Entonces:
- \(\rho_\alpha\): agentes/m²;
- \(\mathbf J_\alpha\): agentes/(m·s).

Para tráfico se reportará además la densidad convencional por carril (veh/m/carril) y el flujo por sección (veh/s/carril). El mapa areal no sustituye esas magnitudes de ingeniería de tránsito.

El balance continuo esperado es:

\[
\frac{\partial\rho_\alpha}{\partial t}
+\nabla\cdot\mathbf J_\alpha
=s_\alpha,
\]

donde \(s_\alpha\) contiene fuentes/sumideros en fronteras y eventos de creación/eliminación. Se usará como diagnóstico aproximado, no como ecuación cerrada del motor basado en agentes.

## 14. Indicadores de distribución comercial

Sea \(Q_j\) la tasa de compras completadas y:

\[
p_j=\frac{Q_j}{\sum_kQ_k}
\]

cuando el total sea positivo.

Entropía de Shannon normalizada:

\[
S_{\rm norm}=
-\frac{1}{\ln4}\sum_{j=1}^{4}p_j\ln p_j.
\]

Índice de concentración de Herfindahl:

\[
H=\sum_{j=1}^{4}p_j^2.
\]

Orden de ruptura de simetría:

\[
m=
\sqrt{\frac{4}{3}\sum_{j=1}^{4}
\left(p_j-\frac14\right)^2}.
\]

Los tres indicadores son complementarios:
- \(S_{\rm norm}=1\) y \(m=0\): reparto igual;
- \(S_{\rm norm}\) bajo y \(m\) alto: concentración;
- \(H\) aumenta con la concentración.

Si no hay compras, \(p_j\), entropía y concentración se reportan como no definidos, no como cero.

## 15. Ensambles, simetría espontánea y comparación

Cada realización \(m\) usa semillas registradas. Para comparar baseline y tratamiento, se utilizarán números aleatorios comunes por proceso (llegadas, perfiles, elecciones y brechas) cuando sea posible, manteniendo flujos RNG separados para que los cambios de eventos no desfasen todas las secuencias.

Para un observable \(X\):

\[
\bar X(t)=\frac1M\sum_{m=1}^{M}X^{(m)}(t),
\qquad
s_X(t)=
\sqrt{\frac{1}{M-1}\sum_m(X^{(m)}-\bar X)^2}.
\]

**Advertencia de simetría:** si cada realización elige aleatoriamente un comercio dominante, el promedio de ensamble puede seguir siendo simétrico aunque cada realización rompa la simetría. Por ello se deben guardar:
- \(m^{(m)}(t)\) por realización;
- distribución de \(m\);
- identidad del comercio ganador por realización;
- frecuencia con que cada esquina resulta dominante;
- distribución de productividad y superficie finales.

No inferir ausencia de ruptura de simetría únicamente porque las cuatro curvas promedio coincidan.

## 16. Limitaciones y afirmaciones permitidas

- El modelo de movimiento es una aproximación mecanística, no una reproducción exacta de conducta humana.
- TTC/PET son indicadores de conflicto, no tasas de siniestro.
- Los parámetros iniciales son provisionales hasta calibración.
- Los cuatro comercios constituyen un sistema finito; hablar de régimen o inestabilidad es más preciso que afirmar una transición de fase termodinámica.
- La analogía de Boltzmann representa elección probabilística; \(\beta\) no es temperatura física.
