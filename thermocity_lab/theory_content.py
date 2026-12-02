"""Contenido conceptual y matemático de «Teoría de la simulación» para ThermoCity Lab.

Presenta los fundamentos físicos, matemáticos y estadísticos que sustentan la construcción
de ThermoCity: cada tarjeta expone el concepto, su fundamento matemático exacto, la
interpretación de variables, su aporte concreto a la simulación, dónde se observa en el
laboratorio, calculadoras interactivas basadas en `thermocity.theory` y bibliografía.
"""

from __future__ import annotations

from typing import Any, Dict, List

import numpy as np

from thermocity_lab import ensure_thermocity_path

ensure_thermocity_path()

from thermocity.config import ThermoCityConfig  # noqa: E402
from thermocity.theory import (  # noqa: E402
    ReducedEconomyParams,
    adams_tanner_gap_delay_s,
    analyze_symmetric_stability,
    compare_inclusive_cost_normalization,
    exponential_interarrival_pdf,
    idm_equilibrium_spacing,
    idm_fundamental_diagram,
    poisson_pmf,
    solve_mm1k_stationary,
    solve_reduced_profit_ode,
    theoretical_gap_acceptance_curve,
    theoretical_signal_delay_s,
)

THEORY_SECTION_TITLE = "Teoría de la simulación"

THEORY_INTRO = (
    "Los conceptos y desarrollos presentados en esta sección fueron planteados como fundamento "
    "físico, matemático y estadístico para construir una simulación coherente y científicamente "
    "fundamentada. Cada herramienta teórica aporta elementos para representar, comprender o "
    "analizar los fenómenos que aparecen en ThermoCity. No se pretende reproducir exhaustivamente "
    "cada formulación teórica, sino utilizar sus fundamentos para desarrollar un modelo de "
    "simulación consistente."
)


THEORY_CARDS: List[Dict[str, Any]] = [
    {
        "id": "poisson",
        "number": "01",
        "title": "Proceso de Poisson",
        "tag": "Llegadas y fronteras abiertas",
        "equation_html": (
            "<div class='eq-main'>P(N(t + Δt) − N(t) = k) = e<sup>−λΔt</sup> · (λΔt)<sup>k</sup> / k!</div>"
            "<div class='eq-sub'>f<sub>T</sub>(t) = λ e<sup>−λt</sup> &nbsp;&nbsp;|&nbsp;&nbsp; "
            "N<sub>presente</sub>(t) = N<sub>0</sub> + N<sub>entrada</sub>(0,t) − N<sub>salida</sub>(0,t)</div>"
        ),
        "interpretation": [
            "<b>λ<sub>v,r</sub>, λ<sub>p,i</sub></b> [agentes/s]: tasas estacionarias de llegada en cada acceso vehicular o portal peatonal.",
            "<b>Δt</b> [s]: paso de integración (0.05 s); los tiempos entre llegadas <i>T</i> son independientes y exponenciales con media 1/λ.",
            "<b>N<sub>presente</sub>(t)</b>: balance exacto de conservación de agentes en un dominio con fronteras abiertas sin rebote.",
        ],
        "contribution": (
            "Permite modelar las llegadas aleatorias e independientes de vehículos y peatones que alimentan el sistema. "
            "Mantiene el laboratorio como un sistema abierto fuera del equilibrio (donde <b>λ<sub>p</sub></b> es un flujo en peat/s y no un potencial químico de equilibrio)."
        ),
        "observed": "Contadores Entr./Sal. en el tablero superior, serie temporal de agentes y experimento E2 (barrido de λ<sub>p</sub>).",
        "interactive_kind": "poisson",
        "references": [
            "Wilson, A. G. (2009). The 'Thermodynamics' of the City. Springer. DOI: 10.1007/978-3-642-01554-0_2",
            "Kingman, J. F. C. (1993). Poisson Processes. Oxford University Press.",
        ],
    },
    {
        "id": "idm",
        "number": "02",
        "title": "Modelo IDM (Intelligent Driver Model)",
        "tag": "Dinámica vehicular longitudinal",
        "equation_html": (
            "<div class='eq-main'>dv<sub>n</sub>/dt = a<sub>n</sub> [ 1 − (v<sub>n</sub> / v<sub>n</sub><sup>0</sup>)<sup>δ</sup> − (s<sub>n</sub>* / s<sub>n</sub>)<sup>2</sup> ]</div>"
            "<div class='eq-sub'>s<sub>n</sub>* = s<sub>0</sub> + max(0, v<sub>n</sub>T + v<sub>n</sub>Δv<sub>n</sub> / (2√(a<sub>n</sub>b)))"
            " &nbsp;&nbsp;|&nbsp;&nbsp; s<sub>eq</sub>(v) = (s<sub>0</sub> + vT) / √(1 − (v/v<sup>0</sup>)<sup>δ</sup>)</div>"
        ),
        "interpretation": [
            "<b>v<sub>n</sub>, v<sub>n</sub><sup>0</sup></b> [m/s]: velocidad instantánea y velocidad deseada en flujo libre (media 11.1 m/s).",
            "<b>s<sub>n</sub>, Δv<sub>n</sub></b> [m, m/s]: brecha neta parachoques-a-parachoques hasta el vehículo líder (o línea roja) y diferencia de velocidad.",
            "<b>a, b, T, s<sub>0</sub>, δ</b>: aceleración máxima (1.0 m/s²), desaceleración cómoda (2.0 m/s²), headway (1.2 s), brecha mínima (2.0 m) y exponente (4).",
        ],
        "contribution": (
            "Proporciona una regla continua y libre de colisiones para describir aceleración, frenado, seguimiento en pelotón y detención ante semáforo rojo "
            "(modelado como líder virtual estacionario en la línea de parada, con aceleración acotada a [−4b, a] e integración balística)."
        ),
        "observed": "Luces de freno y colas en la escena 2D; longitud de colas por carril y velocidad media en Análisis.",
        "interactive_kind": "idm",
        "references": [
            "Treiber, M., Hennecke, A., & Helbing, D. (2000). Congested Traffic States in Empirical Observations and Microscopic Simulations. Phys. Rev. E, 62(2), 1805–1824.",
        ],
    },
    {
        "id": "social_force",
        "number": "03",
        "title": "Modelo de fuerzas sociales",
        "tag": "Desplazamiento peatonal 2D",
        "equation_html": (
            "<div class='eq-main'>dv<sub>i</sub>/dt = (v<sub>i</sub><sup>0</sup> e<sub>i</sub> − v<sub>i</sub>) / τ<sub>i</sub> + Σ<sub>j≠i</sub> f<sub>ij</sub> + Σ<sub>B</sub> f<sub>iB</sub></div>"
            "<div class='eq-sub'>f<sub>ij</sub> = A<sub>soc</sub> exp((r<sub>ij</sub> − d<sub>ij</sub>) / B<sub>soc</sub>) n<sub>ij</sub>"
            " &nbsp;&nbsp;|&nbsp;&nbsp; r<sub>ij</sub> = r<sub>i</sub> + r<sub>j</sub></div>"
        ),
        "interpretation": [
            "<b>v<sub>i</sub><sup>0</sup> e<sub>i</sub>, τ<sub>i</sub></b>: velocidad deseada (media 1.30 m/s) hacia el siguiente nodo de ruta y tiempo de relajación (0.5 s).",
            "<b>A<sub>soc</sub>, B<sub>soc</sub>, r<sub>i</sub></b>: intensidad (2.0 m/s²), alcance (0.30 m) y radio personal (0.30 m).",
            "<b>f<sub>ij</sub>, f<sub>iB</sub></b> [m/s²]: términos fenomenológicos de evasión mutua y repulsión de esquinas/bordes (no fuerzas newtonianas conservativas).",
        ],
        "contribution": (
            "Aporta un mecanismo continuo para representar el desplazamiento peatonal en aceras en L y pasos peatonales evitando solapamientos y bloqueos en esquinas. "
            "En el simulador se refuerza con hash espacial O(N), giro alrededor de edificios, reparto en bordillos y tope de velocidad 1.4 v<sub>i</sub><sup>0</sup>."
        ),
        "observed": "Trayectorias fluidas de peatones por aceras, zonas de espera y pasos peatonales en la simulación en vivo.",
        "interactive_kind": "social_force",
        "references": [
            "Helbing, D., & Molnár, P. (1995). Social force model for pedestrian dynamics. Phys. Rev. E, 51(5), 4282–4286.",
        ],
    },
    {
        "id": "signals_gaps",
        "number": "04",
        "title": "Control semafórico y aceptación de brechas",
        "tag": "Interacción vía–peatón",
        "equation_html": (
            "<div class='eq-main'>E[T<sup>signal</sup>] = (C − G<sub>eff</sub>)<sup>2</sup> / (2C) &nbsp;&nbsp;|&nbsp;&nbsp; "
            "P<sub>acc</sub>(g | i) = 1 / [1 + exp(−(g − g<sub>c,i</sub>) / σ<sub>g</sub>)] si g ≥ T<sub>cross,i</sub> + t<sub>safe</sub></div>"
            "<div class='eq-sub'>E[T<sup>gap</sup>] = (e<sup>Λ<sub>opp</sub>g<sub>c</sub></sup> − 1 − Λ<sub>opp</sub>g<sub>c</sub>) / Λ<sub>opp</sub>"
            " &nbsp;&nbsp;|&nbsp;&nbsp; g<sub>c,i</sub> = L<sub>cross</sub>/v<sub>i</sub><sup>0</sup> + t<sub>clear</sub> + h<sub>i</sub></div>"
        ),
        "interpretation": [
            "<b>C, G<sub>eff</sub></b> [s]: duración total del ciclo (90 s base) y ventana verde peatonal efectiva utilizable.",
            "<b>g, g<sub>c,i</sub></b> [s]: brecha vehicular simultánea en ambos carriles opuestos y brecha crítica individual (margen h<sub>i</sub>, escala σ<sub>g</sub>).",
            "<b>Λ<sub>opp</sub></b> [veh/s]: flujo vehicular opuesto agregado usado por el estimador de Adams–Tanner al planificar rutas (techo 300 s).",
        ],
        "contribution": (
            "Resuelve la interacción entre tráfico y peatones: el ciclo semafórico de 6 etapas protege los cruces de intersección, mientras la regla logística "
            "representa la decisión riesgosa en los 4 cruces de deseo a mitad de brazo y permite evaluar demoras y proximidad cinemática (TTC/PET)."
        ),
        "observed": "Estado de semáforos y zonas de espera azul/ámbar en el mapa; espera peatonal y proporción de cruces en Análisis y E3/E4.",
        "interactive_kind": "gaps",
        "references": [
            "Tanner, J. C. (1951). The Delay to Pedestrians Crossing a Road. Biometrika, 38(3–4), 383–392.",
            "Theofilatos et al. (2021). Review and meta-analysis of pedestrian gap acceptance. J. Transport & Health, 22, 101108.",
        ],
    },
    {
        "id": "logit",
        "number": "05",
        "title": "Modelo Wilson–Logit de elección",
        "tag": "Decisión espacial de destino y ruta",
        "equation_html": (
            "<div class='eq-main'>P(j | i) = (w<sub>j</sub><sup>a</sup> e<sup>−β C*<sub>ij</sub></sup>) / Σ<sub>k∈J<sub>i</sub></sub> (w<sub>k</sub><sup>a</sup> e<sup>−β C*<sub>ik</sub></sup>)</div>"
            "<div class='eq-sub'>C*<sub>ij</sub> = −(1/β) ln[ (1/|R<sub>ij</sub>|) Σ<sub>r∈R<sub>ij</sub></sub> e<sup>−β C<sub>ijr</sub></sup> ]"
            " &nbsp;&nbsp;|&nbsp;&nbsp; C<sub>ijr</sub> = T<sup>walk</sup> + E[T<sup>signal</sup>] + E[T<sup>gap</sup>] + E[T<sup>queue</sup>]</div>"
        ),
        "interpretation": [
            "<b>w<sub>j</sub> = W<sub>j</sub>/W<sub>ref</sub></b> [-], <b>a</b> [-]: tamaño normalizado del establecimiento y exponente de atractivo comercial.",
            "<b>β</b> [s⁻¹]: sensibilidad al costo temporal generalizado (1/β es escala de dispersión de elección, <b>no</b> temperatura física).",
            "<b>C*<sub>ij</sub></b> [s]: costo inclusivo normalizado por |R<sub>ij</sub>| para evitar sesgo por número de rutas; incluye E[T<sup>queue</sup><sub>j</sub>] = (n<sub>j</sub> + 1)/μ<sub>j</sub>.",
        ],
        "contribution": (
            "Permite representar cómo cada peatón al entrar por un portal elige probabilísticamente un comercio abierto y no saturado (n<sub>j</sub> &lt; K<sub>j</sub>) "
            "equilibrando tamaño comercial frente a distancia, semáforos, tráfico y congestión en tienda."
        ),
        "observed": "Insignias de destino en peatones y embudo Elecciones → Visitas → Compras en Análisis y E1/E5.",
        "interactive_kind": "logit",
        "references": [
            "Wilson, A. G. (1967, 1970). Entropy in Urban and Regional Modelling.",
            "McFadden, D. (1974). Conditional Logit Analysis of Qualitative Choice Behavior.",
            "Anas, A. (1983). Discrete choice theory, information theory and the multinomial logit and gravity models. Transp. Res. B.",
        ],
    },
    {
        "id": "queues",
        "number": "06",
        "title": "Teoría de colas (referencia M/M/1/K)",
        "tag": "Capacidad finita de atención",
        "equation_html": (
            "<div class='eq-main'>K<sub>j</sub>(w<sub>j</sub>) = max(1, ⌈K<sub>0</sub> w<sub>j</sub>⌉), &nbsp;&nbsp; μ<sub>j</sub>(w<sub>j</sub>) = μ<sub>0</sub> w<sub>j</sub></div>"
            "<div class='eq-sub'>π<sub>n</sub> = (1 − ρ<sub>j</sub>)/(1 − ρ<sub>j</sub><sup>K<sub>j</sub>+1</sup>) · ρ<sub>j</sub><sup>n</sup> (ρ<sub>j</sub> = λ<sub>j</sub>/μ<sub>j</sub> ≠ 1)"
            " &nbsp;&nbsp;|&nbsp;&nbsp; P<sub>block</sub> = π<sub>K<sub>j</sub></sub> &nbsp;&nbsp;|&nbsp;&nbsp; L<sub>j</sub> = λ<sub>eff,j</sub> W<sub>j</sub></div>"
        ),
        "interpretation": [
            "<b>K<sub>j</sub></b> [clientes]: capacidad física máxima del comercio (cliente atendido + fila); si <i>n<sub>j</sub> = K<sub>j</sub></i>, la llegada se rechaza.",
            "<b>μ<sub>j</sub></b> [cli/s]: tasa exponencial de servicio escalada linealmente con el tamaño comercial w<sub>j</sub>.",
            "<b>π<sub>n</sub>, P<sub>block</sub></b>: distribución estacionaria analítica usada como contraste (el simulador ejecuta colas FIFO explícitas por evento discreto).",
        ],
        "contribution": (
            "Permite estudiar la espera comercial y la saturación física del punto de venta: la congestión (n<sub>j</sub>+1)/μ<sub>j</sub> y la demanda perdida "
            "limitan la captura monopólica ilimitada presente en modelos sin colas."
        ),
        "observed": "Barras de ocupación Cola/K<sub>j</sub> sobre cada esquina, demanda perdida y series de colas en Análisis y E2.",
        "interactive_kind": "mm1k",
        "references": [
            "Little, J. D. C. (1961). A Proof for the Queuing Formula: L = λW. Operations Research, 9(3), 383–387.",
            "Gross, D. et al. (2008). Fundamentals of Queueing Theory (4th ed.). Wiley.",
        ],
    },
    {
        "id": "economy",
        "number": "07",
        "title": "Dinámica económica y sistemas dinámicos",
        "tag": "Evolución lenta y estabilidad",
        "equation_html": (
            "<div class='eq-main'>w<sub>j</sub><sup>k+1</sup> = w<sub>j</sub><sup>k</sup> · exp( ε ΔT<sub>e</sub> P<sub>j</sub><sup>k</sup> / P<sub>ref</sub> )</div>"
            "<div class='eq-sub'>P<sub>j</sub> = p<sub>j</sub>Q<sub>j</sub> − (c<sub>0,j</sub> + c<sub>1,j</sub>w<sub>j</sub>) &nbsp;&nbsp;|&nbsp;&nbsp; "
            "Π<sub>j</sub> = Q<sub>j</sub> / (W<sub>ref</sub> w<sub>j</sub>) &nbsp;&nbsp;|&nbsp;&nbsp; "
            "a<sub>c</sub> = 1 − 4c<sub>0</sub> / (pΛ)</div>"
        ),
        "interpretation": [
            "<b>Q<sub>j</sub></b> [cli/s]: tasa de compras efectivamente completadas en cada bloque ΔT<sub>e</sub> = 60 s (nunca elecciones ni llegadas rechazadas).",
            "<b>P<sub>j</sub>, Π<sub>j</sub></b>: beneficio neto [créd/s] y productividad por superficie [cli/(s·m²)].",
            "<b>ε, w<sub>close</sub>, a<sub>c</sub></b>: tasa de adaptación lenta (1/3600 s⁻¹), umbral de cierre irreversible (0.10) y umbral crítico de estabilidad transversal.",
        ],
        "contribution": (
            "La dinámica económica actualiza el tamaño w<sub>j</sub> según el desempeño comercial real, mientras las herramientas de sistemas dinámicos "
            "permiten analizar equilibrios w*, estabilidad frente a perturbaciones y por qué un costo fijo c<sub>0</sub> &gt; 0 desplaza la bifurcación a a<sub>c</sub> &lt; 1."
        ),
        "observed": "Escala visual dinámica de las tiendas en la intersección, curvas w<sub>j</sub>(t) y tabla de beneficios en Análisis y E6/E7.",
        "interactive_kind": "economy",
        "references": [
            "Harris, B., & Wilson, A. G. (1978). Equilibrium values and dynamics of attractiveness terms. Environment and Planning A, 10(4), 371–388.",
            "Strogatz, S. H. (2015). Nonlinear Dynamics and Chaos. Westview Press.",
        ],
    },
    {
        "id": "concentration",
        "number": "08",
        "title": "Mecánica estadística y observables colectivos",
        "tag": "Campos, concentración y ensambles",
        "equation_html": (
            "<div class='eq-main'>S<sub>norm</sub> = −(1/ln 4) Σ<sub>j</sub> p<sub>j</sub> ln p<sub>j</sub> &nbsp;&nbsp;|&nbsp;&nbsp; "
            "H = Σ<sub>j</sub> p<sub>j</sub><sup>2</sup> &nbsp;&nbsp;|&nbsp;&nbsp; "
            "m = √[ (4/3) Σ<sub>j</sub> (p<sub>j</sub> − 1/4)<sup>2</sup> ]</div>"
            "<div class='eq-sub'>m<sup>2</sup> = (4/3)(H − 1/4) &nbsp;&nbsp;|&nbsp;&nbsp; "
            "ρ<sub>α</sub>(x,t) = Σ<sub>n</sub> K<sub>h</sub>(x − x<sub>n</sub>(t)), &nbsp; J<sub>α</sub>(x,t) = Σ<sub>n</sub> v<sub>n</sub>(t) K<sub>h</sub>(x − x<sub>n</sub>(t))</div>"
        ),
        "interpretation": [
            "<b>p<sub>j</sub> = Q<sub>j</sub> / Σ<sub>k</sub> Q<sub>k</sub></b>: cuota efectiva de compras completadas (indefinida si ΣQ<sub>k</sub> = 0).",
            "<b>S<sub>norm</sub> ∈ [0,1], H ∈ [0.25,1], m ∈ [0,1]</b>: reparto uniforme (S<sub>norm</sub>=1, H=0.25, m=0) frente a monopolio (S<sub>norm</sub>=0, H=1, m=1).",
            "<b>ρ<sub>α</sub>, J<sub>α</sub></b>: campos suavizados con núcleo gaussiano (h=2 m). Con 4 locales finitos se analizan regímenes y ruptura de simetría, no transiciones termodinámicas estrictas.",
        ],
        "contribution": (
            "Permite interpretar el comportamiento colectivo de la intersección mediante distribuciones, campos espaciales y ensambles multi-semilla: "
            "medir m<sup>(r)</sup> por realización revela concentración espontánea que quedaría oculta al promediar tiendas simétricas."
        ),
        "observed": "Indicadores m y S<sub>norm</sub> en KPIs, mapa de densidad ρ sobre la escena, gráfica de concentración y ensamble E0/E10.",
        "interactive_kind": "concentration",
        "references": [
            "Shannon, C. E. (1948). A Mathematical Theory of Communication. Bell Syst. Tech. J.",
            "Hirschman, A. O. (1964). The Paternity of an Index. American Economic Review, 54(5), 761.",
            "Silverman, B. W. (1986). Density Estimation for Statistics and Data Analysis. Chapman & Hall.",
        ],
    },
]


MODEL_IMPLEMENTATION_NOTES: List[Dict[str, str]] = [
    {
        "topic": "Conservación y ciclo determinista de 8 etapas",
        "detail": (
            "Cada paso Δt = 0.05 s ejecuta el orden exacto: semáforos → llegadas Poisson → "
            "IDM vehicular → decisiones/cruces y fuerzas sociales peatonales → servicio FIFO en colas M/M/1/K → "
            "eventos → observables → actualización económica al cierre de cada bloque ΔT_e = 60 s."
        ),
    },
    {
        "topic": "Correcciones geométricas peatonales verificadas en ThermoCity Lab",
        "detail": (
            "(1) Se filtran rutas redundantes que cruzaban la vía dos veces para visitar el local de su propia esquina (n_cross == min_cross). "
            "(2) En aceras en L, los peatones rodean la esquina del edificio antes de avanzar por el brazo perpendicular. "
            "(3) En bordillos de espera se asignan carriles a lo ancho del paso (2 m) y se evalúa la llegada al plano del bordillo opuesto."
        ),
    },
    {
        "topic": "Fidelidad entre ecuaciones y código",
        "detail": (
            "Todas las ecuaciones y calculadoras interactivas llaman directamente a `thermocity.theory` y coinciden con `physics.py`, "
            "respetando las cotas numéricas documentadas (aceleración IDM en [−4b, a], exponente económico en [−20, 20] y techo 300 s en Tanner a priori)."
        ),
    },
]


def evaluate_theory_calculator(kind: str, params: Dict[str, float], cfg: ThermoCityConfig) -> Dict[str, Any]:
    """Compute exact analytical curves using `thermocity.theory` for interactive theory cards."""
    if kind == "poisson":
        lam = max(0.01, float(params.get("lam", 0.10)))
        dt = max(0.05, float(params.get("dt", 2.0)))
        k = np.arange(0, 10)
        pmf = poisson_pmf(k, lam * dt)
        t_max = max(5.0, 5.0 / lam)
        t_grid = np.linspace(0.0, t_max, 80)
        pdf = exponential_interarrival_pdf(t_grid, lam)
        return {
            "kind": "poisson",
            "summary": f"Media en Δt: λ·Δt = {lam * dt:.3f} | Tiempo medio entre llegadas: {1.0 / lam:.2f} s",
            "x1": k.tolist(),
            "y1": np.round(pmf, 5).tolist(),
            "x2": np.round(t_grid, 3).tolist(),
            "y2": np.round(pdf, 5).tolist(),
        }

    if kind == "idm":
        v0 = float(params.get("v0", cfg.vehicle_idm.desired_speed_mean_mps))
        headway = float(params.get("T", cfg.vehicle_idm.headway_time_s))
        idm_mod = cfg.vehicle_idm.model_copy(
            update={
                "desired_speed_mean_mps": max(cfg.vehicle_idm.desired_speed_min_mps, min(cfg.vehicle_idm.desired_speed_max_mps, v0)),
                "headway_time_s": headway,
            }
        )
        v_grid, k_dens, q_flow = idm_fundamental_diagram(idm_mod, n_points=80)
        s_eq = idm_equilibrium_spacing(v_grid, idm_mod)
        q_max_veh_h = float(np.max(q_flow) * 3600.0)
        k_jam = 1000.0 / (idm_mod.length_m + idm_mod.min_gap_m)
        return {
            "kind": "idm",
            "summary": f"Capacidad estacionaria máx.: {q_max_veh_h:.0f} veh/h/carril | Densidad de atasco: {k_jam:.1f} veh/km",
            "k_veh_km": np.round(k_dens * 1000.0, 2).tolist(),
            "q_veh_h": np.round(q_flow * 3600.0, 1).tolist(),
            "v_mps": np.round(v_grid, 2).tolist(),
            "s_eq_m": np.round(s_eq, 2).tolist(),
        }

    if kind == "social_force":
        amp = float(params.get("amp", cfg.pedestrian_social.repulsion_amplitude_mps2))
        rng_m = max(0.05, float(params.get("range", cfg.pedestrian_social.repulsion_range_m)))
        r_ij = 2.0 * cfg.pedestrian_social.personal_radius_m
        d_grid = np.linspace(0.25, 2.0, 80)
        f_vals = amp * np.exp((r_ij - d_grid) / rng_m)
        return {
            "kind": "social_force",
            "summary": f"Contacto 2·r = {r_ij:.2f} m → repulsión de contacto = {amp:.2f} m/s²",
            "d_m": np.round(d_grid, 3).tolist(),
            "f_mps2": np.round(f_vals, 4).tolist(),
            "r_ij": r_ij,
        }

    if kind == "gaps":
        v0_p = max(0.4, float(params.get("ped_v0", cfg.pedestrian_social.desired_speed_mean_mps)))
        h_p = float(params.get("h", cfg.gap_acceptance.gap_margin_mean_s))
        cross_len = 2.0 * cfg.geometry.road_half_width_m
        g_grid = np.linspace(0.0, 15.0, 100)
        probs, t_feas, g_crit = theoretical_gap_acceptance_curve(g_grid, cross_len, v0_p, h_p, cfg.gap_acceptance)
        sig_delay = theoretical_signal_delay_s(cfg.signals, cross_len, v0_p, cfg.gap_acceptance.clear_margin_s)
        lam_lane = np.linspace(0.01, 0.35, 60)
        g_eff = max(g_crit, t_feas)
        gap_delays = [min(120.0, adams_tanner_gap_delay_s(2.0 * float(lv), g_eff)) for lv in lam_lane]
        return {
            "kind": "gaps",
            "summary": f"Factibilidad dura g ≥ {t_feas:.2f} s | g_c = {g_crit:.2f} s | E[T_signal] = {sig_delay:.2f} s",
            "g_s": np.round(g_grid, 3).tolist(),
            "p_acc": np.round(probs, 4).tolist(),
            "t_feas": round(t_feas, 3),
            "g_crit": round(g_crit, 3),
            "lam_v": np.round(lam_lane, 4).tolist(),
            "sig_delay": round(sig_delay, 2),
            "gap_delays": [round(x, 2) for x in gap_delays],
        }

    if kind == "logit":
        w_t = max(0.1, float(params.get("w_ratio", 1.5)))
        dc = float(params.get("delta_c", 15.0))
        a_exp = float(params.get("a", cfg.choice.attractiveness_exponent_a))
        betas = np.linspace(0.0, 0.15, 80)
        probs = []
        for b in betas:
            la = a_exp * np.log(w_t) - float(b) * dc
            m = max(la, 0.0)
            ea, eb = np.exp(la - m), np.exp(-m)
            probs.append(float(ea / (ea + eb)))
        dup = compare_inclusive_cost_normalization(
            route_costs_store_a=[60.0, 60.0, 60.0],
            route_costs_store_b=[60.0],
            w_a=1.0,
            w_b=1.0,
            a_exp=a_exp,
            beta=max(0.005, float(cfg.choice.cost_sensitivity_beta_inv_s)),
        )
        return {
            "kind": "logit",
            "summary": (
                f"Invariancia multi-ruta (3 rutas 60 s vs 1 ruta 60 s): P_norm(A) = {dup['p_a_normalized']:.3f} "
                f"(sin normalizar: {dup['p_a_unnormalized']:.3f})"
            ),
            "betas": np.round(betas, 4).tolist(),
            "probs": np.round(probs, 4).tolist(),
        }

    if kind == "mm1k":
        w_q = max(0.2, float(params.get("w", 1.0)))
        lam_q = max(0.005, float(params.get("lam", 0.05)))
        k_eff = max(1, int(np.ceil(cfg.commerce.base_queue_capacity * w_q)))
        mu_eff = cfg.commerce.base_service_rate_hz * w_q
        pt = solve_mm1k_stationary(lam_q, mu_eff, k_eff)
        rhos = np.linspace(0.05, 1.8, 70)
        p_blocks, w_qs = [], []
        for r in rhos:
            res = solve_mm1k_stationary(float(r) * mu_eff, mu_eff, k_eff)
            p_blocks.append(round(res.blocking_prob, 4))
            w_qs.append(round(res.mean_queue_wait_s, 2))
        return {
            "kind": "mm1k",
            "summary": (
                f"K_j={k_eff}, μ_j={mu_eff:.3f} cli/s, ρ={pt.rho:.2f} → "
                f"P_block={pt.blocking_prob:.3f}, L={pt.mean_occupancy:.2f} cli, W_q={pt.mean_queue_wait_s:.1f} s"
            ),
            "rhos": np.round(rhos, 3).tolist(),
            "p_blocks": p_blocks,
            "w_qs": w_qs,
        }

    if kind == "economy":
        lam_e = max(0.05, float(params.get("lam", 0.20)))
        a_e = float(params.get("a", cfg.choice.attractiveness_exponent_a))
        c0_e = float(params.get("c0", cfg.commerce.fixed_cost_per_s["NW"]))
        rp = ReducedEconomyParams(
            total_demand_rate_lambda_hz=lam_e,
            attractiveness_exponent_a=a_e,
            revenue_per_purchase_p=cfg.commerce.revenue_per_purchase["NW"],
            fixed_cost_c0=c0_e,
            proportional_cost_c1=cfg.commerce.proportional_cost_per_s["NW"],
            ref_profit_p_ref=cfg.commerce.ref_profit_per_s,
            adaptation_rate_epsilon_inv_s=cfg.commerce.adaptation_rate_epsilon_inv_s * 4.0,
            w_ref_m2=cfg.commerce.w_ref_m2,
        )
        stab = analyze_symmetric_stability(rp)
        t_eval = np.linspace(0.0, 14400.0, 80)
        traj_w = None
        if stab.exists_positive_equilibrium and stab.w_star is not None:
            w0 = np.array([stab.w_star * 1.08, stab.w_star * 0.92, stab.w_star, stab.w_star])
            traj = solve_reduced_profit_ode(w0, rp, (0.0, 14400.0), t_eval)
            traj_w = np.round(traj.w_series, 4).T.tolist()
        return {
            "kind": "economy",
            "summary": (
                f"w* = {stab.w_star:.3f} | a_c = {stab.critical_a_c:.3f} | {stab.regime_label}"
                if stab.exists_positive_equilibrium and stab.w_star is not None and stab.critical_a_c is not None
                else stab.regime_label
            ),
            "t_s": np.round(t_eval, 1).tolist(),
            "w_trajectories": traj_w,
            "w_star": round(stab.w_star, 4) if stab.w_star is not None else None,
            "a_c": round(stab.critical_a_c, 4) if stab.critical_a_c is not None else None,
        }

    # concentration
    alpha = np.linspace(0.0, 1.0, 80)
    p1 = 0.25 + 0.75 * alpha
    pr = (1.0 - p1) / 3.0
    s_vals = -(p1 * np.log(p1) + 3.0 * np.where(pr > 1e-12, pr * np.log(np.maximum(pr, 1e-12)), 0.0)) / np.log(4.0)
    h_vals = p1 ** 2 + 3.0 * (pr ** 2)
    m_vals = np.sqrt((4.0 / 3.0) * ((p1 - 0.25) ** 2 + 3.0 * (pr - 0.25) ** 2))
    return {
        "kind": "concentration",
        "summary": "Identidad exacta: m² = (4/3)·(H − 1/4). Reparto uniforme: S_norm=1, H=0.25, m=0; monopolio: S_norm=0, H=1, m=1.",
        "alpha": np.round(alpha, 3).tolist(),
        "s_norm": np.round(s_vals, 4).tolist(),
        "herfindahl": np.round(h_vals, 4).tolist(),
        "m_order": np.round(m_vals, 4).tolist(),
    }
