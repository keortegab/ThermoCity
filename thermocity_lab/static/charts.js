/**
 * ThermoCity Lab — Gráficas científicas ligeras en Canvas 2D (cero dependencias externas).
 * Soporta múltiples series, barras comparativas, histogramas, referencias y tooltips interactivos.
 */

function setupCanvas(canvas, heightPx) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const parentW = canvas.parentElement ? canvas.parentElement.clientWidth : 480;
  const w = Math.max(260, parentW - 8);
  const h = heightPx || 240;
  if (canvas.width !== Math.floor(w * dpr) || canvas.height !== Math.floor(h * dpr)) {
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    canvas.style.width = `${w}px`;
    canvas.style.height = `${h}px`;
  }
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return { ctx, w, h };
}

function niceTicks(minVal, maxVal, count = 5) {
  if (!Number.isFinite(minVal) || !Number.isFinite(maxVal)) return [0, 1];
  if (Math.abs(maxVal - minVal) < 1e-12) {
    const pad = Math.abs(minVal) > 1e-6 ? Math.abs(minVal) * 0.2 : 1.0;
    minVal -= pad;
    maxVal += pad;
  }
  const span = maxVal - minVal;
  const rawStep = span / Math.max(1, count - 1);
  const mag = Math.pow(10, Math.floor(Math.log10(rawStep)));
  const norm = rawStep / mag;
  const niceNorm = norm <= 1 ? 1 : norm <= 2 ? 2 : norm <= 5 ? 5 : 10;
  const step = niceNorm * mag;
  const lo = Math.floor(minVal / step) * step;
  const hi = Math.ceil(maxVal / step) * step;
  const ticks = [];
  for (let v = lo; v <= hi + step * 0.01; v += step) {
    ticks.push(v);
  }
  return ticks;
}

function fmtTick(v) {
  const av = Math.abs(v);
  if (av === 0) return "0";
  if (av >= 1000 || av < 0.01) return v.toExponential(1);
  if (av >= 10) return v.toFixed(1).replace(/\.0$/, "");
  if (av >= 1) return v.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  return v.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

export function drawLineChart(canvas, seriesList, opts = {}) {
  const heightPx = opts.height || 235;
  const { ctx, w, h } = setupCanvas(canvas, heightPx);

  const pad = { left: 54, right: 16, top: 26, bottom: 38 };
  const plotW = Math.max(40, w - pad.left - pad.right);
  const plotH = Math.max(40, h - pad.top - pad.bottom);

  // Title
  if (opts.title) {
    ctx.fillStyle = "#0f172a";
    ctx.font = "600 12.5px Inter, system-ui, sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(opts.title, pad.left, 15);
  }

  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
  let hasData = false;
  for (const s of seriesList) {
    const xs = s.x || [];
    const ys = s.y || [];
    for (let i = 0; i < xs.length; i++) {
      const xv = xs[i], yv = ys[i];
      if (xv === null || yv === null || !Number.isFinite(xv) || !Number.isFinite(yv)) continue;
      hasData = true;
      if (xv < xMin) xMin = xv;
      if (xv > xMax) xMax = xv;
      if (yv < yMin) yMin = yv;
      if (yv > yMax) yMax = yv;
    }
  }

  if (!hasData) {
    ctx.fillStyle = "#64748b";
    ctx.font = "12px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(opts.emptyText || "Sin datos aún — inicia o avanza la simulación", w * 0.5, h * 0.5);
    return;
  }

  if (opts.yMin !== undefined) yMin = opts.yMin;
  if (opts.yMax !== undefined) yMax = opts.yMax;
  if (opts.xMin !== undefined) xMin = opts.xMin;
  if (opts.xMax !== undefined) xMax = opts.xMax;

  const yTicks = niceTicks(yMin, yMax, 5);
  const xTicks = niceTicks(xMin, xMax, 5);
  const yLo = opts.yMin !== undefined ? opts.yMin : yTicks[0];
  const yHi = opts.yMax !== undefined ? opts.yMax : yTicks[yTicks.length - 1];
  const xLo = opts.xMin !== undefined ? opts.xMin : xTicks[0];
  const xHi = opts.xMax !== undefined ? opts.xMax : xTicks[xTicks.length - 1];
  const xSpan = Math.max(1e-9, xHi - xLo);
  const ySpan = Math.max(1e-9, yHi - yLo);

  const toPxX = (x) => pad.left + ((x - xLo) / xSpan) * plotW;
  const toPxY = (y) => pad.top + plotH - ((y - yLo) / ySpan) * plotH;

  // Gridlines & axis ticks
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#475569";
  ctx.font = "10.5px ui-monospace, SFMono-Regular, monospace";

  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt < yLo - 1e-9 || yt > yHi + 1e-9) continue;
    const py = toPxY(yt);
    ctx.beginPath();
    ctx.moveTo(pad.left, py);
    ctx.lineTo(pad.left + plotW, py);
    ctx.stroke();
    ctx.fillText(fmtTick(yt), pad.left - 6, py);
  }

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    if (xt < xLo - 1e-9 || xt > xHi + 1e-9) continue;
    const px = toPxX(xt);
    ctx.beginPath();
    ctx.moveTo(px, pad.top);
    ctx.lineTo(px, pad.top + plotH);
    ctx.stroke();
    ctx.fillText(fmtTick(xt), px, pad.top + plotH + 4);
  }

  // Axis frame & labels
  ctx.strokeStyle = "#94a3b8";
  ctx.strokeRect(pad.left, pad.top, plotW, plotH);

  if (opts.xLabel) {
    ctx.fillStyle = "#475569";
    ctx.font = "11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(opts.xLabel, pad.left + plotW * 0.5, h - 14);
  }
  if (opts.yLabel) {
    ctx.save();
    ctx.translate(13, pad.top + plotH * 0.5);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = "#475569";
    ctx.font = "11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(opts.yLabel, 0, 0);
    ctx.restore();
  }

  // Optional horizontal reference line
  if (opts.hLine !== undefined && opts.hLine !== null && opts.hLine >= yLo && opts.hLine <= yHi) {
    const py = toPxY(opts.hLine);
    ctx.save();
    ctx.strokeStyle = "#64748b";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(pad.left, py);
    ctx.lineTo(pad.left + plotW, py);
    ctx.stroke();
    ctx.restore();
  }

  // Optional vertical reference line
  if (opts.vLine !== undefined && opts.vLine !== null && opts.vLine >= xLo && opts.vLine <= xHi) {
    const px = toPxX(opts.vLine);
    ctx.save();
    ctx.strokeStyle = "#dc2626";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(px, pad.top);
    ctx.lineTo(px, pad.top + plotH);
    ctx.stroke();
    ctx.restore();
  }

  // Draw series
  ctx.save();
  ctx.beginPath();
  ctx.rect(pad.left, pad.top, plotW, plotH);
  ctx.clip();

  for (const s of seriesList) {
    const xs = s.x || [];
    const ys = s.y || [];
    ctx.strokeStyle = s.color || "#2563eb";
    ctx.lineWidth = s.width || 2;
    ctx.setLineDash(s.dashed ? [5, 4] : []);
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < xs.length; i++) {
      const xv = xs[i], yv = ys[i];
      if (xv === null || yv === null || !Number.isFinite(xv) || !Number.isFinite(yv)) {
        started = false;
        continue;
      }
      const px = toPxX(xv), py = toPxY(yv);
      if (!started) {
        ctx.moveTo(px, py);
        started = true;
      } else {
        ctx.lineTo(px, py);
      }
    }
    ctx.stroke();

    // Optional markers for discrete sweep plots
    if (s.markers) {
      ctx.fillStyle = s.color || "#2563eb";
      for (let i = 0; i < xs.length; i++) {
        const xv = xs[i], yv = ys[i];
        if (xv === null || yv === null || !Number.isFinite(xv) || !Number.isFinite(yv)) continue;
        ctx.beginPath();
        ctx.arc(toPxX(xv), toPxY(yv), 3.2, 0, Math.PI * 2);
        ctx.fill();
      }
    }
  }
  ctx.restore();

  // Compact top-right inline legend
  if (seriesList.length > 0 && opts.showLegend !== false) {
    ctx.font = "10.5px Inter, system-ui, sans-serif";
    let lx = pad.left + plotW - 4;
    const ly = 14;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (let i = seriesList.length - 1; i >= 0; i--) {
      const s = seriesList[i];
      if (!s.name) continue;
      const tw = ctx.measureText(s.name).width;
      ctx.fillStyle = "#334155";
      ctx.fillText(s.name, lx, ly);
      lx -= tw + 4;
      ctx.strokeStyle = s.color || "#2563eb";
      ctx.lineWidth = 2.5;
      ctx.setLineDash(s.dashed ? [4, 3] : []);
      ctx.beginPath();
      ctx.moveTo(lx - 14, ly);
      ctx.lineTo(lx, ly);
      ctx.stroke();
      ctx.setLineDash([]);
      lx -= 22;
      if (lx < pad.left + 120) break;
    }
  }
}

export function drawBarChart(canvas, categories, seriesList, opts = {}) {
  const heightPx = opts.height || 235;
  const { ctx, w, h } = setupCanvas(canvas, heightPx);

  const pad = { left: 54, right: 16, top: 28, bottom: 38 };
  const plotW = Math.max(40, w - pad.left - pad.right);
  const plotH = Math.max(40, h - pad.top - pad.bottom);

  if (opts.title) {
    ctx.fillStyle = "#0f172a";
    ctx.font = "600 12.5px Inter, system-ui, sans-serif";
    ctx.textAlign = "left";
    ctx.fillText(opts.title, pad.left, 15);
  }

  if (!categories || !categories.length || !seriesList.length) {
    ctx.fillStyle = "#64748b";
    ctx.font = "12px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(opts.emptyText || "Sin datos aún", w * 0.5, h * 0.5);
    return;
  }

  let yMax = 0;
  for (const s of seriesList) {
    for (const v of s.values) {
      if (v !== null && Number.isFinite(v) && v > yMax) yMax = v;
    }
  }
  if (opts.yMax !== undefined) yMax = opts.yMax;
  if (yMax <= 0) yMax = 1.0;

  const yTicks = niceTicks(0, yMax, 5);
  const yHi = opts.yMax !== undefined ? opts.yMax : yTicks[yTicks.length - 1];
  const toPxY = (v) => pad.top + plotH - (v / Math.max(1e-9, yHi)) * plotH;

  // Grid
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#475569";
  ctx.font = "10.5px ui-monospace, SFMono-Regular, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt > yHi + 1e-9) continue;
    const py = toPxY(yt);
    ctx.beginPath();
    ctx.moveTo(pad.left, py);
    ctx.lineTo(pad.left + plotW, py);
    ctx.stroke();
    ctx.fillText(fmtTick(yt), pad.left - 6, py);
  }

  ctx.strokeStyle = "#94a3b8";
  ctx.strokeRect(pad.left, pad.top, plotW, plotH);

  const nCat = categories.length;
  const nSer = seriesList.length;
  const groupW = plotW / nCat;
  const barW = Math.min(28, (groupW * 0.72) / nSer);
  const totalGroupBarW = barW * nSer;

  for (let cIdx = 0; cIdx < nCat; cIdx++) {
    const gx = pad.left + cIdx * groupW + (groupW - totalGroupBarW) * 0.5;
    for (let sIdx = 0; sIdx < nSer; sIdx++) {
      const val = seriesList[sIdx].values[cIdx] || 0;
      const bx = gx + sIdx * barW;
      const by = toPxY(val);
      const bh = pad.top + plotH - by;
      ctx.fillStyle = seriesList[sIdx].color || "#2563eb";
      ctx.fillRect(bx + 1, by, Math.max(2, barW - 2), Math.max(0, bh));

      if (opts.showValues && val > 0) {
        ctx.fillStyle = "#1e293b";
        ctx.font = "10px ui-monospace, SFMono-Regular, monospace";
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillText(fmtTick(val), bx + barW * 0.5, by - 2);
      }
    }

    ctx.fillStyle = "#334155";
    ctx.font = "11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const label = String(categories[cIdx]);
    ctx.fillText(label.length > 18 ? label.slice(0, 17) + "…" : label, pad.left + (cIdx + 0.5) * groupW, pad.top + plotH + 6);
  }

  // Legend
  ctx.font = "10.5px Inter, system-ui, sans-serif";
  let lx = pad.left + plotW - 4;
  const ly = 14;
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = seriesList.length - 1; i >= 0; i--) {
    const s = seriesList[i];
    if (!s.name) continue;
    const tw = ctx.measureText(s.name).width;
    ctx.fillStyle = "#334155";
    ctx.fillText(s.name, lx, ly);
    lx -= tw + 6;
    ctx.fillStyle = s.color || "#2563eb";
    ctx.fillRect(lx - 9, ly - 4, 9, 8);
    lx -= 16;
  }
}

export function drawHistogram(canvas, values, opts = {}) {
  if (!values || !values.length) {
    drawBarChart(canvas, [], [], { ...opts, emptyText: opts.emptyText || "Sin muestras registradas aún" });
    return;
  }
  const bins = opts.bins || 10;
  let vMin = Math.min(...values);
  let vMax = Math.max(...values);
  if (vMax <= vMin) vMax = vMin + 1.0;
  const step = (vMax - vMin) / bins;
  const counts = new Array(bins).fill(0);
  for (const v of values) {
    const idx = Math.min(bins - 1, Math.max(0, Math.floor((v - vMin) / step)));
    counts[idx] += 1;
  }
  const cats = counts.map((_, i) => `${(vMin + (i + 0.5) * step).toFixed(1)}s`);
  drawBarChart(canvas, cats, [{ name: opts.seriesName || "Frecuencia", color: opts.color || "#8b5cf6", values: counts }], opts);
}
