/**
 * ThermoCity Lab — Renderizador 2D ortogonal en HTML Canvas 2D (60 FPS).
 * - Capa estática pre-renderizada en canvas offscreen (cero re-dibujo de pavimento/aceras por frame).
 * - Interpolación visual lineal entre instantáneas reales del motor físico (sin alterar la física).
 * - Vista cenital fija con zoom y desplazamiento opcionales.
 */

export const STORE_META = {
  NW: { name: "Café Norte", short: "NW", color: "#2563eb", light: "rgba(37, 99, 235, 0.14)", border: "#1d4ed8" },
  NE: { name: "Mercado Este", short: "NE", color: "#059669", light: "rgba(5, 150, 105, 0.14)", border: "#047857" },
  SE: { name: "Librería Sur", short: "SE", color: "#d97706", light: "rgba(217, 119, 6, 0.14)", border: "#b45309" },
  SW: { name: "Panadería Oeste", short: "SW", color: "#dc2626", light: "rgba(220, 38, 38, 0.14)", border: "#b91c1c" },
};

const CAR_PALETTE = [
  "#3b82f6", // azul acero
  "#0ea5e9", // celeste
  "#6366f1", // índigo
  "#14b8a6", // turquesa
  "#f97316", // naranja
  "#eab308", // ocre
  "#ec4899", // magenta suave
  "#94a3b8", // plata
];

const PED_STATE_COLORS = {
  walking: "#2563eb",
  waiting_signal: "#f59e0b",
  waiting_gap: "#ea580c",
  crossing: "#10b981",
  exiting: "#64748b",
};

function clamp(v, lo, hi) {
  return v < lo ? lo : v > hi ? hi : v;
}

function drawRoundedRect(ctx, x, y, w, h, r) {
  const rad = Math.min(r, Math.abs(w) * 0.5, Math.abs(h) * 0.5);
  ctx.beginPath();
  ctx.moveTo(x + rad, y);
  ctx.lineTo(x + w - rad, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rad);
  ctx.lineTo(x + w, y + h - rad);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
  ctx.lineTo(x + rad, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rad);
  ctx.lineTo(x, y + rad);
  ctx.quadraticCurveTo(x, y, x + rad, y);
  ctx.closePath();
}

export class IntersectionRenderer {
  constructor(canvas, onHoverCallback) {
    this.canvas = canvas;
    this.ctx = canvas.getContext("2d", { alpha: false });
    this.staticCanvas = document.createElement("canvas");
    this.staticCtx = this.staticCanvas.getContext("2d", { alpha: false });

    this.geometry = null;
    this.prevFrame = null;
    this.currFrame = null;
    this.prevIndex = { vehicles: new Map(), pedestrians: new Map() };
    this.lastFrameTimestamp = performance.now();
    this.interpDurationMs = 50;

    // Camera state (fixed top-down orthogonal, default view covers [-38, +38] m so midblock + intersection fill screen)
    this.viewHalfSpanM = 38.0;
    this.centerX = 0.0;
    this.centerY = 0.0;
    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.widthCss = 800;
    this.heightCss = 600;
    this.staticDirty = true;

    // Display options
    this.options = {
      showArrows: true,
      showWaitingZones: true,
      showDestBadges: true,
      colorVehiclesBySpeed: false,
      densityOverlay: null, // { species, domain_min, domain_max, resolution_m, max_density, density }
    };

    // Performance telemetry
    this.fps = 0;
    this.avgRenderMs = 0;
    this._frameCounter = 0;
    this._fpsWindowStart = performance.now();

    // Interaction state
    this.isDragging = false;
    this.dragStart = null;
    this.mouseScreen = null;
    this.onHover = onHoverCallback || null;

    this._bindEvents();
    this.resize();
  }

  _bindEvents() {
    this.canvas.addEventListener("wheel", (e) => {
      e.preventDefault();
      const factor = e.deltaY > 0 ? 1.12 : 0.89;
      this.zoomBy(factor, e.offsetX, e.offsetY);
    }, { passive: false });

    this.canvas.addEventListener("mousedown", (e) => {
      this.isDragging = true;
      this.dragStart = { x: e.clientX, y: e.clientY, cx: this.centerX, cy: this.centerY };
      this.canvas.style.cursor = "grabbing";
    });

    window.addEventListener("mousemove", (e) => {
      if (this.isDragging && this.dragStart) {
        const pxPerM = this._pixelsPerMeter();
        const dxM = (e.clientX - this.dragStart.x) / pxPerM;
        const dyM = (e.clientY - this.dragStart.y) / pxPerM;
        const maxPan = this.geometry ? this.geometry.arm_length_m * 0.85 : 55;
        this.centerX = clamp(this.dragStart.cx - dxM, -maxPan, maxPan);
        this.centerY = clamp(this.dragStart.cy + dyM, -maxPan, maxPan);
        this.staticDirty = true;
      }
    });

    window.addEventListener("mouseup", () => {
      if (this.isDragging) {
        this.isDragging = false;
        this.dragStart = null;
        this.canvas.style.cursor = "grab";
      }
    });

    this.canvas.addEventListener("mousemove", (e) => {
      this.mouseScreen = { x: e.offsetX, y: e.offsetY };
      if (!this.isDragging) this._emitHover();
    });

    this.canvas.addEventListener("mouseleave", () => {
      this.mouseScreen = null;
      if (this.onHover) this.onHover(null);
    });
  }

  resize() {
    const rect = this.canvas.parentElement ? this.canvas.parentElement.getBoundingClientRect() : this.canvas.getBoundingClientRect();
    const w = Math.max(320, Math.floor(rect.width));
    const h = Math.max(320, Math.floor(rect.height));
    if (w === this.widthCss && h === this.heightCss && !this.staticDirty) return;

    this.dpr = Math.min(window.devicePixelRatio || 1, 2);
    this.widthCss = w;
    this.heightCss = h;
    this.canvas.width = Math.floor(w * this.dpr);
    this.canvas.height = Math.floor(h * this.dpr);
    this.canvas.style.width = `${w}px`;
    this.canvas.style.height = `${h}px`;

    this.staticCanvas.width = this.canvas.width;
    this.staticCanvas.height = this.canvas.height;
    this.staticDirty = true;
  }

  _pixelsPerMeter() {
    const minDim = Math.min(this.widthCss, this.heightCss);
    return minDim / (2.0 * this.viewHalfSpanM);
  }

  worldToScreen(wx, wy) {
    const pxPerM = this._pixelsPerMeter();
    const sx = this.widthCss * 0.5 + (wx - this.centerX) * pxPerM;
    const sy = this.heightCss * 0.5 - (wy - this.centerY) * pxPerM;
    return [sx, sy];
  }

  screenToWorld(sx, sy) {
    const pxPerM = this._pixelsPerMeter();
    const wx = this.centerX + (sx - this.widthCss * 0.5) / pxPerM;
    const wy = this.centerY - (sy - this.heightCss * 0.5) / pxPerM;
    return [wx, wy];
  }

  zoomBy(factor, anchorSx = null, anchorSy = null) {
    const minSpan = 14.0;
    const maxSpan = this.geometry ? this.geometry.arm_length_m * 1.08 : 65.0;
    let beforeWorld = null;
    if (anchorSx !== null && anchorSy !== null) {
      beforeWorld = this.screenToWorld(anchorSx, anchorSy);
    }
    this.viewHalfSpanM = clamp(this.viewHalfSpanM * factor, minSpan, maxSpan);
    if (beforeWorld !== null) {
      const pxPerM = this._pixelsPerMeter();
      this.centerX = beforeWorld[0] - (anchorSx - this.widthCss * 0.5) / pxPerM;
      this.centerY = beforeWorld[1] + (anchorSy - this.heightCss * 0.5) / pxPerM;
      const maxPan = this.geometry ? this.geometry.arm_length_m * 0.85 : 55;
      this.centerX = clamp(this.centerX, -maxPan, maxPan);
      this.centerY = clamp(this.centerY, -maxPan, maxPan);
    }
    this.staticDirty = true;
  }

  setFocusPreset(mode) {
    this.centerX = 0.0;
    this.centerY = 0.0;
    if (mode === "intersection") {
      this.viewHalfSpanM = 20.0;
    } else if (mode === "full") {
      this.viewHalfSpanM = this.geometry ? this.geometry.arm_length_m * 1.03 : 62.0;
    } else {
      this.viewHalfSpanM = 38.0;
    }
    this.staticDirty = true;
  }

  setGeometry(geom) {
    this.geometry = geom;
    this.staticDirty = true;
  }

  setOptions(partial) {
    Object.assign(this.options, partial);
    if ("showArrows" in partial || "showWaitingZones" in partial) {
      this.staticDirty = true;
    }
  }

  pushFrame(frame) {
    const now = performance.now();
    if (this.currFrame) {
      this.prevFrame = this.currFrame;
      this.prevIndex.vehicles.clear();
      for (let i = 0; i < this.prevFrame.vehicles.length; i++) {
        const v = this.prevFrame.vehicles[i];
        this.prevIndex.vehicles.set(v.id, v);
      }
      this.prevIndex.pedestrians.clear();
      for (let i = 0; i < this.prevFrame.pedestrians.length; i++) {
        const p = this.prevFrame.pedestrians[i];
        this.prevIndex.pedestrians.set(p.id, p);
      }
    }
    this.currFrame = frame;
    this.lastFrameTimestamp = now;
    const wallMs = frame.perf && frame.perf.wall_interval_ms ? frame.perf.wall_interval_ms : 50;
    this.interpDurationMs = Math.max(16, wallMs);
  }

  _rebuildStaticLayer() {
    const ctx = this.staticCtx;
    const g = this.geometry;
    ctx.save();
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);

    // 1. Clean urban grass/plaza backdrop
    ctx.fillStyle = "#dce5de";
    ctx.fillRect(0, 0, this.widthCss, this.heightCss);

    if (!g) {
      ctx.restore();
      this.staticDirty = false;
      return;
    }

    const pxPerM = this._pixelsPerMeter();
    ctx.translate(this.widthCss * 0.5 - this.centerX * pxPerM, this.heightCss * 0.5 + this.centerY * pxPerM);
    ctx.scale(pxPerM, -pxPerM); // Mathematical world coordinates (+y up)

    const arm = g.arm_length_m;
    const rh = g.road_half_width_m;
    const osw = g.outer_sidewalk_m;
    const lw = g.lane_width_m;

    // Subtle urban block plazas behind the 4 corners
    ctx.fillStyle = "#d2dcd5";
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      const x0 = sx > 0 ? osw : -arm;
      const y0 = sy > 0 ? osw : -arm;
      ctx.fillRect(x0, y0, arm - osw, arm - osw);
    }

    // Subtle grid lines in park/plaza areas (every 10 m)
    ctx.strokeStyle = "rgba(100, 116, 139, 0.12)";
    ctx.lineWidth = 1 / pxPerM;
    for (let m = -60; m <= 60; m += 10) {
      if (Math.abs(m) < osw) continue;
      ctx.beginPath();
      ctx.moveTo(m, -arm);
      ctx.lineTo(m, -osw);
      ctx.moveTo(m, osw);
      ctx.lineTo(m, arm);
      ctx.moveTo(-arm, m);
      ctx.lineTo(-osw, m);
      ctx.moveTo(osw, m);
      ctx.lineTo(arm, m);
      ctx.stroke();
    }

    // 2. Sidewalk L-corridors
    ctx.fillStyle = "#e6e9ee";
    ctx.strokeStyle = "#94a3b8";
    ctx.lineWidth = 1.2 / pxPerM;
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      const vx0 = sx > 0 ? rh : -osw;
      const vy0 = sy > 0 ? rh : -arm;
      ctx.fillRect(vx0, vy0, osw - rh, arm - rh);
      const hx0 = sx > 0 ? rh : -arm;
      const hy0 = sy > 0 ? rh : -osw;
      ctx.fillRect(hx0, hy0, arm - rh, osw - rh);

      // Building corner curb line
      ctx.beginPath();
      ctx.moveTo(sx * osw, sy * arm);
      ctx.lineTo(sx * osw, sy * osw);
      ctx.lineTo(sx * arm, sy * osw);
      ctx.stroke();
    }

    // 3. Asphalt roadways
    ctx.fillStyle = "#2b3340";
    ctx.fillRect(-rh, -arm, 2 * rh, 2 * arm);
    ctx.fillRect(-arm, -rh, 2 * arm, 2 * rh);

    // Subtle curb highlights along asphalt edges
    ctx.strokeStyle = "#cbd5e1";
    ctx.lineWidth = 1.6 / pxPerM;
    for (const sgn of [-1, 1]) {
      ctx.beginPath();
      ctx.moveTo(sgn * rh, -arm);
      ctx.lineTo(sgn * rh, -rh);
      ctx.moveTo(sgn * rh, rh);
      ctx.lineTo(sgn * rh, arm);
      ctx.moveTo(-arm, sgn * rh);
      ctx.lineTo(-rh, sgn * rh);
      ctx.moveTo(rh, sgn * rh);
      ctx.lineTo(arm, sgn * rh);
      ctx.stroke();
    }

    // Yellow double centerlines separating opposing lanes
    const sep = 0.08;
    ctx.strokeStyle = "#eab308";
    ctx.lineWidth = 0.10;
    for (const off of [-sep, sep]) {
      // North & South arms
      ctx.beginPath();
      ctx.moveTo(off, rh + g.crosswalk_width_m + 0.5);
      ctx.lineTo(off, arm);
      ctx.moveTo(off, -(rh + g.crosswalk_width_m + 0.5));
      ctx.lineTo(off, -arm);
      // East & West arms
      ctx.moveTo(rh + g.crosswalk_width_m + 0.5, off);
      ctx.lineTo(arm, off);
      ctx.moveTo(-(rh + g.crosswalk_width_m + 0.5), off);
      ctx.lineTo(-arm, off);
      ctx.stroke();
    }

    // 4. Directional lane arrows painted on asphalt
    if (this.options.showArrows) {
      ctx.fillStyle = "rgba(226, 232, 240, 0.36)";
      const arrowPositions = [11, 22, 40, 52];
      const halfL = lw * 0.5;
      for (const d of arrowPositions) {
        this._drawLaneArrow(ctx, halfL, -d, 0, 1);   // NB inbound
        this._drawLaneArrow(ctx, halfL, d, 0, 1);    // NB outbound
        this._drawLaneArrow(ctx, -halfL, d, 0, -1);  // SB inbound
        this._drawLaneArrow(ctx, -halfL, -d, 0, -1); // SB outbound
        this._drawLaneArrow(ctx, -d, -halfL, 1, 0);  // EB inbound
        this._drawLaneArrow(ctx, d, -halfL, 1, 0);   // EB outbound
        this._drawLaneArrow(ctx, d, halfL, -1, 0);   // WB inbound
        this._drawLaneArrow(ctx, -d, halfL, -1, 0);  // WB outbound
      }
    }

    // 5. Crossings: zebra crosswalks + midblock desire lines + curb waiting zones
    for (const cid of Object.keys(g.crossings)) {
      const c = g.crossings[cid];
      const hw = c.width_m * 0.5;
      if (c.kind === "signalized") {
        // Zebra stripes
        ctx.fillStyle = "rgba(248, 250, 252, 0.85)";
        if (c.axis === "NS") {
          const yC = c.a[1];
          const nStripes = 6;
          const stepX = (2 * rh) / (nStripes * 2);
          for (let i = 0; i < nStripes; i++) {
            const sx = -rh + stepX * 0.5 + i * stepX * 2;
            ctx.fillRect(sx, yC - hw + 0.15, stepX * 0.95, c.width_m - 0.30);
          }
        } else {
          const xC = c.a[0];
          const nStripes = 6;
          const stepY = (2 * rh) / (nStripes * 2);
          for (let i = 0; i < nStripes; i++) {
            const sy = -rh + stepY * 0.5 + i * stepY * 2;
            ctx.fillRect(xC - hw + 0.15, sy, c.width_m - 0.30, stepY * 0.95);
          }
        }
        if (this.options.showWaitingZones) {
          this._drawWaitingPads(ctx, c, "rgba(59, 130, 246, 0.20)", "#3b82f6");
        }
      } else {
        // Midblock desire line crossing (amber dashed corridor)
        ctx.fillStyle = "rgba(245, 158, 11, 0.16)";
        ctx.strokeStyle = "rgba(251, 191, 36, 0.75)";
        ctx.lineWidth = 0.12;
        ctx.setLineDash([0.45, 0.35]);
        if (c.axis === "NS") {
          const yC = c.a[1];
          ctx.fillRect(-rh, yC - hw, 2 * rh, c.width_m);
          ctx.strokeRect(-rh, yC - hw, 2 * rh, c.width_m);
        } else {
          const xC = c.a[0];
          ctx.fillRect(xC - hw, -rh, c.width_m, 2 * rh);
          ctx.strokeRect(xC - hw, -rh, c.width_m, 2 * rh);
        }
        ctx.setLineDash([]);
        if (this.options.showWaitingZones) {
          this._drawWaitingPads(ctx, c, "rgba(245, 158, 11, 0.22)", "#d97706");
        }
      }
    }

    // 6. Store architectural pads (base lots; dynamic w_j zone & queue rendered in live pass)
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const meta = STORE_META[q];
      const sx = q === "NE" || q === "SE" ? 1 : -1;
      const sy = q === "NW" || q === "NE" ? 1 : -1;
      const bx0 = sx > 0 ? osw + 0.4 : -(osw + 10.6);
      const by0 = sy > 0 ? osw + 0.4 : -(osw + 10.6);
      const bSize = 10.2;

      // Ground lot slab
      ctx.fillStyle = "#f8fafc";
      ctx.strokeStyle = "#cbd5e1";
      ctx.lineWidth = 0.16;
      ctx.fillRect(bx0, by0, bSize, bSize);
      ctx.strokeRect(bx0, by0, bSize, bSize);

      // Storefront entrance doormat facing corner sidewalk
      const doorX = sx > 0 ? bx0 - 0.1 : bx0 + bSize - 1.6;
      const doorY = sy > 0 ? by0 - 0.1 : by0 + bSize - 1.6;
      ctx.fillStyle = meta.color;
      ctx.fillRect(doorX, doorY, 1.7, 1.7);
    }

    // Portal markers at arm ends (visible when zoomed out)
    ctx.fillStyle = "#475569";
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const pt = g.portals[q].pos;
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], 0.55, 0, Math.PI * 2);
      ctx.fill();
    }

    ctx.restore();
    this.staticDirty = false;
  }

  _drawLaneArrow(ctx, x, y, dx, dy) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(Math.atan2(dy, dx));
    ctx.beginPath();
    ctx.moveTo(1.2, 0);
    ctx.lineTo(0.2, 0.55);
    ctx.lineTo(0.2, 0.20);
    ctx.lineTo(-1.1, 0.20);
    ctx.lineTo(-1.1, -0.20);
    ctx.lineTo(0.2, -0.20);
    ctx.lineTo(0.2, -0.55);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  _drawWaitingPads(ctx, c, fill, stroke) {
    const hw = c.width_m * 0.5;
    const padDepth = 0.85;
    ctx.fillStyle = fill;
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 0.08;
    if (c.axis === "NS") {
      const y0 = c.a[1] - hw;
      ctx.fillRect(c.a[0] - padDepth, y0, padDepth, c.width_m);
      ctx.fillRect(c.b[0], y0, padDepth, c.width_m);
      ctx.strokeRect(c.a[0] - padDepth, y0, padDepth, c.width_m);
      ctx.strokeRect(c.b[0], y0, padDepth, c.width_m);
    } else {
      const x0 = c.a[0] - hw;
      ctx.fillRect(x0, c.a[1], c.width_m, padDepth);
      ctx.fillRect(x0, c.b[1] - padDepth, c.width_m, padDepth);
      ctx.strokeRect(x0, c.a[1], c.width_m, padDepth);
      ctx.strokeRect(x0, c.b[1] - padDepth, c.width_m, padDepth);
    }
  }

  render(nowMs) {
    this.resize();
    if (this.staticDirty) {
      this._rebuildStaticLayer();
    }

    const tStart = performance.now();
    const ctx = this.ctx;

    // Blit pre-rendered static intersection layer
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.drawImage(this.staticCanvas, 0, 0);

    const g = this.geometry;
    const frame = this.currFrame;
    if (!g || !frame) {
      this._recordFramePerf(performance.now() - tStart, nowMs);
      return;
    }

    const pxPerM = this._pixelsPerMeter();
    ctx.save();
    ctx.setTransform(this.dpr, 0, 0, this.dpr, 0, 0);
    ctx.translate(this.widthCss * 0.5 - this.centerX * pxPerM, this.heightCss * 0.5 + this.centerY * pxPerM);
    ctx.scale(pxPerM, -pxPerM);

    // Optional spatial density heatmap overlay
    if (this.options.densityOverlay) {
      this._drawDensityOverlay(ctx, this.options.densityOverlay);
    }

    // 1. Live signals (stop lines, crosswalk beacons, corner signal posts)
    this._drawSignals(ctx, g, frame.signal);

    // 2. Establishments dynamic economic state (area indicator w_j, queue slots, status)
    this._drawEstablishments(ctx, g, frame.establishments, pxPerM);

    // Compute interpolation factor alpha in [0, 1] between prevFrame and currFrame
    let alpha = 1.0;
    if (frame.running && this.prevFrame) {
      alpha = clamp((nowMs - this.lastFrameTimestamp) / this.interpDurationMs, 0.0, 1.0);
    }

    // 3. Vehicles (top-down cars with brake lights)
    this._drawVehicles(ctx, frame.vehicles, alpha, pxPerM);

    // 4. Pedestrians (individual top-down people)
    this._drawPedestrians(ctx, frame.pedestrians, alpha, pxPerM);

    ctx.restore();

    // Update hover tooltip continuously if cursor over canvas
    if (this.mouseScreen && !this.isDragging) {
      this._emitHover();
    }

    this._recordFramePerf(performance.now() - tStart, nowMs);
  }

  _drawDensityOverlay(ctx, overlay) {
    const grid = overlay.density;
    if (!grid || !grid.length || overlay.max_density <= 0) return;
    const res = overlay.resolution_m;
    const dMin = overlay.domain_min;
    const maxD = overlay.max_density;
    const isVeh = overlay.species === "vehicles";
    for (let iy = 0; iy < grid.length; iy++) {
      const row = grid[iy];
      const y = dMin + iy * res;
      for (let ix = 0; ix < row.length; ix++) {
        const val = row[ix];
        if (val < maxD * 0.03) continue;
        const norm = clamp(val / maxD, 0, 1);
        ctx.fillStyle = isVeh
          ? `rgba(239, 68, 68, ${(0.12 + 0.58 * norm).toFixed(3)})`
          : `rgba(37, 99, 235, ${(0.12 + 0.58 * norm).toFixed(3)})`;
        ctx.fillRect(dMin + ix * res, y, res, res);
      }
    }
  }

  _drawSignals(ctx, g, sig) {
    const rh = g.road_half_width_m;
    const osw = g.outer_sidewalk_m;
    const stopOff = g.stop_line_offset_m;
    const phase = sig.phase;
    const isClear = phase.includes("CLEARANCE");

    const stopColor = (green) => {
      if (green) return "#22c55e";
      return isClear ? "#f59e0b" : "#ef4444";
    };

    // Stop lines
    ctx.lineWidth = 0.34;
    const lines = [
      ["NB", 0, rh, -stopOff, -stopOff],
      ["SB", -rh, 0, stopOff, stopOff],
      ["EB", -stopOff, -stopOff, -rh, 0],
      ["WB", stopOff, stopOff, 0, rh],
    ];
    for (const [lid, x0, x1, y0, y1] of lines) {
      ctx.strokeStyle = stopColor(sig.lane_green[lid]);
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }

    // Pedestrian crosswalk beacon dots at the 4 corners
    const pedGreen = !!sig.ped_green;
    const pedColor = pedGreen ? "#10b981" : (phase === "PED_CLEARANCE" ? "#f59e0b" : "#ef4444");
    const cwCenter = rh + g.crosswalk_width_m * 0.5;
    const pedBeacons = [
      [-rh - 0.35, cwCenter],
      [rh + 0.35, -cwCenter],
      [cwCenter, rh + 0.35],
      [-cwCenter, -rh - 0.35],
    ];
    for (const [bx, by] of pedBeacons) {
      ctx.fillStyle = "#0f172a";
      ctx.beginPath();
      ctx.arc(bx, by, 0.38, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = pedColor;
      ctx.beginPath();
      ctx.arc(bx, by, 0.25, 0, Math.PI * 2);
      ctx.fill();
    }

    // 4 Corner Traffic Signal Heads (showing NS & EW lights)
    const nsColor = sig.lane_green.NB ? "#22c55e" : (phase === "NS_CLEARANCE" ? "#f59e0b" : "#ef4444");
    const ewColor = sig.lane_green.EB ? "#22c55e" : (phase === "EW_CLEARANCE" ? "#f59e0b" : "#ef4444");

    const posts = [
      [-rh - 0.65, rh + 0.65],
      [rh + 0.65, rh + 0.65],
      [rh + 0.65, -rh - 0.65],
      [-rh - 0.65, -rh - 0.65],
    ];
    for (const [px, py] of posts) {
      ctx.fillStyle = "#0f172a";
      ctx.beginPath();
      ctx.arc(px, py, 0.52, 0, Math.PI * 2);
      ctx.fill();
      // Left half NS, right half EW
      ctx.fillStyle = nsColor;
      ctx.beginPath();
      ctx.arc(px - 0.18, py, 0.16, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = ewColor;
      ctx.beginPath();
      ctx.arc(px + 0.18, py, 0.16, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  _drawEstablishments(ctx, g, establishments, pxPerM) {
    const osw = g.outer_sidewalk_m;

    for (const q of ["NW", "NE", "SE", "SW"]) {
      const est = establishments[q];
      if (!est) continue;
      const meta = STORE_META[q];
      const sx = q === "NE" || q === "SE" ? 1 : -1;
      const sy = q === "NW" || q === "NE" ? 1 : -1;

      const bx0 = sx > 0 ? osw + 0.4 : -(osw + 10.6);
      const by0 = sy > 0 ? osw + 0.4 : -(osw + 10.6);
      const bSize = 10.2;

      // 1. Economic area scale ring/footprint (proportional to sqrt(w_j), visually bounded inside lot)
      const areaSide = clamp(6.8 * Math.sqrt(Math.max(0.05, est.w)), 2.5, 16.0);
      const ax0 = sx > 0 ? osw + 0.4 : -(osw + 0.4 + areaSide);
      const ay0 = sy > 0 ? osw + 0.4 : -(osw + 0.4 + areaSide);

      ctx.fillStyle = est.open ? meta.light : "rgba(100, 116, 139, 0.14)";
      ctx.strokeStyle = est.open ? meta.color : "#64748b";
      ctx.lineWidth = 0.18;
      ctx.fillRect(ax0, ay0, areaSide, areaSide);
      ctx.strokeRect(ax0, ay0, areaSide, areaSide);

      // 2. Store building body (fixed core architectural shape so text/queues stay readable)
      ctx.fillStyle = est.open ? "#ffffff" : "#e2e8f0";
      ctx.strokeStyle = est.open ? meta.border : "#94a3b8";
      ctx.lineWidth = 0.22;
      ctx.fillRect(bx0 + 0.6, by0 + 0.6, bSize - 1.2, bSize - 1.2);
      ctx.strokeRect(bx0 + 0.6, by0 + 0.6, bSize - 1.2, bSize - 1.2);

      // Storefront awning strip on the corner-facing edge
      ctx.fillStyle = est.open ? meta.color : "#64748b";
      const awningY = sy > 0 ? by0 + 0.6 : by0 + bSize - 1.9;
      ctx.fillRect(bx0 + 0.6, awningY, bSize - 1.2, 1.3);

      // Queue slots indicator along storefront
      const cap = Math.max(1, est.cap);
      const occ = est.occ;
      const ratio = clamp(occ / cap, 0, 1);
      const barW = bSize - 2.0;
      const barX = bx0 + 1.0;
      const barY = sy > 0 ? by0 + 2.3 : by0 + bSize - 2.9;

      ctx.fillStyle = "#e2e8f0";
      ctx.fillRect(barX, barY, barW, 0.65);
      ctx.fillStyle = ratio > 0.85 ? "#ef4444" : ratio > 0.5 ? "#f59e0b" : meta.color;
      ctx.fillRect(barX, barY, barW * ratio, 0.65);

      // Individual queued customer dots inside storefront queue bay
      const shownDots = Math.min(occ, 12);
      for (let k = 0; k < shownDots; k++) {
        const colIdx = k % 6;
        const rowIdx = Math.floor(k / 6);
        const dx = barX + 0.65 + colIdx * 1.35;
        const dy = sy > 0 ? barY + 1.35 + rowIdx * 1.15 : barY - 0.85 - rowIdx * 1.15;
        ctx.fillStyle = k === 0 ? "#ec4899" : "#8b5cf6";
        ctx.beginPath();
        ctx.arc(dx, dy, 0.38, 0, Math.PI * 2);
        ctx.fill();
      }

      // Crisp upright store text (flip y back temporarily for text)
      ctx.save();
      const cx = bx0 + bSize * 0.5;
      const cy = sy > 0 ? by0 + bSize * 0.65 : by0 + bSize * 0.35;
      ctx.translate(cx, cy);
      ctx.scale(1 / pxPerM, -1 / pxPerM);

      const boxPx = bSize * pxPerM;
      const fontSize = clamp(Math.round(pxPerM * 1.0), 8, 14);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.font = `700 ${fontSize}px Inter, system-ui, sans-serif`;
      ctx.fillStyle = est.open ? "#0f172a" : "#475569";

      if (boxPx < 64) {
        ctx.fillText(est.open ? `${meta.short}` : `${meta.short}✕`, 0, -fontSize * 0.55);
        ctx.font = `600 ${Math.max(8, fontSize - 1)}px ui-monospace, monospace`;
        ctx.fillText(`w=${est.w.toFixed(2)}`, 0, fontSize * 0.6);
      } else {
        ctx.fillText(est.open ? `${meta.short} · ${meta.name.split(" ")[0]}` : `${meta.short} [CERRADO]`, 0, -fontSize * 0.9);
        const subSize = clamp(Math.round(pxPerM * 0.82), 8, 12);
        ctx.font = `600 ${subSize}px ui-monospace, SFMono-Regular, monospace`;
        ctx.fillStyle = "#334155";
        ctx.fillText(`w=${est.w.toFixed(2)}  Cola ${occ}/${cap}`, 0, subSize * 0.4);
        ctx.fillStyle = est.lost > 0 ? "#b91c1c" : "#047857";
        ctx.fillText(`Compras: ${est.purchases}${est.lost > 0 ? `  Perd: ${est.lost}` : ""}`, 0, subSize * 1.75);
      }
      ctx.restore();
    }
  }

  _drawVehicles(ctx, vehicles, alpha, pxPerM) {
    const useSpeedColors = this.options.colorVehiclesBySpeed;
    const carW = 1.88;

    for (let i = 0; i < vehicles.length; i++) {
      const v = vehicles[i];
      let wx = v.x;
      let wy = v.y;
      if (alpha < 1.0 && this.prevIndex.vehicles.has(v.id)) {
        const pv = this.prevIndex.vehicles.get(v.id);
        wx = pv.x + (v.x - pv.x) * alpha;
        wy = pv.y + (v.y - pv.y) * alpha;
      }

      const len = v.len || 4.5;
      // Front bumper is at (wx, wy); center of vehicle is 0.5 * len behind front bumper
      const angleWorld = v.l === "NB" ? Math.PI / 2 : v.l === "SB" ? -Math.PI / 2 : v.l === "EB" ? 0 : Math.PI;

      ctx.save();
      ctx.translate(wx, wy);
      ctx.rotate(angleWorld);

      // Subtle shadow
      ctx.fillStyle = "rgba(15, 23, 42, 0.35)";
      drawRoundedRect(ctx, -len - 0.12, -carW * 0.5 - 0.12, len, carW, 0.42);
      ctx.fill();

      // Car body color
      let bodyColor;
      if (useSpeedColors) {
        const t = clamp(v.v / 12.5, 0, 1);
        bodyColor = t < 0.25 ? "#ef4444" : t < 0.65 ? "#f59e0b" : "#10b981";
      } else {
        bodyColor = CAR_PALETTE[v.id % CAR_PALETTE.length];
      }

      ctx.fillStyle = bodyColor;
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = Math.max(0.06, 0.8 / pxPerM);
      drawRoundedRect(ctx, -len, -carW * 0.5, len, carW, 0.40);
      ctx.fill();
      ctx.stroke();

      // Cabin roof + front/rear windows
      ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
      drawRoundedRect(ctx, -len * 0.78, -carW * 0.38, len * 0.52, carW * 0.76, 0.22);
      ctx.fill();

      ctx.fillStyle = bodyColor;
      drawRoundedRect(ctx, -len * 0.66, -carW * 0.33, len * 0.26, carW * 0.66, 0.14);
      ctx.fill();

      // Headlights at front bumper (x = 0)
      ctx.fillStyle = "#fef08a";
      ctx.fillRect(-0.14, -carW * 0.38, 0.16, 0.32);
      ctx.fillRect(-0.14, carW * 0.38 - 0.32, 0.16, 0.32);

      // Brake lights at rear bumper (x = -len) when braking or stopped
      const braking = v.st === "stopped" || v.v < 0.8 || v.a < -0.25;
      ctx.fillStyle = braking ? "#ff2e2e" : "#991b1b";
      ctx.fillRect(-len, -carW * 0.38, 0.18, 0.34);
      ctx.fillRect(-len, carW * 0.38 - 0.34, 0.18, 0.34);
      if (braking) {
        ctx.fillStyle = "rgba(239, 68, 68, 0.35)";
        ctx.beginPath();
        ctx.arc(-len - 0.1, -carW * 0.25, 0.42, 0, Math.PI * 2);
        ctx.arc(-len - 0.1, carW * 0.25, 0.42, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.restore();
    }
  }

  _drawPedestrians(ctx, pedestrians, alpha, pxPerM) {
    const showDest = this.options.showDestBadges;
    const outlineW = Math.max(0.05, 0.7 / pxPerM);

    for (let i = 0; i < pedestrians.length; i++) {
      const p = pedestrians[i];
      let px = p.x;
      let py = p.y;
      if (alpha < 1.0 && this.prevIndex.pedestrians.has(p.id)) {
        const pp = this.prevIndex.pedestrians.get(p.id);
        px = pp.x + (p.x - pp.x) * alpha;
        py = pp.y + (p.y - pp.y) * alpha;
      }

      const angle = p.v > 0.1 ? Math.atan2(p.vy, p.vx) : 0;
      const bodyCol = PED_STATE_COLORS[p.st] || "#334155";
      const isWait = p.st === "waiting_signal" || p.st === "waiting_gap";

      ctx.save();
      ctx.translate(px, py);

      // Waiting halo at curbs
      if (isWait) {
        ctx.strokeStyle = "rgba(245, 158, 11, 0.75)";
        ctx.lineWidth = 0.09;
        ctx.beginPath();
        ctx.arc(0, 0, 0.46, 0, Math.PI * 2);
        ctx.stroke();
      }

      ctx.rotate(angle);

      // Shoulders (distinct top-down human silhouette)
      ctx.fillStyle = bodyCol;
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = outlineW;
      ctx.beginPath();
      ctx.ellipse(0, 0, 0.24, 0.36, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Head
      ctx.fillStyle = "#fde68a";
      ctx.beginPath();
      ctx.arc(0.06, 0, 0.16, 0, Math.PI * 2);
      ctx.fill();

      // Optional destination color badge on backpack/shoulder
      if (showDest && p.d && STORE_META[p.d]) {
        ctx.fillStyle = STORE_META[p.d].color;
        ctx.beginPath();
        ctx.arc(-0.14, 0, 0.11, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.restore();
    }
  }

  _emitHover() {
    if (!this.onHover || !this.mouseScreen || !this.currFrame || !this.geometry) return;
    const [wx, wy] = this.screenToWorld(this.mouseScreen.x, this.mouseScreen.y);
    const hitRadius = Math.max(1.2, 12 / this._pixelsPerMeter());

    // Check pedestrians first
    for (const p of this.currFrame.pedestrians) {
      if (Math.hypot(p.x - wx, p.y - wy) <= hitRadius) {
        this.onHover({ type: "pedestrian", data: p, sx: this.mouseScreen.x, sy: this.mouseScreen.y });
        return;
      }
    }
    // Check vehicles
    for (const v of this.currFrame.vehicles) {
      const dir = this.geometry.lanes[v.l].dir;
      const cx = v.x - dir[0] * (v.len || 4.5) * 0.5;
      const cy = v.y - dir[1] * (v.len || 4.5) * 0.5;
      if (Math.hypot(cx - wx, cy - wy) <= Math.max(2.3, hitRadius)) {
        this.onHover({ type: "vehicle", data: v, sx: this.mouseScreen.x, sy: this.mouseScreen.y });
        return;
      }
    }
    // Check stores
    const osw = this.geometry.outer_sidewalk_m;
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const sx = q === "NE" || q === "SE" ? 1 : -1;
      const sy = q === "NW" || q === "NE" ? 1 : -1;
      const bx0 = sx > 0 ? osw + 0.4 : -(osw + 10.6);
      const by0 = sy > 0 ? osw + 0.4 : -(osw + 10.6);
      if (wx >= bx0 && wx <= bx0 + 10.2 && wy >= by0 && wy <= by0 + 10.2) {
        this.onHover({ type: "store", id: q, data: this.currFrame.establishments[q], sx: this.mouseScreen.x, sy: this.mouseScreen.y });
        return;
      }
    }
    this.onHover(null);
  }

  _recordFramePerf(renderMs, nowMs) {
    this.avgRenderMs = this.avgRenderMs === 0 ? renderMs : (0.9 * this.avgRenderMs + 0.1 * renderMs);
    this._frameCounter += 1;
    const elapsed = nowMs - this._fpsWindowStart;
    if (elapsed >= 500) {
      this.fps = Math.round((this._frameCounter * 1000) / elapsed);
      this._frameCounter = 0;
      this._fpsWindowStart = nowMs;
    }
  }
}
