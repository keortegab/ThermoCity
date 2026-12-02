/**
 * ThermoCity Lab — Renderizador 2D ortogonal en HTML Canvas 2D (60 FPS).
 * - Capa estática pre-renderizada en canvas offscreen (cero re-dibujo de pavimento/aceras por frame).
 * - Interpolación visual lineal entre instantáneas reales del motor físico (sin alterar la física).
 * - Diferenciación visual de infraestructura, estados físicos, zonas de espera y escala comercial w_j.
 */

export const STORE_META = {
  NW: { name: "Café Norte", short: "NW", color: "#2563eb", light: "rgba(37, 99, 235, 0.16)", border: "#1d4ed8", roof: "#eff6ff" },
  NE: { name: "Mercado Este", short: "NE", color: "#059669", light: "rgba(5, 150, 105, 0.16)", border: "#047857", roof: "#ecfdf5" },
  SE: { name: "Librería Sur", short: "SE", color: "#d97706", light: "rgba(217, 119, 6, 0.16)", border: "#b45309", roof: "#fffbeb" },
  SW: { name: "Panadería Oeste", short: "SW", color: "#dc2626", light: "rgba(220, 38, 38, 0.16)", border: "#b91c1c", roof: "#fef2f2" },
};

// Paleta automotriz de alto contraste sobre asfalto oscuro (#252d38), diferenciada de estados peatonales y líneas viales
const CAR_PALETTE = [
  "#e11d48", // rojo carmesí
  "#0284c7", // azul cerúleo
  "#14b8a6", // turquesa vivo
  "#f97316", // naranja cobre
  "#a855f7", // amatista
  "#cbd5e1", // plata claro
  "#84cc16", // lima metálico
  "#ec4899", // magenta
];

export const PED_STATE_COLORS = {
  walking: "#2563eb",        // azul vivo: caminando hacia destino
  waiting_signal: "#f59e0b", // ámbar oro: esperando semáforo
  waiting_gap: "#ea580c",    // naranja intenso: esperando brecha vehicular
  crossing: "#10b981",       // esmeralda: cruzando calzada
  exiting: "#7c3aed",        // violeta: saliendo tras compra o rechazo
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
    this.lastPedAngles = new Map();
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
      unsigEnabled: true,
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
    this.hoveredHit = null;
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
      this.hoveredHit = null;
      if (this.onHover) this.onHover(null);
    });
  }

  resize() {
    const rect = this.canvas.parentElement ? this.canvas.parentElement.getBoundingClientRect() : this.canvas.getBoundingClientRect();
    const w = Math.max(320, Math.floor(rect.width));
    const h = Math.max(320, Math.floor(rect.height));
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    if (w === this.widthCss && h === this.heightCss && dpr === this.dpr) return;

    this.dpr = dpr;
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
    if (geom && typeof geom.unsig_enabled === "boolean") {
      this.options.unsigEnabled = geom.unsig_enabled;
    }
    this.staticDirty = true;
  }

  setOptions(partial) {
    Object.assign(this.options, partial);
    if ("showArrows" in partial || "showWaitingZones" in partial || "unsigEnabled" in partial) {
      this.staticDirty = true;
    }
  }

  pushFrame(frame) {
    const now = performance.now();
    if (typeof frame.unsig_enabled === "boolean" && frame.unsig_enabled !== this.options.unsigEnabled) {
      this.options.unsigEnabled = frame.unsig_enabled;
      this.staticDirty = true;
    }

    // Clear interpolation cache whenever simulation resets or jumps backwards in time
    if (this.currFrame && frame.time_s < this.currFrame.time_s - 1e-6) {
      this.prevFrame = null;
      this.prevIndex.vehicles.clear();
      this.prevIndex.pedestrians.clear();
      this.lastPedAngles.clear();
    } else if (this.currFrame) {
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

    // Prune angle cache periodically if large
    if (this.lastPedAngles.size > 400) {
      const alive = new Set(frame.pedestrians.map((p) => p.id));
      for (const pid of this.lastPedAngles.keys()) {
        if (!alive.has(pid)) this.lastPedAngles.delete(pid);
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

    // 1. Urban green park / plaza backdrop (distinct from paved concrete sidewalks)
    ctx.fillStyle = "#cfe0d3";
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
    const sw = g.sidewalk_width_m;
    const unsigOn = this.options.unsigEnabled !== false;

    // Corner urban blocks with soft lawn shade & subtle architectural grid
    ctx.fillStyle = "#c3d6c8";
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      const x0 = sx > 0 ? osw : -arm;
      const y0 = sy > 0 ? osw : -arm;
      ctx.fillRect(x0, y0, arm - osw, arm - osw);
    }

    // Subtle 10 m spatial scale grid over green blocks
    ctx.strokeStyle = "rgba(71, 85, 105, 0.11)";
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

    // Subtle minimalist greenery accents far from commercial lots
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      for (const [tx, ty] of [[25, 25], [38, 12], [12, 38], [46, 26], [26, 46]]) {
        const px = sx * tx;
        const py = sy * ty;
        ctx.fillStyle = "rgba(34, 139, 94, 0.16)";
        ctx.beginPath();
        ctx.arc(px, py, 2.0, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = "rgba(21, 128, 61, 0.20)";
        ctx.beginPath();
        ctx.arc(px - 0.3, py + 0.3, 1.1, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 2. Sidewalk L-corridors (warm stone-concrete pavement clearly distinct from green plazas & dark asphalt)
    ctx.fillStyle = "#ebe7de";
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      const vx0 = sx > 0 ? rh : -osw;
      const vy0 = sy > 0 ? rh : -arm;
      ctx.fillRect(vx0, vy0, sw, arm - rh);
      const hx0 = sx > 0 ? rh : -arm;
      const hy0 = sy > 0 ? rh : -osw;
      ctx.fillRect(hx0, hy0, arm - rh, sw);
    }

    // Concrete pavement tile joints every 2.5 m (drawn once in static layer for tactile sidewalk texture)
    ctx.strokeStyle = "rgba(148, 163, 184, 0.28)";
    ctx.lineWidth = Math.max(0.04, 0.7 / pxPerM);
    ctx.beginPath();
    for (const sgn of [-1, 1]) {
      for (let d = osw; d <= arm; d += 2.5) {
        // Vertical arms
        ctx.moveTo(sgn * rh, d);
        ctx.lineTo(sgn * osw, d);
        ctx.moveTo(sgn * rh, -d);
        ctx.lineTo(sgn * osw, -d);
        // Horizontal arms
        ctx.moveTo(d, sgn * rh);
        ctx.lineTo(d, sgn * osw);
        ctx.moveTo(-d, sgn * rh);
        ctx.lineTo(-d, sgn * osw);
      }
    }
    ctx.stroke();

    // Outer sidewalk property wall edge
    ctx.strokeStyle = "#64748b";
    ctx.lineWidth = Math.max(0.09, 1.3 / pxPerM);
    for (const [sx, sy] of [[-1, 1], [1, 1], [1, -1], [-1, -1]]) {
      ctx.beginPath();
      ctx.moveTo(sx * osw, sy * arm);
      ctx.lineTo(sx * osw, sy * osw);
      ctx.lineTo(sx * arm, sy * osw);
      ctx.stroke();
    }

    // 3. Asphalt roadways & slightly darker intersection box
    ctx.fillStyle = "#252d38";
    ctx.fillRect(-rh, -arm, 2 * rh, 2 * arm);
    ctx.fillRect(-arm, -rh, 2 * arm, 2 * rh);

    ctx.fillStyle = "#1e2530";
    ctx.fillRect(-rh, -rh, 2 * rh, 2 * rh);

    // Subtle intersection box diagonal guide border
    ctx.strokeStyle = "rgba(148, 163, 184, 0.16)";
    ctx.lineWidth = 0.08;
    ctx.setLineDash([0.5, 0.5]);
    ctx.strokeRect(-rh, -rh, 2 * rh, 2 * rh);
    ctx.setLineDash([]);

    // Raised curb bevel along asphalt edges
    ctx.strokeStyle = "#d6d3cb";
    ctx.lineWidth = Math.max(0.14, 1.8 / pxPerM);
    ctx.beginPath();
    for (const sgn of [-1, 1]) {
      ctx.moveTo(sgn * rh, -arm);
      ctx.lineTo(sgn * rh, -rh);
      ctx.moveTo(sgn * rh, rh);
      ctx.lineTo(sgn * rh, arm);
      ctx.moveTo(-arm, sgn * rh);
      ctx.lineTo(-rh, sgn * rh);
      ctx.moveTo(rh, sgn * rh);
      ctx.lineTo(arm, sgn * rh);
    }
    ctx.stroke();

    // High-contrast double amber-yellow centerlines separating opposing traffic lanes
    const sep = 0.09;
    ctx.strokeStyle = "#f59e0b";
    ctx.lineWidth = 0.11;
    const stopClear = rh + g.crosswalk_width_m + 0.5;
    ctx.beginPath();
    for (const off of [-sep, sep]) {
      ctx.moveTo(off, stopClear);
      ctx.lineTo(off, arm);
      ctx.moveTo(off, -stopClear);
      ctx.lineTo(off, -arm);
      ctx.moveTo(stopClear, off);
      ctx.lineTo(arm, off);
      ctx.moveTo(-stopClear, off);
      ctx.lineTo(-arm, off);
    }
    ctx.stroke();

    // 4. Directional lane arrows painted on asphalt (controlled exclusively by chkArrows)
    if (this.options.showArrows) {
      ctx.fillStyle = "rgba(241, 245, 249, 0.44)";
      const arrowPositions = [10.5, 21.5, 39.5, 51.5];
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

    // 5. Crossings: zebra crosswalks + midblock desire lines + geometrically verified curb waiting zones
    for (const cid of Object.keys(g.crossings)) {
      const c = g.crossings[cid];
      const cw = c.width || c.width_m || g.crosswalk_width_m || 2.0;
      const hw = cw * 0.5;

      if (c.kind === "signalized") {
        // Darkened asphalt strip + crisp side borders + high-contrast white zebra bars
        ctx.fillStyle = "#171d26";
        if (c.axis === "NS") {
          const yC = c.a[1];
          ctx.fillRect(-rh, yC - hw, 2 * rh, cw);
          ctx.strokeStyle = "rgba(248, 250, 252, 0.45)";
          ctx.lineWidth = 0.08;
          ctx.beginPath();
          ctx.moveTo(-rh, yC - hw + 0.04);
          ctx.lineTo(rh, yC - hw + 0.04);
          ctx.moveTo(-rh, yC + hw - 0.04);
          ctx.lineTo(rh, yC + hw - 0.04);
          ctx.stroke();

          ctx.fillStyle = "#f8fafc";
          const nStripes = 6;
          const pitch = (2 * rh) / nStripes;
          for (let i = 0; i < nStripes; i++) {
            const sx = -rh + i * pitch + pitch * 0.22;
            ctx.fillRect(sx, yC - hw + 0.18, pitch * 0.56, cw - 0.36);
          }
        } else {
          const xC = c.a[0];
          ctx.fillRect(xC - hw, -rh, cw, 2 * rh);
          ctx.strokeStyle = "rgba(248, 250, 252, 0.45)";
          ctx.lineWidth = 0.08;
          ctx.beginPath();
          ctx.moveTo(xC - hw + 0.04, -rh);
          ctx.lineTo(xC - hw + 0.04, rh);
          ctx.moveTo(xC + hw - 0.04, -rh);
          ctx.lineTo(xC + hw - 0.04, rh);
          ctx.stroke();

          ctx.fillStyle = "#f8fafc";
          const nStripes = 6;
          const pitch = (2 * rh) / nStripes;
          for (let i = 0; i < nStripes; i++) {
            const sy = -rh + i * pitch + pitch * 0.22;
            ctx.fillRect(xC - hw + 0.18, sy, cw - 0.36, pitch * 0.56);
          }
        }

        if (this.options.showWaitingZones) {
          this._drawWaitingPads(ctx, g, c, cw, true);
        }
      } else {
        // Midblock desire line crossing (distinct amber dashed corridor when active, muted slate when disabled)
        ctx.fillStyle = unsigOn ? "rgba(245, 158, 11, 0.22)" : "rgba(100, 116, 139, 0.10)";
        ctx.strokeStyle = unsigOn ? "#fbbf24" : "rgba(148, 163, 184, 0.45)";
        ctx.lineWidth = 0.13;
        ctx.setLineDash([0.50, 0.34]);
        if (c.axis === "NS") {
          const yC = c.a[1];
          ctx.fillRect(-rh, yC - hw, 2 * rh, cw);
          ctx.strokeRect(-rh, yC - hw, 2 * rh, cw);
          // Subtle inner dashed footsteps line
          ctx.strokeStyle = unsigOn ? "rgba(253, 224, 71, 0.55)" : "rgba(148, 163, 184, 0.3)";
          ctx.lineWidth = 0.09;
          ctx.beginPath();
          ctx.moveTo(-rh + 0.3, yC);
          ctx.lineTo(rh - 0.3, yC);
          ctx.stroke();
        } else {
          const xC = c.a[0];
          ctx.fillRect(xC - hw, -rh, cw, 2 * rh);
          ctx.strokeRect(xC - hw, -rh, cw, 2 * rh);
          ctx.strokeStyle = unsigOn ? "rgba(253, 224, 71, 0.55)" : "rgba(148, 163, 184, 0.3)";
          ctx.lineWidth = 0.09;
          ctx.beginPath();
          ctx.moveTo(xC, -rh + 0.3);
          ctx.lineTo(xC, rh - 0.3);
          ctx.stroke();
        }
        ctx.setLineDash([]);

        if (this.options.showWaitingZones) {
          this._drawWaitingPads(ctx, g, c, cw, unsigOn);
        }
      }
    }

    // 6. Store baseline w = 1.0 reference lots (dynamic w_j building footprint is drawn in live pass)
    const refSide = 8.2;
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const meta = STORE_META[q];
      const sx = q === "NE" || q === "SE" ? 1 : -1;
      const sy = q === "NW" || q === "NE" ? 1 : -1;
      const rx0 = sx > 0 ? osw + 0.45 : -(osw + 0.45 + refSide);
      const ry0 = sy > 0 ? osw + 0.45 : -(osw + 0.45 + refSide);

      // Subtle paved commercial lot pad + dashed w=1.0 baseline boundary
      ctx.fillStyle = "rgba(255, 255, 255, 0.45)";
      ctx.fillRect(rx0, ry0, refSide, refSide);
      ctx.save();
      ctx.strokeStyle = "rgba(100, 116, 139, 0.55)";
      ctx.lineWidth = 0.12;
      ctx.setLineDash([0.45, 0.35]);
      ctx.strokeRect(rx0, ry0, refSide, refSide);
      ctx.restore();

      // Storefront entrance threshold doormat bridging store_Q (±osw, ±osw) to storefront lot
      const doorX = sx > 0 ? osw - 0.10 : -(osw + 0.85);
      const doorY = sy > 0 ? osw - 0.10 : -(osw + 0.85);
      ctx.fillStyle = meta.color;
      ctx.fillRect(doorX, doorY, 0.95, 0.95);
    }

    // 7. External pedestrian portal markers at arm ends (with subtle entry arrow)
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const pt = g.portals[q].pos;
      ctx.fillStyle = "#0f172a";
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], 0.58, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = "#38bdf8";
      ctx.beginPath();
      ctx.arc(pt[0], pt[1], 0.34, 0, Math.PI * 2);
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
    ctx.moveTo(1.25, 0);
    ctx.lineTo(0.25, 0.56);
    ctx.lineTo(0.25, 0.20);
    ctx.lineTo(-1.15, 0.20);
    ctx.lineTo(-1.15, -0.20);
    ctx.lineTo(0.25, -0.20);
    ctx.lineTo(0.25, -0.56);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }

  /**
   * Draw curb waiting zones directly aligned with each crossing's curb nodes (c.a, c.b).
   * - Signalized crossings use 45-degree mitered corner bays so perpendicular corner pads never overlap.
   * - Signalized bays are cool sky-cyan with solid border & tactile dots; unsignalized bays are warm amber with dashed border.
   */
  _drawWaitingPads(ctx, g, c, cw, isActive) {
    const hw = cw * 0.5;
    const rh = g.road_half_width_m;
    const padDepth = Math.min(0.84, g.sidewalk_width_m * 0.44);

    let fill, stroke, curbBar;
    if (c.kind === "signalized") {
      fill = "rgba(14, 165, 233, 0.28)";
      stroke = "#0284c7";
      curbBar = "#0ea5e9";
    } else if (isActive) {
      fill = "rgba(245, 158, 11, 0.28)";
      stroke = "#d97706";
      curbBar = "#f59e0b";
    } else {
      fill = "rgba(100, 116, 139, 0.14)";
      stroke = "rgba(100, 116, 139, 0.55)";
      curbBar = "rgba(100, 116, 139, 0.45)";
    }

    ctx.save();
    ctx.fillStyle = fill;
    ctx.strokeStyle = stroke;
    ctx.lineWidth = 0.09;
    ctx.setLineDash(c.kind === "signalized" ? [] : [0.28, 0.20]);

    if (c.kind === "signalized") {
      // Mitered polygons anchored cleanly at the intersection corner (+-rh, +-rh)
      const drawPoly = (pts) => {
        ctx.beginPath();
        ctx.moveTo(pts[0][0], pts[0][1]);
        for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      };

      if (c.axis === "NS") {
        // cross_N (y > 0) or cross_S (y < 0)
        const sy = c.a[1] >= 0 ? 1 : -1;
        const yIn = sy * rh;
        const yOut = sy * (rh + cw);
        const yMit = sy * (rh + padDepth);
        // West curb (curb_N_W / curb_S_W)
        drawPoly([
          [c.a[0], yIn],
          [c.a[0], yOut],
          [c.a[0] - padDepth, yOut],
          [c.a[0] - padDepth, yMit],
        ]);
        // East curb (curb_N_E / curb_S_E)
        drawPoly([
          [c.b[0], yIn],
          [c.b[0], yOut],
          [c.b[0] + padDepth, yOut],
          [c.b[0] + padDepth, yMit],
        ]);
      } else {
        // cross_E (x > 0) or cross_W (x < 0)
        const sx = c.a[0] >= 0 ? 1 : -1;
        const xIn = sx * rh;
        const xOut = sx * (rh + cw);
        const xMit = sx * (rh + padDepth);
        // North curb (curb_E_N / curb_W_N)
        drawPoly([
          [xIn, c.a[1]],
          [xOut, c.a[1]],
          [xOut, c.a[1] + padDepth],
          [xMit, c.a[1] + padDepth],
        ]);
        // South curb (curb_E_S / curb_W_S)
        drawPoly([
          [xIn, c.b[1]],
          [xOut, c.b[1]],
          [xOut, c.b[1] - padDepth],
          [xMit, c.b[1] - padDepth],
        ]);
      }
    } else if (c.axis === "NS") {
      const y0 = c.a[1] - hw;
      ctx.fillRect(c.a[0] - padDepth, y0, padDepth, cw);
      ctx.fillRect(c.b[0], y0, padDepth, cw);
      ctx.strokeRect(c.a[0] - padDepth, y0, padDepth, cw);
      ctx.strokeRect(c.b[0], y0, padDepth, cw);
    } else {
      const x0 = c.a[0] - hw;
      ctx.fillRect(x0, c.a[1], cw, padDepth);
      ctx.fillRect(x0, c.b[1] - padDepth, cw, padDepth);
      ctx.strokeRect(x0, c.a[1], cw, padDepth);
      ctx.strokeRect(x0, c.b[1] - padDepth, cw, padDepth);
    }

    // High-visibility tactile curb edge strip right along the roadway lip
    ctx.setLineDash([]);
    ctx.strokeStyle = curbBar;
    ctx.lineWidth = 0.14;
    ctx.beginPath();
    if (c.axis === "NS") {
      const y0 = c.a[1] - hw + 0.10;
      const y1 = c.a[1] + hw - 0.10;
      ctx.moveTo(c.a[0] - 0.08, y0);
      ctx.lineTo(c.a[0] - 0.08, y1);
      ctx.moveTo(c.b[0] + 0.08, y0);
      ctx.lineTo(c.b[0] + 0.08, y1);
    } else {
      const x0 = c.a[0] - hw + 0.10;
      const x1 = c.a[0] + hw - 0.10;
      ctx.moveTo(x0, c.a[1] + 0.08);
      ctx.lineTo(x1, c.a[1] + 0.08);
      ctx.moveTo(x0, c.b[1] - 0.08);
      ctx.lineTo(x1, c.b[1] - 0.08);
    }
    ctx.stroke();

    ctx.restore();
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

    // 1. Live signals (stop lines, per-approach signal heads, dual crosswalk beacons)
    this._drawSignals(ctx, g, frame.signal, pxPerM);

    // 2. Establishments dynamic economic state (proportional w_j footprint, storefront, queue slots)
    this._drawEstablishments(ctx, g, frame.establishments, pxPerM);

    // 3. Subtle hover trajectory line for hovered pedestrian -> destination store
    if (this.hoveredHit && this.hoveredHit.type === "pedestrian" && this.hoveredHit.data.d) {
      const p = this.hoveredHit.data;
      const store = g.stores[p.d];
      if (store) {
        ctx.save();
        ctx.strokeStyle = STORE_META[p.d]?.color || "#2563eb";
        ctx.lineWidth = Math.max(0.08, 1.4 / pxPerM);
        ctx.setLineDash([0.45, 0.35]);
        ctx.beginPath();
        ctx.moveTo(p.x, p.y);
        ctx.lineTo(store.entrance[0], store.entrance[1]);
        ctx.stroke();
        ctx.restore();
      }
    }

    // Compute interpolation factor alpha in [0, 1] between prevFrame and currFrame
    let alpha = 1.0;
    if (frame.running && this.prevFrame) {
      alpha = clamp((nowMs - this.lastFrameTimestamp) / this.interpDurationMs, 0.0, 1.0);
    }

    // 4. Vehicles (top-down cars with distinct automotive colors & physical brake lights)
    this._drawVehicles(ctx, frame.vehicles, alpha, pxPerM);

    // 5. Pedestrians (individual top-down people with state rings & heading)
    this._drawPedestrians(ctx, g, frame.pedestrians, alpha, pxPerM);

    ctx.restore();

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

  _drawSignals(ctx, g, sig, pxPerM) {
    const rh = g.road_half_width_m;
    const osw = g.outer_sidewalk_m;
    const stopOff = g.stop_line_offset_m;
    const phase = sig.phase;
    const isClear = phase.includes("CLEARANCE");

    const stopColor = (green) => {
      if (green) return "#22c55e";
      return isClear ? "#f59e0b" : "#ef4444";
    };

    // Vehicle stop lines with dark backing strip so green/amber/red bars pop sharply
    const lines = [
      ["NB", 0.08, rh - 0.06, -stopOff, -stopOff],
      ["SB", -rh + 0.06, -0.08, stopOff, stopOff],
      ["EB", -stopOff, -stopOff, -rh + 0.06, -0.08],
      ["WB", stopOff, stopOff, 0.08, rh - 0.06],
    ];
    for (const [lid, x0, x1, y0, y1] of lines) {
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 0.52;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();

      ctx.strokeStyle = stopColor(sig.lane_green[lid]);
      ctx.lineWidth = 0.30;
      ctx.beginPath();
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();
    }

    // Per-approach vehicle signal heads beside each stop line (outside crosswalks & waiting zones)
    const nsColor = sig.lane_green.NB ? "#22c55e" : (phase === "NS_CLEARANCE" ? "#f59e0b" : "#ef4444");
    const ewColor = sig.lane_green.EB ? "#22c55e" : (phase === "EW_CLEARANCE" ? "#f59e0b" : "#ef4444");
    const lensR = clamp(5.2 / pxPerM, 0.36, 0.68);
    const headPositions = [
      [rh + 0.92, -(stopOff + 0.08), nsColor],   // NB right-curb signal
      [-(rh + 0.92), stopOff + 0.08, nsColor],   // SB right-curb signal
      [-(stopOff + 0.08), -(rh + 0.92), ewColor],  // EB right-curb signal
      [stopOff + 0.08, rh + 0.92, ewColor],    // WB right-curb signal
    ];
    for (const [hx, hy, col] of headPositions) {
      ctx.fillStyle = "#0f172a";
      ctx.strokeStyle = "#f8fafc";
      ctx.lineWidth = Math.max(0.06, 0.9 / pxPerM);
      ctx.beginPath();
      ctx.arc(hx, hy, lensR * 1.32, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.arc(hx, hy, lensR * 0.90, 0, Math.PI * 2);
      ctx.fill();
    }

    // Pedestrian crosswalk beacons positioned cleanly at outer corners of each crosswalk (outside curb waiting bays)
    const pedGreen = !!sig.ped_green;
    const pedColor = pedGreen ? "#10b981" : (phase === "PED_CLEARANCE" ? "#f59e0b" : "#ef4444");
    const pedR = clamp(3.8 / pxPerM, 0.26, 0.46);
    const outEdge = osw + 0.18;
    const inEdge = rh + 0.32;
    const pedBeacons = [
      [-inEdge, outEdge], [inEdge, outEdge],   // cross_N (both ends)
      [-inEdge, -outEdge], [inEdge, -outEdge], // cross_S (both ends)
      [outEdge, inEdge], [outEdge, -inEdge],   // cross_E (both ends)
      [-outEdge, inEdge], [-outEdge, -inEdge], // cross_W (both ends)
    ];
    for (const [bx, by] of pedBeacons) {
      ctx.fillStyle = "#0f172a";
      ctx.beginPath();
      ctx.arc(bx, by, pedR * 1.32, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = pedColor;
      ctx.beginPath();
      ctx.arc(bx, by, pedR * 0.88, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  _storeBoxGeometry(q, est, osw) {
    const sx = q === "NE" || q === "SE" ? 1 : -1;
    const sy = q === "NW" || q === "NE" ? 1 : -1;
    const wVal = est ? Math.max(0.05, est.w) : 1.0;
    const areaSide = clamp(8.2 * Math.sqrt(wVal), 4.0, 16.5);
    const ax0 = sx > 0 ? osw + 0.45 : -(osw + 0.45 + areaSide);
    const ay0 = sy > 0 ? osw + 0.45 : -(osw + 0.45 + areaSide);
    return { sx, sy, areaSide, ax0, ay0 };
  }

  _drawEstablishments(ctx, g, establishments, pxPerM) {
    const osw = g.outer_sidewalk_m;

    for (const q of ["NW", "NE", "SE", "SW"]) {
      const est = establishments[q];
      if (!est) continue;
      const meta = STORE_META[q];
      const { sx, sy, areaSide, ax0, ay0 } = this._storeBoxGeometry(q, est, osw);

      // 1. Dynamic economic building footprint proportional to sqrt(w_j)
      ctx.fillStyle = est.open ? "rgba(15, 23, 42, 0.12)" : "rgba(15, 23, 42, 0.08)";
      drawRoundedRect(ctx, ax0 + 0.22, ay0 - 0.22, areaSide, areaSide, 0.55);
      ctx.fill();

      ctx.fillStyle = est.open ? meta.roof : "#e2e8f0";
      ctx.strokeStyle = est.open ? meta.border : "#64748b";
      ctx.lineWidth = 0.24;
      drawRoundedRect(ctx, ax0, ay0, areaSide, areaSide, 0.55);
      ctx.fill();
      ctx.stroke();

      // Storefront awning on the intersection-facing edge
      ctx.fillStyle = est.open ? meta.color : "#64748b";
      const awningH = Math.min(1.25, areaSide * 0.18);
      const awningY = sy > 0 ? ay0 : ay0 + areaSide - awningH;
      drawRoundedRect(ctx, ax0 + 0.18, awningY, areaSide - 0.36, awningH, 0.25);
      ctx.fill();

      // Subtle distinct architectural roof motif per store in outer corner of roof
      if (est.open && areaSide >= 5.2) {
        const motifX = sx > 0 ? ax0 + areaSide - 0.95 : ax0 + 0.95;
        const motifY = sy > 0 ? ay0 + areaSide - 0.95 : ay0 + 0.95;
        ctx.save();
        ctx.fillStyle = meta.light;
        ctx.strokeStyle = meta.color;
        ctx.lineWidth = 0.11;
        if (q === "NW") {
          // Café terrace parasol emblem
          ctx.beginPath();
          ctx.arc(motifX, motifY, 0.55, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
        } else if (q === "NE") {
          // Market skylight grid
          ctx.fillRect(motifX - 0.52, motifY - 0.52, 1.04, 1.04);
          ctx.strokeRect(motifX - 0.52, motifY - 0.52, 1.04, 1.04);
        } else if (q === "SE") {
          // Bookshop diamond roof ornament
          ctx.beginPath();
          ctx.moveTo(motifX, motifY + 0.58);
          ctx.lineTo(motifX + 0.58, motifY);
          ctx.lineTo(motifX, motifY - 0.58);
          ctx.lineTo(motifX - 0.58, motifY);
          ctx.closePath();
          ctx.fill();
          ctx.stroke();
        } else {
          // Bakery concentric hearth rings
          ctx.beginPath();
          ctx.arc(motifX, motifY, 0.54, 0, Math.PI * 2);
          ctx.fill();
          ctx.stroke();
          ctx.beginPath();
          ctx.arc(motifX, motifY, 0.24, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.restore();
      }

      // 2. Queue bay & customer slots anchored along storefront frontage (never overlapping center text)
      const cap = Math.max(1, est.cap);
      const occ = est.occ;
      const ratio = clamp(occ / cap, 0, 1);
      const bayX = sx > 0 ? osw + 0.75 : -(osw + 7.95);
      const bayW = 7.2;
      const barY = sy > 0 ? osw + 1.85 : -(osw + 2.45);

      ctx.fillStyle = "rgba(226, 232, 240, 0.92)";
      ctx.fillRect(bayX, barY, bayW, 0.56);
      ctx.fillStyle = ratio > 0.85 ? "#ef4444" : ratio > 0.5 ? "#f59e0b" : meta.color;
      ctx.fillRect(bayX, barY, bayW * ratio, 0.56);
      ctx.strokeStyle = "rgba(15, 23, 42, 0.25)";
      ctx.lineWidth = 0.06;
      ctx.strokeRect(bayX, barY, bayW, 0.56);

      // Single clean row of queued customers (1st = in_service bright magenta, others = in_queue violet)
      const maxShown = 8;
      const shownDots = Math.min(occ, maxShown);
      const dotY = sy > 0 ? barY + 1.05 : barY - 0.48;
      for (let k = 0; k < shownDots; k++) {
        const dx = bayX + 0.45 + k * 0.84;
        ctx.fillStyle = k === 0 ? "#ec4899" : "#7c3aed";
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = 0.08;
        ctx.beginPath();
        ctx.arc(dx, dotY, 0.30, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }

      // 3. Crisp upright store KPI card (anchored clearly above/below the queue strip)
      ctx.save();
      const cardCx = sx > 0 ? osw + 0.45 + Math.max(areaSide, 8.2) * 0.5 : -(osw + 0.45 + Math.max(areaSide, 8.2) * 0.5);
      const cardCy = sy > 0 ? osw + 5.75 : -(osw + 5.75);
      ctx.translate(cardCx, cardCy);
      ctx.scale(1 / pxPerM, -1 / pxPerM);

      const boxPx = Math.max(areaSide, 8.2) * pxPerM;
      const fontSize = clamp(Math.round(pxPerM * 1.0), 9, 13);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";

      if (boxPx < 62) {
        ctx.font = `700 ${fontSize}px Inter, system-ui, sans-serif`;
        ctx.fillStyle = est.open ? meta.border : "#475569";
        ctx.fillText(est.open ? meta.short : `${meta.short}✕`, 0, -fontSize * 0.55);
        ctx.font = `600 ${Math.max(8, fontSize - 1)}px ui-monospace, monospace`;
        ctx.fillStyle = "#0f172a";
        ctx.fillText(`w=${est.w.toFixed(2)}`, 0, fontSize * 0.55);
      } else {
        const subSize = clamp(Math.round(pxPerM * 0.84), 9, 11.5);
        const pillW = Math.max(106, Math.min(144, boxPx * 1.05));
        const pillH = subSize * 4.3;
        ctx.fillStyle = "rgba(255, 255, 255, 0.88)";
        ctx.strokeStyle = est.open ? meta.color : "#94a3b8";
        ctx.lineWidth = 1.2;
        drawRoundedRect(ctx, -pillW * 0.5, -pillH * 0.5, pillW, pillH, 6);
        ctx.fill();
        ctx.stroke();

        ctx.font = `700 ${fontSize}px Inter, system-ui, sans-serif`;
        ctx.fillStyle = est.open ? meta.border : "#475569";
        ctx.fillText(est.open ? `${meta.short} · ${meta.name.split(" ")[0]}` : `${meta.short} [CERRADO]`, 0, -subSize * 1.28);

        ctx.font = `600 ${subSize}px ui-monospace, SFMono-Regular, monospace`;
        ctx.fillStyle = "#1e293b";
        const extraQueue = occ > maxShown ? `+${occ - maxShown}` : "";
        ctx.fillText(`w=${est.w.toFixed(2)} · Cola ${occ}/${cap}${extraQueue}`, 0, 0);

        ctx.fillStyle = est.lost > 0 ? "#b91c1c" : "#047857";
        ctx.fillText(`Comp: ${est.purchases}${est.lost > 0 ? ` · Perd: ${est.lost}` : ""}`, 0, subSize * 1.28);
      }
      ctx.restore();
    }
  }

  _drawVehicles(ctx, vehicles, alpha, pxPerM) {
    const useSpeedColors = this.options.colorVehiclesBySpeed;
    const carW = 1.92;
    const outlineW = Math.max(0.08, 1.0 / pxPerM);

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
      const angleWorld = v.l === "NB" ? Math.PI / 2 : v.l === "SB" ? -Math.PI / 2 : v.l === "EB" ? 0 : Math.PI;

      ctx.save();
      ctx.translate(wx, wy);
      ctx.rotate(angleWorld);

      // Soft ground shadow for depth separation from asphalt
      ctx.fillStyle = "rgba(2, 6, 23, 0.50)";
      drawRoundedRect(ctx, -len - 0.14, -carW * 0.5 - 0.14, len + 0.08, carW + 0.08, 0.45);
      ctx.fill();

      // Car body color
      let bodyColor;
      if (useSpeedColors) {
        const t = clamp(v.v / 12.5, 0, 1);
        bodyColor = t < 0.20 ? "#ef4444" : t < 0.65 ? "#f59e0b" : "#10b981";
      } else {
        bodyColor = CAR_PALETTE[v.id % CAR_PALETTE.length];
      }

      ctx.fillStyle = bodyColor;
      ctx.strokeStyle = "#f8fafc";
      ctx.lineWidth = outlineW;
      drawRoundedRect(ctx, -len, -carW * 0.5, len, carW, 0.42);
      ctx.fill();
      ctx.stroke();

      // Dark tinted greenhouse (windshield & rear glass)
      ctx.fillStyle = "#0f172a";
      drawRoundedRect(ctx, -len * 0.76, -carW * 0.38, len * 0.52, carW * 0.76, 0.22);
      ctx.fill();

      // Roof panel matching body color (gives unmistakable top-down car silhouette)
      ctx.fillStyle = bodyColor;
      drawRoundedRect(ctx, -len * 0.64, -carW * 0.30, len * 0.25, carW * 0.60, 0.12);
      ctx.fill();

      // Headlights at front bumper (x = 0)
      ctx.fillStyle = "#fef9c3";
      ctx.fillRect(-0.16, -carW * 0.38, 0.18, 0.34);
      ctx.fillRect(-0.16, carW * 0.38 - 0.34, 0.18, 0.34);

      // Brake lights at rear bumper (x = -len): active ONLY when stopped or physically decelerating (a < -0.25)
      const braking = v.st === "stopped" || v.a < -0.25;
      ctx.fillStyle = braking ? "#ff2424" : "#7f1d1d";
      ctx.fillRect(-len, -carW * 0.38, 0.20, 0.36);
      ctx.fillRect(-len, carW * 0.38 - 0.36, 0.20, 0.36);
      if (braking) {
        ctx.fillStyle = "rgba(239, 68, 68, 0.42)";
        ctx.beginPath();
        ctx.arc(-len - 0.12, -carW * 0.24, 0.44, 0, Math.PI * 2);
        ctx.arc(-len - 0.12, carW * 0.24, 0.44, 0, Math.PI * 2);
        ctx.fill();
      }

      ctx.restore();
    }
  }

  _pedestrianHeadingAngle(g, p) {
    if ((p.st === "waiting_signal" || p.st === "waiting_gap") && p.c && g.crossings[p.c]) {
      const c = g.crossings[p.c];
      if (c.axis === "NS") {
        const ang = p.x <= 0 ? 0 : Math.PI;
        this.lastPedAngles.set(p.id, ang);
        return ang;
      }
      const ang = p.y >= 0 ? -Math.PI / 2 : Math.PI / 2;
      this.lastPedAngles.set(p.id, ang);
      return ang;
    }
    if (p.v > 0.1) {
      const ang = Math.atan2(p.vy, p.vx);
      this.lastPedAngles.set(p.id, ang);
      return ang;
    }
    return this.lastPedAngles.get(p.id) ?? 0;
  }

  _drawPedestrians(ctx, g, pedestrians, alpha, pxPerM) {
    const showDest = this.options.showDestBadges;
    const outlineW = Math.max(0.06, 0.85 / pxPerM);

    for (let i = 0; i < pedestrians.length; i++) {
      const p = pedestrians[i];
      let px = p.x;
      let py = p.y;
      if (alpha < 1.0 && this.prevIndex.pedestrians.has(p.id)) {
        const pp = this.prevIndex.pedestrians.get(p.id);
        px = pp.x + (p.x - pp.x) * alpha;
        py = pp.y + (p.y - pp.y) * alpha;
      }

      const angle = this._pedestrianHeadingAngle(g, p);
      const bodyCol = PED_STATE_COLORS[p.st] || "#334155";
      const isWaitSig = p.st === "waiting_signal";
      const isWaitGap = p.st === "waiting_gap";

      ctx.save();
      ctx.translate(px, py);

      // Distinct waiting halo separating signalized wait vs gap-acceptance wait
      if (isWaitSig) {
        ctx.strokeStyle = "#0284c7";
        ctx.lineWidth = 0.11;
        ctx.beginPath();
        ctx.arc(0, 0, 0.48, 0, Math.PI * 2);
        ctx.stroke();
      } else if (isWaitGap) {
        ctx.strokeStyle = "#ea580c";
        ctx.lineWidth = 0.11;
        ctx.setLineDash([0.18, 0.12]);
        ctx.beginPath();
        ctx.arc(0, 0, 0.49, 0, Math.PI * 2);
        ctx.stroke();
        ctx.setLineDash([]);
      }

      ctx.rotate(angle);

      // High-contrast top-down human shoulders (dark border pops on both stone sidewalks and dark asphalt)
      ctx.fillStyle = bodyCol;
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = outlineW;
      ctx.beginPath();
      ctx.ellipse(0, 0, 0.25, 0.37, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Head dot facing direction of travel / crossing
      ctx.fillStyle = "#fde68a";
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = Math.max(0.04, 0.5 / pxPerM);
      ctx.beginPath();
      ctx.arc(0.08, 0, 0.16, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();

      // Optional destination color badge on backpack
      if (showDest && p.d && STORE_META[p.d]) {
        ctx.fillStyle = STORE_META[p.d].color;
        ctx.strokeStyle = "#ffffff";
        ctx.lineWidth = Math.max(0.04, 0.45 / pxPerM);
        ctx.beginPath();
        ctx.arc(-0.16, 0, 0.12, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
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
        const hit = { type: "pedestrian", data: p, sx: this.mouseScreen.x, sy: this.mouseScreen.y };
        this.hoveredHit = hit;
        this.onHover(hit);
        return;
      }
    }
    // Check vehicles
    for (const v of this.currFrame.vehicles) {
      const dir = this.geometry.lanes[v.l].dir;
      const cx = v.x - dir[0] * (v.len || 4.5) * 0.5;
      const cy = v.y - dir[1] * (v.len || 4.5) * 0.5;
      if (Math.hypot(cx - wx, cy - wy) <= Math.max(2.3, hitRadius)) {
        const hit = { type: "vehicle", data: v, sx: this.mouseScreen.x, sy: this.mouseScreen.y };
        this.hoveredHit = hit;
        this.onHover(hit);
        return;
      }
    }
    // Check dynamic store lots
    const osw = this.geometry.outer_sidewalk_m;
    for (const q of ["NW", "NE", "SE", "SW"]) {
      const est = this.currFrame.establishments[q];
      const { areaSide, ax0, ay0 } = this._storeBoxGeometry(q, est, osw);
      const boxS = Math.max(areaSide, 8.2);
      const hitX0 = ax0 >= 0 ? ax0 : ax0 + areaSide - boxS;
      const hitY0 = ay0 >= 0 ? ay0 : ay0 + areaSide - boxS;
      if (wx >= hitX0 && wx <= hitX0 + boxS && wy >= hitY0 && wy <= hitY0 + boxS) {
        const hit = { type: "store", id: q, data: est, sx: this.mouseScreen.x, sy: this.mouseScreen.y };
        this.hoveredHit = hit;
        this.onHover(hit);
        return;
      }
    }
    this.hoveredHit = null;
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
