import { IntersectionRenderer, STORE_META } from "/static/renderer.js?v=20261202";
import { drawBarChart, drawHistogram, drawLineChart } from "/static/charts.js?v=20261202";

const QUADRANTS = ["NW", "NE", "SE", "SW"];
const PHASE_LABELS = {
  NS_GREEN: "Verde Norte–Sur",
  NS_CLEARANCE: "Despeje Norte–Sur",
  EW_GREEN: "Verde Este–Oeste",
  EW_CLEARANCE: "Despeje Este–Oeste",
  PED_GREEN: "Verde Peatonal",
  PED_CLEARANCE: "Despeje Peatonal",
};
const PED_STATE_LABELS = {
  walking: "Caminando",
  waiting_signal: "Esperando semáforo",
  waiting_gap: "Esperando brecha",
  crossing: "Cruzando calzada",
  exiting: "Saliendo del sistema",
};

const state = {
  ws: null,
  config: null,
  geometry: null,
  frame: null,
  activeTab: "sim",
  densityTimer: null,
  analysisTimer: null,
  theoryLoaded: false,
  theoryData: null,
  theoryPlotCache: {},
  expPresets: [],
  expVariables: {},
  expJobId: null,
  expPollTimer: null,
  lastExpResult: null,
};

// ---------------------------------------------------------------------------
// Canvas & Animation Loop (independent requestAnimationFrame at 60 FPS)
// ---------------------------------------------------------------------------
const canvas = document.getElementById("intersectionCanvas");
const tooltipEl = document.getElementById("canvasTooltip");
let lastTooltipHtml = "";

const renderer = new IntersectionRenderer(canvas, (hit) => {
  if (!hit) {
    if (lastTooltipHtml !== "") {
      lastTooltipHtml = "";
      tooltipEl.classList.add("hidden");
    }
    return;
  }
  let html = "";
  if (hit.type === "vehicle") {
    const v = hit.data;
    html = `<b>Vehículo #${v.id}</b> (${v.l})<br>Velocidad: ${v.v.toFixed(2)} m/s<br>Estado: ${v.st === "stopped" ? "Detenido" : "Circulando"}`;
  } else if (hit.type === "pedestrian") {
    const p = hit.data;
    const dest = p.d ? `${p.d} (${STORE_META[p.d].name})` : "Salida";
    html = `<b>Peatón #${p.id}</b><br>${PED_STATE_LABELS[p.st] || p.st}<br>Velocidad: ${p.v.toFixed(2)} m/s · Destino: ${dest}`;
  } else if (hit.type === "store") {
    const e = hit.data;
    const meta = STORE_META[hit.id];
    html = `<b>${hit.id} · ${meta.name}</b><br>Tamaño w = ${e.w.toFixed(3)} (${e.area} m²)<br>Cola: ${e.occ}/${e.cap} · Compras: ${e.purchases} · Perdida: ${e.lost}`;
  }
  if (html !== lastTooltipHtml) {
    lastTooltipHtml = html;
    tooltipEl.innerHTML = html;
  }
  tooltipEl.style.left = `${Math.max(10, Math.min(canvas.clientWidth - 235, hit.sx + 14))}px`;
  tooltipEl.style.top = `${Math.max(10, Math.min(canvas.clientHeight - 92, hit.sy - 12))}px`;
  tooltipEl.classList.remove("hidden");
});

function animLoop(nowMs) {
  if (state.activeTab === "sim") {
    renderer.render(nowMs);
  }
  requestAnimationFrame(animLoop);
}
requestAnimationFrame(animLoop);

setInterval(() => {
  if (state.activeTab !== "sim") return;
  const f = state.frame;
  const physMs = f && f.perf ? f.perf.avg_step_ms : 0;
  document.getElementById("perfPill").textContent =
    `${renderer.fps} FPS · Render ${renderer.avgRenderMs.toFixed(2)} ms · Física ${physMs.toFixed(2)} ms`;
}, 500);

// ---------------------------------------------------------------------------
// WebSocket & API Communication
// ---------------------------------------------------------------------------
async function apiPost(url, body = {}) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function apiGet(url) {
  const res = await fetch(url);
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function setConnStatus(ok, text) {
  const dot = document.getElementById("connDot");
  dot.className = ok ? "dot ok" : "dot err";
  document.getElementById("connText").textContent = text;
}

function connectWebSocket() {
  const proto = location.protocol === "https:" ? "wss:" : "ws:";
  const ws = new WebSocket(`${proto}//${location.host}/ws`);
  state.ws = ws;

  ws.onopen = () => setConnStatus(true, "Conectado al motor");
  ws.onclose = () => {
    setConnStatus(false, "Reconectando...");
    setTimeout(connectWebSocket, 1500);
  };
  ws.onerror = () => setConnStatus(false, "Error de conexión");

  ws.onmessage = (evt) => {
    const msg = JSON.parse(evt.data);
    if (msg.type === "init") {
      state.config = msg.config;
      state.geometry = msg.geometry;
      renderer.setGeometry(msg.geometry);
      syncControlsFromConfig(msg.config);
      applyIncomingFrame(msg.frame);
    } else if (msg.type === "frame") {
      applyIncomingFrame(msg.frame);
    } else if (msg.type === "status") {
      if (state.frame) state.frame.running = msg.running;
      updatePlaybackButtons();
    }
  };
}

function applyIncomingFrame(frame) {
  state.frame = frame;
  renderer.pushFrame(frame);
  updateHUDAndKPIs(frame);
  updatePlaybackButtons();
}

function updatePlaybackButtons() {
  const btn = document.getElementById("btnPlayPause");
  const f = state.frame;
  if (!f) return;
  if (f.running) {
    btn.textContent = "⏸ Pausar";
  } else if (f.time_s > 0 && !f.is_finished) {
    btn.textContent = "▶ Reanudar";
  } else {
    btn.textContent = "▶ Iniciar";
  }

  document.querySelectorAll(".speed-btn").forEach((b) => {
    b.classList.toggle("active", Number(b.dataset.speed) === Number(f.speed || 1));
  });
}

function updateHUDAndKPIs(f) {
  const k = f.kpis;
  const sig = f.signal;

  document.getElementById("kpiTime").textContent = `${f.time_s.toFixed(1)} s`;
  document.getElementById("kpiHorizon").textContent = `${Math.round(f.total_duration_s)}`;
  document.getElementById("simProgressFill").style.width = `${Math.min(100, f.progress * 100).toFixed(1)}%`;

  document.getElementById("kpiVeh").textContent = k.veh_present;
  document.getElementById("kpiVehSub").textContent = `Entr: ${k.veh_entered} · Sal: ${k.veh_exited}`;

  document.getElementById("kpiPed").textContent = k.ped_present;
  document.getElementById("kpiPedSub").textContent = `Entr: ${k.ped_entered} · Sal: ${k.ped_exited}`;

  document.getElementById("kpiCrossing").textContent = k.ped_crossing;
  document.getElementById("kpiWaiting").textContent = `Esperando cruce: ${k.ped_waiting}`;

  document.getElementById("kpiQueues").textContent = k.veh_queue_total + k.store_occ_total;
  document.getElementById("kpiQueuesSub").textContent = `Veh: ${k.veh_queue_total} · Tiendas: ${k.store_occ_total}`;

  document.getElementById("kpiPurchases").textContent = k.purchases;
  document.getElementById("kpiLost").textContent = `Demanda perdida: ${k.lost_demand}`;

  const phaseNice = PHASE_LABELS[sig.phase] || sig.phase;
  document.getElementById("kpiSignalPhase").textContent = phaseNice;
  document.getElementById("kpiSignalRem").textContent = `Restante: ${sig.rem_s.toFixed(1)} s`;

  document.getElementById("hudSignalText").textContent = `${phaseNice} · ${sig.rem_s.toFixed(1)} s`;
  const dot = document.getElementById("hudSigDot");
  dot.style.background = sig.phase.includes("CLEARANCE")
    ? "#f59e0b"
    : sig.ped_green
    ? "#10b981"
    : "#22c55e";

  document.getElementById("kpiSym").textContent =
    k.symmetry_m !== null ? `m = ${k.symmetry_m.toFixed(3)}` : "N/D";
  document.getElementById("kpiEntropy").textContent =
    k.entropy_norm !== null ? `Entropía S_norm: ${k.entropy_norm.toFixed(3)}` : "Entropía S_norm: N/D";
}

// ---------------------------------------------------------------------------
// Controls Binding
// ---------------------------------------------------------------------------
function syncControlsFromConfig(cfg) {
  if (!cfg) return;
  const setRange = (id, valId, value, fmt) => {
    const el = document.getElementById(id);
    if (el) el.value = value;
    const vEl = document.getElementById(valId);
    if (vEl) vEl.textContent = fmt(Number(value));
  };

  setRange("inpLamV", "valLamV", cfg.arrivals.vehicle_rate_per_approach_hz.N, (v) => `${v.toFixed(2)} veh/s`);
  setRange("inpLamP", "valLamP", cfg.arrivals.pedestrian_rate_per_portal_hz.NW, (v) => `${v.toFixed(2)} peat/s`);
  setRange("inpA", "valA", cfg.choice.attractiveness_exponent_a, (v) => v.toFixed(2));
  setRange("inpBeta", "valBeta", cfg.choice.cost_sensitivity_beta_inv_s, (v) => `${v.toFixed(3)} s⁻¹`);
  setRange("inpVehGreen", "valVehGreen", cfg.signals.ns_green_s, (v) => `${v.toFixed(0)} s`);
  setRange("inpPedGreen", "valPedGreen", cfg.signals.pedestrian_green_s, (v) => `${v.toFixed(0)} s`);
  document.getElementById("inpUnsig").checked = !!cfg.gap_acceptance.enable_unsignalized_crossings;

  setRange("inpK0", "valK0", cfg.commerce.base_queue_capacity, (v) => `${Math.round(v)} cli`);
  setRange("inpMu0", "valMu0", cfg.commerce.base_service_rate_hz, (v) => `${v.toFixed(2)} cli/s`);
  setRange("inpRevP", "valRevP", cfg.commerce.revenue_per_purchase.NW, (v) => `${v.toFixed(1)} créd`);
  setRange("inpEpsH", "valEpsH", cfg.commerce.adaptation_rate_epsilon_inv_s * 3600.0, (v) => `${v.toFixed(2)} h⁻¹`);

  setRange("inpC0", "valC0", cfg.commerce.fixed_cost_per_s.NW, (v) => `${v.toFixed(3)} créd/s`);
  setRange("inpC1", "valC1", cfg.commerce.proportional_cost_per_s.NW, (v) => `${v.toFixed(3)} créd/s`);
  setRange("inpGapH", "valGapH", cfg.gap_acceptance.gap_margin_mean_s, (v) => `${v.toFixed(1)} s`);
  setRange("inpVehV0", "valVehV0", cfg.vehicle_idm.desired_speed_mean_mps, (v) => `${v.toFixed(1)} m/s`);

  for (const q of QUADRANTS) {
    document.getElementById(`inpW_${q}`).value = cfg.commerce.initial_size_w[q];
  }
  document.getElementById("inpSeed").value = cfg.simulation.seed;
  document.getElementById("inpDuration").value = cfg.simulation.total_duration_s;
}

function collectLiveUpdates() {
  const lv = Number(document.getElementById("inpLamV").value);
  const lp = Number(document.getElementById("inpLamP").value);
  const a = Number(document.getElementById("inpA").value);
  const beta = Number(document.getElementById("inpBeta").value);
  const vg = Number(document.getElementById("inpVehGreen").value);
  const pg = Number(document.getElementById("inpPedGreen").value);
  const unsig = document.getElementById("inpUnsig").checked;
  const k0 = Number(document.getElementById("inpK0").value);
  const mu0 = Number(document.getElementById("inpMu0").value);
  const revP = Number(document.getElementById("inpRevP").value);
  const epsH = Number(document.getElementById("inpEpsH").value);
  const c0 = Number(document.getElementById("inpC0").value);
  const c1 = Number(document.getElementById("inpC1").value);
  const gapH = Number(document.getElementById("inpGapH").value);
  const vehV0 = Number(document.getElementById("inpVehV0").value);

  return {
    arrivals: {
      vehicle_rate_per_approach_hz: { N: lv, S: lv, E: lv, W: lv },
      pedestrian_rate_per_portal_hz: { NW: lp, NE: lp, SE: lp, SW: lp },
    },
    choice: {
      attractiveness_exponent_a: a,
      cost_sensitivity_beta_inv_s: beta,
    },
    signals: {
      ns_green_s: vg,
      ew_green_s: vg,
      pedestrian_green_s: pg,
    },
    gap_acceptance: {
      enable_unsignalized_crossings: unsig,
      gap_margin_mean_s: gapH,
    },
    vehicle_idm: {
      desired_speed_mean_mps: vehV0,
    },
    commerce: {
      base_queue_capacity: k0,
      base_service_rate_hz: mu0,
      revenue_per_purchase: { NW: revP, NE: revP, SE: revP, SW: revP },
      fixed_cost_per_s: { NW: c0, NE: c0, SE: c0, SW: c0 },
      proportional_cost_per_s: { NW: c1, NE: c1, SE: c1, SW: c1 },
      adaptation_rate_epsilon_inv_s: epsH / 3600.0,
    },
  };
}

async function refreshDensityIfActive() {
  const chk = document.getElementById("chkDensity");
  if (!chk || !chk.checked) return;
  try {
    const ov = await apiGet("/api/density?species=pedestrians");
    renderer.setOptions({ densityOverlay: ov });
  } catch (err) {
    console.warn("Density refresh error:", err);
  }
}

let liveConfigDebounce = null;
function pushLiveConfig() {
  clearTimeout(liveConfigDebounce);
  liveConfigDebounce = setTimeout(async () => {
    try {
      const updates = collectLiveUpdates();
      const res = await apiPost("/api/config", { updates, reset: false });
      if (res.config) state.config = res.config;
      if (res.frame && (!state.frame || !state.frame.running)) {
        applyIncomingFrame(res.frame);
      }
    } catch (err) {
      console.warn("Live config update error:", err);
    }
  }, 90);
}

function bindControlInputs() {
  const sliderSpecs = [
    ["inpLamV", "valLamV", (v) => `${v.toFixed(2)} veh/s`],
    ["inpLamP", "valLamP", (v) => `${v.toFixed(2)} peat/s`],
    ["inpA", "valA", (v) => v.toFixed(2)],
    ["inpBeta", "valBeta", (v) => `${v.toFixed(3)} s⁻¹`],
    ["inpVehGreen", "valVehGreen", (v) => `${v.toFixed(0)} s`],
    ["inpPedGreen", "valPedGreen", (v) => `${v.toFixed(0)} s`],
    ["inpK0", "valK0", (v) => `${Math.round(v)} cli`],
    ["inpMu0", "valMu0", (v) => `${v.toFixed(2)} cli/s`],
    ["inpRevP", "valRevP", (v) => `${v.toFixed(1)} créd`],
    ["inpEpsH", "valEpsH", (v) => `${v.toFixed(2)} h⁻¹`],
    ["inpC0", "valC0", (v) => `${v.toFixed(3)} créd/s`],
    ["inpC1", "valC1", (v) => `${v.toFixed(3)} créd/s`],
    ["inpGapH", "valGapH", (v) => `${v.toFixed(1)} s`],
    ["inpVehV0", "valVehV0", (v) => `${v.toFixed(1)} m/s`],
  ];

  for (const [id, valId, fmt] of sliderSpecs) {
    const el = document.getElementById(id);
    el.addEventListener("input", () => {
      document.getElementById(valId).textContent = fmt(Number(el.value));
      pushLiveConfig();
    });
  }
  document.getElementById("inpUnsig").addEventListener("change", pushLiveConfig);

  const applyInitialAndReset = async () => {
    clearTimeout(liveConfigDebounce);
    const updates = collectLiveUpdates();
    updates.commerce.initial_size_w = {};
    for (const q of QUADRANTS) {
      const rawW = Number(document.getElementById(`inpW_${q}`).value);
      updates.commerce.initial_size_w[q] = Number.isFinite(rawW) ? Math.max(0.15, rawW) : 1.0;
    }
    const rawSeed = Number(document.getElementById("inpSeed").value);
    const rawDur = Number(document.getElementById("inpDuration").value);
    updates.simulation = {
      seed: Number.isFinite(rawSeed) ? Math.max(0, Math.round(rawSeed)) : 12345,
      total_duration_s: Number.isFinite(rawDur) ? Math.max(60, rawDur) : 3600,
    };
    const res = await apiPost("/api/config", { updates, reset: true });
    if (res.config) {
      state.config = res.config;
      syncControlsFromConfig(res.config);
    }
    if (res.frame) applyIncomingFrame(res.frame);
    refreshDensityIfActive();
  };

  document.getElementById("btnApplyReset").addEventListener("click", applyInitialAndReset);
  document.getElementById("btnApplyAdvReset").addEventListener("click", applyInitialAndReset);

  document.getElementById("btnRestoreBaseline").addEventListener("click", async () => {
    clearTimeout(liveConfigDebounce);
    const res = await apiPost("/api/control", { action: "reset", restore_baseline: true });
    if (res.config) {
      state.config = res.config;
      syncControlsFromConfig(res.config);
    }
    if (res.frame) applyIncomingFrame(res.frame);
    refreshDensityIfActive();
  });

  // Playback toolbar
  document.getElementById("btnPlayPause").addEventListener("click", async () => {
    const running = state.frame && state.frame.running;
    const res = await apiPost("/api/control", { action: running ? "pause" : "start" });
    if (res.frame) applyIncomingFrame(res.frame);
  });
  document.getElementById("btnStep").addEventListener("click", async () => {
    const res = await apiPost("/api/control", { action: "step", seconds: 10 });
    if (res.frame) applyIncomingFrame(res.frame);
    refreshDensityIfActive();
  });
  document.getElementById("btnReset").addEventListener("click", async () => {
    clearTimeout(liveConfigDebounce);
    const res = await apiPost("/api/control", { action: "reset" });
    if (res.frame) applyIncomingFrame(res.frame);
    refreshDensityIfActive();
  });
  document.querySelectorAll(".speed-btn").forEach((b) => {
    b.addEventListener("click", async () => {
      const spd = Number(b.dataset.speed);
      const res = await apiPost("/api/control", { action: "set_speed", speed: spd });
      if (res.frame) applyIncomingFrame(res.frame);
    });
  });

  document.getElementById("btnSaveRun").addEventListener("click", async () => {
    const label = prompt("Etiqueta para guardar esta corrida en results/:", `lab_seed${state.config?.simulation?.seed ?? 12345}`);
    if (label === null) return;
    const res = await apiPost("/api/save", { label });
    if (res.ok) {
      alert(`Corrida guardada en results/${res.run_id}`);
      loadSavedRunsList();
    }
  });

  // Camera & overlay controls
  document.getElementById("btnCamCenter").addEventListener("click", () => renderer.setFocusPreset("center"));
  document.getElementById("btnCamInter").addEventListener("click", () => renderer.setFocusPreset("intersection"));
  document.getElementById("btnCamFull").addEventListener("click", () => renderer.setFocusPreset("full"));
  document.getElementById("btnZoomIn").addEventListener("click", () => renderer.zoomBy(0.8));
  document.getElementById("btnZoomOut").addEventListener("click", () => renderer.zoomBy(1.25));

  document.getElementById("chkArrows").addEventListener("change", (e) => renderer.setOptions({ showArrows: e.target.checked }));
  document.getElementById("chkWaitZones").addEventListener("change", (e) => renderer.setOptions({ showWaitingZones: e.target.checked }));
  document.getElementById("chkDest").addEventListener("change", (e) => renderer.setOptions({ showDestBadges: e.target.checked }));
  document.getElementById("chkSpeedCol").addEventListener("change", (e) => renderer.setOptions({ colorVehiclesBySpeed: e.target.checked }));

  document.getElementById("chkDensity").addEventListener("change", async (e) => {
    clearInterval(state.densityTimer);
    if (!e.target.checked) {
      renderer.setOptions({ densityOverlay: null });
      return;
    }
    await refreshDensityIfActive();
    state.densityTimer = setInterval(refreshDensityIfActive, 1000);
  });
}

// ---------------------------------------------------------------------------
// Tab Navigation
// ---------------------------------------------------------------------------
function initTabs() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const tab = btn.dataset.tab;
      state.activeTab = tab;
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.toggle("active", b === btn));
      document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${tab}`));

      clearInterval(state.analysisTimer);
      if (tab === "sim") {
        renderer.resize();
      } else if (tab === "analysis") {
        refreshAnalysisCharts();
        state.analysisTimer = setInterval(() => {
          if (state.frame && state.frame.running && !document.getElementById("selSavedRun").value) {
            refreshAnalysisCharts();
          }
        }, 2000);
      } else if (tab === "experiments") {
        loadExperimentPresets();
      } else if (tab === "theory") {
        loadTheoryCards();
      }
    });
  });
}

// ---------------------------------------------------------------------------
// Analysis View
// ---------------------------------------------------------------------------
async function loadSavedRunsList() {
  const data = await apiGet("/api/runs");
  const sel = document.getElementById("selSavedRun");
  const current = sel.value;
  sel.innerHTML = `<option value="">Simulación en vivo actual</option>`;
  for (const r of data.runs || []) {
    const opt = document.createElement("option");
    opt.value = r.run_dir;
    opt.textContent = `${r.label} (seed=${r.master_seed}, ${Math.round(r.duration_s || 0)} s)`;
    sel.appendChild(opt);
  }
  sel.value = current;
}

async function refreshAnalysisCharts() {
  const savedDir = document.getElementById("selSavedRun").value;
  const exportBtn = document.getElementById("btnExportCsv");
  if (exportBtn) {
    exportBtn.href = savedDir ? `/api/export/csv?run_dir=${encodeURIComponent(savedDir)}` : "/api/export/csv";
  }
  let data;
  if (savedDir) {
    const loaded = await apiGet(`/api/runs/load?run_dir=${encodeURIComponent(savedDir)}`);
    const meta = loaded.metadata;
    const estMap = {};
    for (const q of QUADRANTS) {
      const e = meta.establishments_summary[q];
      estMap[q] = {
        w: e.w,
        area: e.physical_area_m2,
        open: e.is_open,
        occ: e.current_occupancy,
        cap: e.capacity_k,
        choices: e.cumulative_choices,
        arrivals: e.cumulative_arrivals,
        purchases: e.cumulative_purchases,
        lost: e.cumulative_lost_demand,
        profit: 0,
      };
      const econTail = (loaded.economics || []).filter((r) => r.establishment_id === q).pop();
      if (econTail) estMap[q].profit = econTail.net_profit_rate || 0;
    }
    data = {
      observables: loaded.observables || [],
      economics: loaded.economics || [],
      crossing_stats: { recent_waits_s: [] },
      establishments: estMap,
    };
  } else {
    data = await apiGet("/api/series");
  }

  const obs = data.observables || [];
  const t = obs.map((r) => r.time_s);

  // 1. Vehículos y peatones presentes
  drawLineChart(document.getElementById("chAgents"), [
    { name: "Vehículos", color: "#0f172a", x: t, y: obs.map((r) => r.vehicles_present) },
    { name: "Peatones", color: "#2563eb", x: t, y: obs.map((r) => r.pedestrians_present) },
  ], { title: "1. Vehículos y peatones presentes en el dominio", xLabel: "Tiempo [s]", yLabel: "Agentes" });

  // 2. Tiempos de espera peatonal
  if (data.crossing_stats && data.crossing_stats.recent_waits_s && data.crossing_stats.recent_waits_s.length > 3) {
    drawHistogram(document.getElementById("chWaitTime"), data.crossing_stats.recent_waits_s, {
      title: `2. Distribución de espera peatonal en cruces (media: ${data.crossing_stats.mean_wait_s ?? "N/D"} s)`,
      xLabel: "Espera en cruce [s]",
      yLabel: "Cruces [n]",
      color: "#8b5cf6",
      seriesName: "Cruces",
    });
  } else {
    drawLineChart(document.getElementById("chWaitTime"), [
      { name: "Espera media peatonal [s]", color: "#8b5cf6", x: t, y: obs.map((r) => r.mean_ped_wait_s) },
      { name: "Vel. vehicular media [m/s]", color: "#059669", x: t, y: obs.map((r) => r.mean_veh_speed_mps) },
    ], { title: "2. Espera media peatonal [s] y velocidad vehicular [m/s]", xLabel: "Tiempo [s]", yLabel: "Magnitud [s, m/s]" });
  }

  // 3. Longitud de colas (vehiculares y tiendas)
  drawLineChart(document.getElementById("chQueues"), [
    { name: "Veh NB", color: "#2563eb", x: t, y: obs.map((r) => r.veh_queue_NB) },
    { name: "Veh SB", color: "#dc2626", x: t, y: obs.map((r) => r.veh_queue_SB) },
    { name: "Veh EB", color: "#059669", x: t, y: obs.map((r) => r.veh_queue_EB) },
    { name: "Veh WB", color: "#d97706", x: t, y: obs.map((r) => r.veh_queue_WB) },
    { name: "Cola tiendas (total)", color: "#8b5cf6", dashed: true, x: t, y: obs.map((r) => QUADRANTS.reduce((a, q) => a + (r[`${q}_current_occupancy`] || 0), 0)) },
  ], { title: "3. Longitud de colas vehiculares por carril y ocupación en tiendas", xLabel: "Tiempo [s]", yLabel: "Agentes en cola" });

  // 4. Peatones esperando y cruzando
  drawLineChart(document.getElementById("chCrossings"), [
    { name: "Cruces señalizados (acum.)", color: "#10b981", x: t, y: obs.map((r) => r.sig_crossings_cum) },
    { name: "Cruces no señalizados (acum.)", color: "#f59e0b", x: t, y: obs.map((r) => r.unsig_crossings_cum) },
  ], { title: "4. Cruces peatonales completados: señalizados vs. brechas", xLabel: "Tiempo [s]", yLabel: "Cruces acumulados" });

  // 5. Elecciones vs Visitas vs Compras vs Perdida
  const est = data.establishments || {};
  drawBarChart(document.getElementById("chFunnel"), QUADRANTS, [
    { name: "Elecciones (portal)", color: "#93c5fd", values: QUADRANTS.map((q) => est[q]?.choices || 0) },
    { name: "Visitas físicas", color: "#3b82f6", values: QUADRANTS.map((q) => est[q]?.arrivals || 0) },
    { name: "Compras efectivas", color: "#059669", values: QUADRANTS.map((q) => est[q]?.purchases || 0) },
    { name: "Demanda perdida", color: "#ef4444", values: QUADRANTS.map((q) => est[q]?.lost || 0) },
  ], { title: "5. Preferencia, visitas físicas, compras efectivas y demanda perdida", xLabel: "Establecimiento", yLabel: "Eventos [n]", showValues: true });

  // 6. Participación de mercado (%)
  const totPurch = QUADRANTS.reduce((acc, q) => acc + (est[q]?.purchases || 0), 0);
  drawBarChart(document.getElementById("chMarketShare"), QUADRANTS, [
    {
      name: "Participación de mercado [%]",
      color: "#2563eb",
      values: QUADRANTS.map((q) => (totPurch > 0 ? ((est[q]?.purchases || 0) / totPurch) * 100 : 0)),
    },
  ], { title: "6. Participación de mercado sobre compras completadas [%]", xLabel: "Establecimiento", yLabel: "Cuota [%]", yMax: 100, showValues: true });

  // 7. Evolución económica w_j(t)
  drawLineChart(
    document.getElementById("chEconW"),
    QUADRANTS.map((q) => ({ name: `w_${q}`, color: STORE_META[q].color, x: t, y: obs.map((r) => r[`${q}_w`]) })),
    { title: "7. Evolución económica del tamaño normalizado w_j(t)", xLabel: "Tiempo [s]", yLabel: "w_j [-]", hLine: 1.0 }
  );

  // 8. Concentración comercial (S_norm, H, m)
  drawLineChart(document.getElementById("chConcentration"), [
    { name: "Entropía S_norm", color: "#2563eb", x: t, y: obs.map((r) => r.entropy_norm) },
    { name: "Herfindahl H", color: "#059669", x: t, y: obs.map((r) => r.herfindahl) },
    { name: "Orden simetría m", color: "#dc2626", x: t, y: obs.map((r) => r.symmetry_m ?? r.symmetry_order_m) },
  ], { title: "8. Indicadores de concentración comercial (S_norm, H, m)", xLabel: "Tiempo [s]", yLabel: "Indicador [-]", yMin: 0, yMax: 1 });

  // Store summary table
  const tbody = document.querySelector("#tblStores tbody");
  tbody.innerHTML = "";
  for (const q of QUADRANTS) {
    const e = est[q] || {};
    const sharePct = totPurch > 0 ? `${(((e.purchases || 0) / totPurch) * 100).toFixed(1)}%` : "N/D";
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><b style="color:${STORE_META[q].color}">${q} · ${STORE_META[q].name}</b></td>
      <td>${e.open === false ? "Cerrado" : "Abierto"}</td>
      <td class="num">${(e.w ?? 1).toFixed(3)}</td>
      <td class="num">${(e.area ?? 100).toFixed(1)}</td>
      <td class="num">${e.occ ?? 0} / ${e.cap ?? 8}</td>
      <td class="num">${e.choices ?? 0}</td>
      <td class="num">${e.arrivals ?? 0}</td>
      <td class="num"><b>${e.purchases ?? 0}</b></td>
      <td class="num">${e.lost ?? 0}</td>
      <td class="num">${sharePct}</td>
      <td class="num">${(e.profit ?? 0).toFixed(4)}</td>
    `;
    tbody.appendChild(tr);
  }
}

// ---------------------------------------------------------------------------
// Experiments View
// ---------------------------------------------------------------------------
async function loadExperimentPresets() {
  if (!state.expPresets.length) {
    const data = await apiGet("/api/experiments/presets");
    state.expPresets = data.presets || [];
    state.expVariables = data.variables || {};

    const sel = document.getElementById("expVariable");
    sel.innerHTML = "";
    for (const [key, meta] of Object.entries(state.expVariables)) {
      const opt = document.createElement("option");
      opt.value = key;
      opt.textContent = `${meta.label} [${meta.unit}]`;
      sel.appendChild(opt);
    }
    const optSig = document.createElement("option");
    optSig.value = "signal_preset";
    optSig.textContent = "Plan semafórico (balanceado / prioridad_vehicular / prioridad_peatonal)";
    sel.appendChild(optSig);

    sel.addEventListener("change", () => {
      const meta = state.expVariables[sel.value];
      if (meta && meta.default_values) {
        document.getElementById("expValues").value = meta.default_values.join(", ");
      } else if (sel.value === "signal_preset") {
        document.getElementById("expValues").value = "balanceado, prioridad_vehicular, prioridad_peatonal";
      }
      state.activePresetOverrides = {};
      document.querySelectorAll(".preset-card").forEach((c) => c.classList.remove("active"));
    });

    document.getElementById("expValues").addEventListener("input", () => {
      document.querySelectorAll(".preset-card").forEach((c) => c.classList.remove("active"));
    });

    const grid = document.getElementById("presetsGrid");
    grid.innerHTML = "";
    for (const p of state.expPresets) {
      const card = document.createElement("div");
      card.className = "preset-card";
      card.innerHTML = `
        <span class="preset-code">${p.code}</span>
        <h4>${p.title}</h4>
        <p>${p.question}</p>
      `;
      card.addEventListener("click", () => {
        document.querySelectorAll(".preset-card").forEach((c) => c.classList.remove("active"));
        card.classList.add("active");
        document.getElementById("expVariable").value = p.variable;
        document.getElementById("expValues").value = p.values.join(", ");
        document.getElementById("expDuration").value = p.duration_s;
        document.getElementById("expSeeds").value = p.n_seeds;
        state.activePresetOverrides = p.extra_overrides || {};
      });
      grid.appendChild(card);
    }
    if (grid.firstChild) grid.firstChild.click();
  }
}

function initExperimentHandlers() {
  document.getElementById("btnRunExp").addEventListener("click", async () => {
    const variable = document.getElementById("expVariable").value;
    const rawVals = document.getElementById("expValues").value.split(",").map((s) => s.trim()).filter(Boolean);
    const values = variable === "signal_preset" ? rawVals : rawVals.map(Number).filter((n) => !Number.isNaN(n));
    if (!values.length) {
      alert("Ingresa al menos un valor válido para comparar.");
      return;
    }

    const rawDur = Number(document.getElementById("expDuration").value);
    const rawSeeds = Number(document.getElementById("expSeeds").value);
    const rawBaseSeed = Number(document.getElementById("expBaseSeed").value);
    const body = {
      variable,
      values,
      duration_s: Number.isFinite(rawDur) && rawDur > 0 ? rawDur : 600,
      n_seeds: Number.isFinite(rawSeeds) && rawSeeds > 0 ? rawSeeds : 2,
      base_seed: Number.isFinite(rawBaseSeed) ? Math.max(0, Math.round(rawBaseSeed)) : 12345,
      extra_overrides: state.activePresetOverrides || {},
      use_current_config: document.getElementById("expUseCurrentCfg").checked,
    };

    const res = await apiPost("/api/experiments/run", body);
    state.expJobId = res.job_id;
    document.getElementById("btnRunExp").disabled = true;
    document.getElementById("btnCancelExp").classList.remove("hidden");
    document.getElementById("expProgressBox").classList.remove("hidden");
    document.getElementById("expProgressFill").style.width = "0%";
    document.getElementById("expProgressText").textContent = `0 / ${res.total}`;

    clearInterval(state.expPollTimer);
    state.expPollTimer = setInterval(async () => {
      try {
        const st = await apiGet(`/api/experiments/status/${state.expJobId}`);
        const pct = st.total > 0 ? (st.done / st.total) * 100 : 0;
        document.getElementById("expProgressFill").style.width = `${pct.toFixed(1)}%`;
        document.getElementById("expProgressText").textContent = `${st.done} / ${st.total} · ${st.message}`;

        if (st.status !== "running") {
          clearInterval(state.expPollTimer);
          document.getElementById("btnRunExp").disabled = false;
          document.getElementById("btnCancelExp").classList.add("hidden");
          if (st.status === "completed" && st.result) {
            state.lastExpResult = st.result;
            renderExperimentResults(st.result);
          } else if (st.error) {
            alert(`Error en experimento: ${st.error}`);
          }
        }
      } catch (err) {
        clearInterval(state.expPollTimer);
        document.getElementById("btnRunExp").disabled = false;
        document.getElementById("btnCancelExp").classList.add("hidden");
        console.warn("Experiment poll error:", err);
      }
    }, 350);
  });

  document.getElementById("btnCancelExp").addEventListener("click", async () => {
    if (state.expJobId) await apiPost(`/api/experiments/cancel/${state.expJobId}`);
  });
}

function fmtMeanStd(obj, digits = 2) {
  if (!obj || obj.mean === null || obj.mean === undefined) return "N/D";
  const m = obj.mean.toFixed(digits);
  if (obj.std && obj.std > 0) return `${m} ± ${obj.std.toFixed(digits)}`;
  return m;
}

function renderExperimentResults(res) {
  document.getElementById("expResultsSection").classList.remove("hidden");
  const scens = res.scenarios || [];
  const labels = scens.map((s) => s.scenario_label);

  const xAxisTitle =
    res.variable === "signal_preset"
      ? "Plan semafórico"
      : res.variable_meta?.label || "Escenario";

  // 1. Concentration metrics across scenarios
  drawBarChart(document.getElementById("chExpConc"), labels, [
    { name: "Orden m", color: "#dc2626", values: scens.map((s) => s.metrics.symmetry_m.mean ?? 0) },
    { name: "Herfindahl H", color: "#059669", values: scens.map((s) => s.metrics.herfindahl.mean ?? 0) },
    { name: "Entropía S_norm", color: "#2563eb", values: scens.map((s) => s.metrics.entropy_norm.mean ?? 0) },
  ], { title: "Concentración y simetría comercial promedio por escenario", xLabel: xAxisTitle, yLabel: "Indicador [-]", yMax: 1.0, showValues: true });

  // 2. Effective purchases per store by scenario
  drawBarChart(
    document.getElementById("chExpPurchases"),
    labels,
    QUADRANTS.map((q) => ({
      name: `Compras ${q}`,
      color: STORE_META[q].color,
      values: scens.map((s) => s.per_store[q].purchases.mean ?? 0),
    })),
    { title: "Compras efectivas promedio por establecimiento", xLabel: xAxisTitle, yLabel: "Compras [cli]", showValues: true }
  );

  // 3. Final market shares (%) by store
  drawBarChart(
    document.getElementById("chExpShares"),
    labels,
    QUADRANTS.map((q) => ({
      name: `% ${q}`,
      color: STORE_META[q].color,
      values: scens.map((s) => (s.per_store[q].market_share.mean ?? 0) * 100),
    })),
    { title: "Participación de mercado por establecimiento [%]", xLabel: xAxisTitle, yLabel: "Cuota [%]", yMax: 100, showValues: true }
  );

  // 4. Individual seed realizations of symmetry order m(t) for the last scenario (or all seeds)
  const palette = ["#2563eb", "#059669", "#d97706", "#dc2626", "#7c3aed", "#0891b2"];
  const seedSeries = [];
  const focusScen = scens[scens.length - 1];
  if (focusScen && focusScen.realizations) {
    focusScen.realizations.slice(0, 6).forEach((r, idx) => {
      seedSeries.push({
        name: `seed=${r.seed} (gana ${r.dominant_store || "empate"})`,
        color: palette[idx % palette.length],
        x: r.series.map((pt) => pt.t),
        y: r.series.map((pt) => pt.m),
      });
    });
  }
  drawLineChart(document.getElementById("chExpSeeds"), seedSeries, {
    title: `Trayectorias individuales de m(t) por semilla (${focusScen?.scenario_label || ""})`,
    xLabel: "Tiempo [s]",
    yLabel: "Orden m",
    yMin: 0,
    yMax: 1,
  });

  // Table
  const tbody = document.querySelector("#tblExpSummary tbody");
  tbody.innerHTML = "";
  for (const s of scens) {
    const m = s.metrics;
    const winStr = Object.entries(s.winner_counts)
      .filter(([, cnt]) => cnt > 0)
      .map(([k, cnt]) => `${k}:${cnt}`)
      .join(" ");
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td><b>${s.scenario_label}</b></td>
      <td class="num">${fmtMeanStd(m.total_choices, 1)}</td>
      <td class="num">${fmtMeanStd(m.total_arrivals, 1)}</td>
      <td class="num"><b>${fmtMeanStd(m.total_purchases, 1)}</b></td>
      <td class="num">${fmtMeanStd(m.total_lost_demand, 1)}</td>
      <td class="num">${fmtMeanStd(m.symmetry_m, 3)}</td>
      <td class="num">${fmtMeanStd(m.herfindahl, 3)}</td>
      <td class="num">${fmtMeanStd(m.entropy_norm, 3)}</td>
      <td class="num">${fmtMeanStd(m.mean_ped_wait_s, 2)}</td>
      <td class="num">${fmtMeanStd(m.mean_veh_speed_mps, 2)}</td>
      <td>${winStr}</td>
    `;
    tbody.appendChild(tr);
  }

  document.getElementById("expParamsDump").textContent = JSON.stringify(
    {
      variable: res.variable,
      duration_s: res.duration_s,
      seeds: res.seeds,
      scenarios: res.scenario_configs.map((c) => ({ label: c.label, value: c.value, arrivals: c.config.arrivals, choice: c.config.choice, signals: c.config.signals, commerce: c.config.commerce })),
    },
    null,
    2
  );
}

// ---------------------------------------------------------------------------
// Theory View (Teoría de la simulación)
// ---------------------------------------------------------------------------
async function loadTheoryCards() {
  if (state.theoryLoaded) return;
  const data = await apiGet("/api/theory");
  state.theoryData = data;
  state.theoryLoaded = true;

  if (data.intro) {
    const introEl = document.getElementById("theoryIntroText");
    if (introEl) introEl.textContent = data.intro;
  }

  const jumpBar = document.getElementById("theoryJumpBar");
  const grid = document.getElementById("theoryGrid");
  jumpBar.innerHTML = "";
  grid.innerHTML = "";

  for (const card of data.cards) {
    const jBtn = document.createElement("button");
    jBtn.className = "theory-jump-btn";
    jBtn.textContent = `${card.number} · ${card.title.split("(")[0].trim()}`;
    jBtn.addEventListener("click", () => {
      document.getElementById(`th-card-${card.id}`).scrollIntoView({ behavior: "smooth", block: "start" });
    });
    jumpBar.appendChild(jBtn);

    const interpItems = card.interpretation || card.represents || [];
    const contribText = card.contribution || card.purpose || "";

    const el = document.createElement("article");
    el.className = "theory-card";
    el.id = `th-card-${card.id}`;
    el.innerHTML = `
      <div class="theory-card-head">
        <div>
          <span class="theory-num">${card.number}</span>
          <span class="theory-tag">${card.tag}</span>
          <h3>${card.title}</h3>
        </div>
      </div>
      <div class="eq-box">
        <div class="eq-label">Fundamento matemático</div>
        ${card.equation_html}
      </div>
      <div class="theory-blocks">
        <div class="t-block">
          <h4>Interpretación</h4>
          <ul>${interpItems.map((r) => `<li>${r}</li>`).join("")}</ul>
        </div>
        <div class="t-block t-block-contrib">
          <h4>Aporte a ThermoCity</h4>
          <p>${contribText}</p>
          <div class="t-observed-chip"><b>En el laboratorio:</b> ${card.observed}</div>
        </div>
      </div>
      <div class="theory-calc" id="calc-${card.id}">
        <div class="theory-calc-controls" id="calc-ctrls-${card.id}"></div>
        <div class="theory-calc-summary" id="calc-sum-${card.id}"></div>
        <canvas id="calc-cv-${card.id}" height="175"></canvas>
      </div>
      <div class="theory-refs">
        <b>Referencias:</b> ${card.references.join(" · ")}
      </div>
    `;
    grid.appendChild(el);
    initTheoryCalculator(card, data.defaults[card.interactive_kind]);
  }

  const notesBox = document.getElementById("theoryNotesList");
  notesBox.innerHTML = (data.notes || [])
    .map((n) => `<div class="note-item"><b>${n.topic}:</b> ${n.detail}</div>`)
    .join("");
}

function renderTheoryPlot(kind, res, canvasEl, sumEl) {
  state.theoryPlotCache[kind] = { res, canvasEl, sumEl };
  sumEl.textContent = res.summary || "";
  if (kind === "poisson") {
    drawBarChart(canvasEl, res.x1.map(String), [{ name: "P(N=k)", color: "#2563eb", values: res.y1 }], {
      title: "Distribución Poisson P(N = k) en Δt", xLabel: "Llegadas k", yLabel: "Probabilidad", height: 185,
    });
  } else if (kind === "idm") {
    drawLineChart(canvasEl, [{ name: "q(k) [veh/h]", color: "#059669", x: res.k_veh_km, y: res.q_veh_h }], {
      title: "Diagrama fundamental IDM estacionario q(k)", xLabel: "Densidad k [veh/km]", yLabel: "Flujo [veh/h]", height: 185,
    });
  } else if (kind === "social_force") {
    drawLineChart(canvasEl, [{ name: "f_ij(d)", color: "#dc2626", x: res.d_m, y: res.f_mps2 }], {
      title: "Perfil radial de repulsión interpersonal", xLabel: "Distancia d_ij [m]", yLabel: "f [m/s²]", vLine: res.r_ij, height: 185,
    });
  } else if (kind === "gaps") {
    drawLineChart(canvasEl, [{ name: "P_acc(g | i)", color: "#2563eb", x: res.g_s, y: res.p_acc }], {
      title: "Probabilidad logística de cruce (0 por debajo de t_feas)", xLabel: "Brecha g [s]", yLabel: "P_acc", vLine: res.t_feas, yMin: 0, yMax: 1, height: 185,
    });
  } else if (kind === "logit") {
    drawLineChart(canvasEl, [{ name: "P(j | i)", color: "#2563eb", x: res.betas, y: res.probs }], {
      title: "Elección Logit frente a β", xLabel: "β [s⁻¹]", yLabel: "P(j | i)", hLine: 0.5, yMin: 0, yMax: 1, height: 185,
    });
  } else if (kind === "mm1k") {
    drawLineChart(canvasEl, [{ name: "P_block = π_K", color: "#dc2626", x: res.rhos, y: res.p_blocks }], {
      title: "Probabilidad de rechazo en cola M/M/1/K", xLabel: "Intensidad ρ = λ/μ", yLabel: "P_block", vLine: 1.0, yMin: 0, yMax: 1, height: 185,
    });
  } else if (kind === "economy") {
    const ser = (res.w_trajectories || []).map((ys, idx) => ({
      name: `w_${QUADRANTS[idx]}`,
      color: STORE_META[QUADRANTS[idx]].color,
      x: res.t_s,
      y: ys,
    }));
    drawLineChart(canvasEl, ser, {
      title: "Perturbación transversal alrededor de w* (modelo reducido)", xLabel: "t [s]", yLabel: "w_j(t)", hLine: res.w_star, height: 185,
    });
  } else if (kind === "concentration") {
    drawLineChart(canvasEl, [
      { name: "S_norm", color: "#2563eb", x: res.alpha, y: res.s_norm },
      { name: "H", color: "#059669", x: res.alpha, y: res.herfindahl },
      { name: "m", color: "#dc2626", x: res.alpha, y: res.m_order },
    ], { title: "Relación entre S_norm, H y m (uniforme → monopolio)", xLabel: "Sesgo α", yLabel: "Valor", yMin: 0, yMax: 1, height: 185 });
  }
}

function initTheoryCalculator(card, initialRes) {
  const kind = card.interactive_kind;
  const ctrlsEl = document.getElementById(`calc-ctrls-${card.id}`);
  const sumEl = document.getElementById(`calc-sum-${card.id}`);
  const cvEl = document.getElementById(`calc-cv-${card.id}`);

  const specs = {
    poisson: [
      { key: "lam", label: "λ [ag/s]", min: 0.02, max: 0.8, step: 0.02, val: 0.10 },
      { key: "dt", label: "Δt [s]", min: 0.5, max: 10, step: 0.5, val: 2.0 },
    ],
    idm: [
      { key: "v0", label: "v⁰ [m/s]", min: 8.0, max: 13.9, step: 0.2, val: 11.1 },
      { key: "T", label: "T [s]", min: 0.5, max: 3.0, step: 0.1, val: 1.2 },
    ],
    social_force: [
      { key: "amp", label: "A_soc [m/s²]", min: 0.5, max: 8.0, step: 0.5, val: 2.0 },
      { key: "range", label: "B_soc [m]", min: 0.1, max: 0.8, step: 0.05, val: 0.30 },
    ],
    gaps: [
      { key: "ped_v0", label: "v₀ peat [m/s]", min: 0.8, max: 1.8, step: 0.05, val: 1.3 },
      { key: "h", label: "h_i [s]", min: 0.2, max: 2.5, step: 0.1, val: 1.0 },
    ],
    logit: [
      { key: "w_ratio", label: "w_j", min: 0.3, max: 3.5, step: 0.1, val: 1.5 },
      { key: "delta_c", label: "ΔC [s]", min: -40, max: 40, step: 2, val: 15 },
      { key: "a", label: "a", min: 0, max: 2.5, step: 0.1, val: 1.0 },
    ],
    mm1k: [
      { key: "w", label: "w_j", min: 0.3, max: 3.0, step: 0.1, val: 1.0 },
      { key: "lam", label: "λ_j [cli/s]", min: 0.01, max: 0.25, step: 0.01, val: 0.05 },
    ],
    economy: [
      { key: "lam", label: "Λ [cli/s]", min: 0.06, max: 0.50, step: 0.02, val: 0.20 },
      { key: "a", label: "a", min: 0.2, max: 2.2, step: 0.05, val: 1.2 },
    ],
    concentration: [],
  }[kind] || [];

  const params = {};
  for (const sp of specs) {
    params[sp.key] = sp.val;
    const wrap = document.createElement("label");
    wrap.innerHTML = `${sp.label}: <input type="range" min="${sp.min}" max="${sp.max}" step="${sp.step}" value="${sp.val}" /> <span>${sp.val}</span>`;
    const inp = wrap.querySelector("input");
    const span = wrap.querySelector("span");
    inp.addEventListener("input", async () => {
      params[sp.key] = Number(inp.value);
      span.textContent = inp.value;
      const calcRes = await apiPost("/api/theory/calc", { kind, params });
      renderTheoryPlot(kind, calcRes, cvEl, sumEl);
    });
    ctrlsEl.appendChild(wrap);
  }

  renderTheoryPlot(kind, initialRes, cvEl, sumEl);
}

// ---------------------------------------------------------------------------
// Bootstrap
// ---------------------------------------------------------------------------
window.addEventListener("resize", () => {
  renderer.resize();
  if (state.activeTab === "analysis") refreshAnalysisCharts();
  if (state.activeTab === "experiments" && state.lastExpResult) renderExperimentResults(state.lastExpResult);
  if (state.activeTab === "theory") {
    for (const [kind, item] of Object.entries(state.theoryPlotCache)) {
      renderTheoryPlot(kind, item.res, item.canvasEl, item.sumEl);
    }
  }
});

document.getElementById("btnRefreshAnalysis").addEventListener("click", refreshAnalysisCharts);
document.getElementById("selSavedRun").addEventListener("change", refreshAnalysisCharts);

initTabs();
bindControlInputs();
initExperimentHandlers();
loadSavedRunsList();
connectWebSocket();
