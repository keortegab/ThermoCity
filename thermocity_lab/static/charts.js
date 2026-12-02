/**
 * ThermoCity Lab — Gráficas científicas ligeras en Canvas 2D (cero dependencias externas).
 * - Diseño adaptativo con medición real de texto (measureText) para evitar solapamientos.
 * - Títulos ajustables, leyendas multi-fila debajo del título, márgenes dinámicos y rotación controlada.
 */

function getContainerWidth(canvas) {
  const parent = canvas.parentElement;
  if (!parent || parent.clientWidth <= 0) return 520;
  const cs = window.getComputedStyle(parent);
  const padL = parseFloat(cs.paddingLeft) || 0;
  const padR = parseFloat(cs.paddingRight) || 0;
  return Math.max(250, Math.floor(parent.clientWidth - padL - padR));
}

function allocCanvas(canvas, w, h) {
  const dpr = Math.min(window.devicePixelRatio || 1, 2);
  const targetW = Math.floor(w * dpr);
  const targetH = Math.floor(h * dpr);
  if (canvas.width !== targetW || canvas.height !== targetH) {
    canvas.width = targetW;
    canvas.height = targetH;
  }
  canvas.style.width = `${w}px`;
  canvas.style.height = `${h}px`;
  const ctx = canvas.getContext("2d");
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  ctx.clearRect(0, 0, w, h);
  return ctx;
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
  const lo = Math.floor((minVal + 1e-12) / step) * step;
  const hi = Math.ceil((maxVal - 1e-12) / step) * step;
  const ticks = [];
  const nSteps = Math.min(12, Math.max(1, Math.round((hi - lo) / step)));
  for (let i = 0; i <= nSteps; i++) {
    const v = Number((lo + i * step).toPrecision(10));
    ticks.push(Math.abs(v) < 1e-12 ? 0 : v);
  }
  return ticks;
}

function fmtTick(v) {
  if (!Number.isFinite(v)) return "";
  const av = Math.abs(v);
  if (av < 1e-12) return "0";
  if (av >= 1e5 || av < 0.001) return v.toExponential(1);
  if (av >= 10000) return `${(v / 1000).toFixed(1).replace(/\.0$/, "")}k`;
  if (av >= 100) return Math.round(v).toString();
  if (av >= 10) return v.toFixed(1).replace(/\.0$/, "");
  if (av >= 1) return v.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
  return v.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
}

function wrapTextLines(ctx, text, maxWidth, maxLines = 2) {
  if (!text) return [];
  const words = String(text).split(/\s+/);
  const lines = [];
  let curr = "";
  for (const w of words) {
    const candidate = curr ? `${curr} ${w}` : w;
    if (ctx.measureText(candidate).width <= maxWidth || !curr) {
      curr = candidate;
    } else {
      lines.push(curr);
      curr = w;
      if (lines.length >= maxLines - 1) break;
    }
  }
  if (curr) {
    const usedWords = lines.join(" ").split(/\s+/).filter(Boolean).length;
    const rest = words.slice(usedWords).join(" ");
    let last = rest || curr;
    while (ctx.measureText(last).width > maxWidth && last.length > 4) {
      last = last.slice(0, -2) + "…";
    }
    lines.push(last);
  }
  return lines;
}

function layoutAndDrawHeader(ctx, title, legendItems, w, leftX = 12, rightPad = 12, isLineStyle = true) {
  const maxW = Math.max(120, w - leftX - rightPad);
  let y = 10;

  if (title) {
    ctx.font = "600 12.5px Inter, system-ui, sans-serif";
    ctx.fillStyle = "#0f172a";
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const tLines = wrapTextLines(ctx, title, maxW, 2);
    for (const ln of tLines) {
      ctx.fillText(ln, leftX, y);
      y += 15;
    }
    y += 3;
  }

  const validLegends = (legendItems || []).filter((s) => s && s.name);
  if (validLegends.length > 0) {
    ctx.font = "500 10.5px Inter, system-ui, sans-serif";
    const rowH = 15;
    const rows = [[]];
    let rowW = 0;
    const swatchW = isLineStyle ? 14 : 9;

    for (const item of validLegends) {
      const tw = ctx.measureText(item.name).width;
      const itemW = swatchW + 5 + tw + 14;
      if (rows[rows.length - 1].length > 0 && rowW + itemW > maxW) {
        rows.push([]);
        rowW = 0;
      }
      rows[rows.length - 1].push({ item, tw, itemW });
      rowW += itemW;
    }

    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (const r of rows) {
      let lx = leftX;
      const cy = y + 6;
      for (const { item, tw, itemW } of r) {
        if (isLineStyle) {
          ctx.strokeStyle = item.color || "#2563eb";
          ctx.lineWidth = 2.4;
          ctx.setLineDash(item.dashed ? [4, 3] : []);
          ctx.beginPath();
          ctx.moveTo(lx, cy);
          ctx.lineTo(lx + swatchW, cy);
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          ctx.fillStyle = item.color || "#2563eb";
          ctx.fillRect(lx, cy - 4, swatchW, 8);
        }
        ctx.fillStyle = "#334155";
        ctx.fillText(item.name, lx + swatchW + 5, cy);
        lx += itemW;
      }
      y += rowH;
    }
    y += 4;
  }

  return Math.max(24, y);
}

export function drawLineChart(canvas, seriesList, opts = {}) {
  const w = getContainerWidth(canvas);
  const baseH = opts.height || 248;

  // Measure header & axis margins on current context before allocating final canvas dimensions
  const probeCtx = canvas.getContext("2d");
  probeCtx.font = "600 12.5px Inter, system-ui, sans-serif";
  const titleLines = opts.title ? wrapTextLines(probeCtx, opts.title, Math.max(120, w - 24), 2).length : 0;

  probeCtx.font = "500 10.5px Inter, system-ui, sans-serif";
  let legendRows = 0;
  const validSer = (seriesList || []).filter((s) => s && s.name);
  if (validSer.length > 0 && opts.showLegend !== false) {
    legendRows = 1;
    let rw = 0;
    const maxLW = Math.max(120, w - 24);
    for (const s of validSer) {
      const iw = 14 + 5 + probeCtx.measureText(s.name).width + 14;
      if (rw > 0 && rw + iw > maxLW) {
        legendRows += 1;
        rw = iw;
      } else {
        rw += iw;
      }
    }
  }

  const headerH = (titleLines > 0 ? 10 + titleLines * 15 + 3 : 10) + (legendRows > 0 ? legendRows * 15 + 4 : 0);

  let xMin = Infinity, xMax = -Infinity, yMin = Infinity, yMax = -Infinity;
  let hasData = false;
  for (const s of seriesList || []) {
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
    const ctx = allocCanvas(canvas, w, baseH);
    layoutAndDrawHeader(ctx, opts.title, opts.showLegend === false ? [] : seriesList, w, 12, 12, true);
    ctx.fillStyle = "#64748b";
    ctx.font = "12px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.emptyText || "Sin datos aún — inicia o avanza la simulación", w * 0.5, (headerH + baseH) * 0.5);
    return;
  }

  if (opts.yMin !== undefined) yMin = opts.yMin;
  if (opts.yMax !== undefined) yMax = opts.yMax;
  if (opts.xMin !== undefined) xMin = opts.xMin;
  if (opts.xMax !== undefined) xMax = opts.xMax;
  if (xMin === xMax && xMin >= 0) xMax = xMin + 1.0;

  const yTicks = niceTicks(yMin, yMax, 5);
  const xTicks = niceTicks(xMin, xMax, 5);
  const yLo = opts.yMin !== undefined ? opts.yMin : yTicks[0];
  const yHi = opts.yMax !== undefined ? opts.yMax : yTicks[yTicks.length - 1];
  const xLo = opts.xMin !== undefined ? opts.xMin : xTicks[0];
  const xHi = opts.xMax !== undefined ? opts.xMax : xTicks[xTicks.length - 1];
  const xSpan = Math.max(1e-9, xHi - xLo);
  const ySpan = Math.max(1e-9, yHi - yLo);

  probeCtx.font = "10.5px ui-monospace, SFMono-Regular, monospace";
  let maxYTickW = 24;
  for (const yt of yTicks) {
    if (yt < yLo - 1e-9 || yt > yHi + 1e-9) continue;
    maxYTickW = Math.max(maxYTickW, probeCtx.measureText(fmtTick(yt)).width);
  }
  const lastXTickW = xTicks.length ? probeCtx.measureText(fmtTick(xTicks[xTicks.length - 1])).width : 20;

  const padLeft = Math.max(46, Math.ceil(maxYTickW) + (opts.yLabel ? 28 : 12));
  const padRight = Math.max(18, Math.ceil(lastXTickW * 0.5) + 8);
  const padBottom = opts.xLabel ? 40 : 24;
  const padTop = Math.max(28, headerH + 4);
  const minPlotH = opts.minPlotH || 145;
  const h = Math.max(baseH, padTop + minPlotH + padBottom);
  const plotW = Math.max(60, w - padLeft - padRight);
  const plotH = Math.max(60, h - padTop - padBottom);

  const ctx = allocCanvas(canvas, w, h);
  layoutAndDrawHeader(ctx, opts.title, opts.showLegend === false ? [] : seriesList, w, 12, 12, true);

  const toPxX = (x) => padLeft + ((x - xLo) / xSpan) * plotW;
  const toPxY = (y) => padTop + plotH - ((y - yLo) / ySpan) * plotH;

  // Gridlines & Y ticks
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#475569";
  ctx.font = "10.5px ui-monospace, SFMono-Regular, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";

  let lastDrawnY = Infinity;
  for (const yt of yTicks) {
    if (yt < yLo - 1e-9 || yt > yHi + 1e-9) continue;
    const py = toPxY(yt);
    ctx.beginPath();
    ctx.moveTo(padLeft, py);
    ctx.lineTo(padLeft + plotW, py);
    ctx.stroke();
    if (Math.abs(lastDrawnY - py) >= 16) {
      ctx.fillText(fmtTick(yt), padLeft - 6, py);
      lastDrawnY = py;
    }
  }

  // X ticks (collision-free spacing check)
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  let lastRightPx = -Infinity;
  for (const xt of xTicks) {
    if (xt < xLo - 1e-9 || xt > xHi + 1e-9) continue;
    const px = toPxX(xt);
    ctx.beginPath();
    ctx.moveTo(px, padTop);
    ctx.lineTo(px, padTop + plotH);
    ctx.stroke();

    const lbl = fmtTick(xt);
    const lw = ctx.measureText(lbl).width;
    const leftEdge = px - lw * 0.5;
    if (leftEdge >= lastRightPx + 12 && px + lw * 0.5 <= w - 4) {
      ctx.fillText(lbl, px, padTop + plotH + 5);
      lastRightPx = px + lw * 0.5;
    }
  }

  // Axis frame
  ctx.strokeStyle = "#94a3b8";
  ctx.strokeRect(padLeft, padTop, plotW, plotH);

  // Axis titles
  if (opts.xLabel) {
    ctx.fillStyle = "#475569";
    ctx.font = "500 11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(opts.xLabel, padLeft + plotW * 0.5, h - 5);
  }
  if (opts.yLabel) {
    ctx.save();
    ctx.translate(12, padTop + plotH * 0.5);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = "#475569";
    ctx.font = "500 11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.yLabel, 0, 0);
    ctx.restore();
  }

  // Optional horizontal & vertical reference lines
  if (opts.hLine !== undefined && opts.hLine !== null && opts.hLine >= yLo && opts.hLine <= yHi) {
    const py = toPxY(opts.hLine);
    ctx.save();
    ctx.strokeStyle = "#64748b";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(padLeft, py);
    ctx.lineTo(padLeft + plotW, py);
    ctx.stroke();
    ctx.restore();
  }
  if (opts.vLine !== undefined && opts.vLine !== null && opts.vLine >= xLo && opts.vLine <= xHi) {
    const px = toPxX(opts.vLine);
    ctx.save();
    ctx.strokeStyle = "#dc2626";
    ctx.setLineDash([4, 4]);
    ctx.beginPath();
    ctx.moveTo(px, padTop);
    ctx.lineTo(px, padTop + plotH);
    ctx.stroke();
    ctx.restore();
  }

  // Draw clipped series
  ctx.save();
  ctx.beginPath();
  ctx.rect(padLeft, padTop, plotW, plotH);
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
}

export function drawBarChart(canvas, categories, seriesList, opts = {}) {
  const w = getContainerWidth(canvas);
  const baseH = opts.height || 248;
  const probeCtx = canvas.getContext("2d");

  probeCtx.font = "600 12.5px Inter, system-ui, sans-serif";
  const titleLines = opts.title ? wrapTextLines(probeCtx, opts.title, Math.max(120, w - 24), 2).length : 0;

  probeCtx.font = "500 10.5px Inter, system-ui, sans-serif";
  const validSer = (seriesList || []).filter((s) => s && s.name);
  let legendRows = 0;
  if (validSer.length > 0 && opts.showLegend !== false) {
    legendRows = 1;
    let rw = 0;
    const maxLW = Math.max(120, w - 24);
    for (const s of validSer) {
      const iw = 9 + 5 + probeCtx.measureText(s.name).width + 14;
      if (rw > 0 && rw + iw > maxLW) {
        legendRows += 1;
        rw = iw;
      } else {
        rw += iw;
      }
    }
  }
  const headerH = (titleLines > 0 ? 10 + titleLines * 15 + 3 : 10) + (legendRows > 0 ? legendRows * 15 + 4 : 0);

  if (!categories || !categories.length || !seriesList.length) {
    const ctx = allocCanvas(canvas, w, baseH);
    layoutAndDrawHeader(ctx, opts.title, opts.showLegend === false ? [] : seriesList, w, 12, 12, false);
    ctx.fillStyle = "#64748b";
    ctx.font = "12px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.emptyText || "Sin datos aún", w * 0.5, (headerH + baseH) * 0.5);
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

  probeCtx.font = "10.5px ui-monospace, SFMono-Regular, monospace";
  let maxYTickW = 24;
  for (const yt of yTicks) {
    if (yt > yHi + 1e-9) continue;
    maxYTickW = Math.max(maxYTickW, probeCtx.measureText(fmtTick(yt)).width);
  }
  let padLeft = Math.max(46, Math.ceil(maxYTickW) + (opts.yLabel ? 28 : 12));
  const padRight = 16;

  // Determine optimal category label strategy (1-line horizontal -> 2-line wrap -> rotated -35 deg)
  const nCat = categories.length;
  const estPlotW = Math.max(80, w - padLeft - padRight);
  const estGroupW = estPlotW / nCat;
  probeCtx.font = "500 10.5px Inter, system-ui, sans-serif";
  const catStrings = categories.map((c) => String(c));
  const maxCatW = Math.max(...catStrings.map((lbl) => probeCtx.measureText(lbl).width));

  let labelMode = "horiz";
  let wrappedCats = null;
  if (maxCatW > estGroupW - 6) {
    const candidateWrap = catStrings.map((lbl) => wrapTextLines(probeCtx, lbl, Math.max(24, estGroupW - 6), 2));
    const fitsWrap = candidateWrap.every((lines, idx) => {
      const joined = lines.join(" ").replace(/…$/, "");
      return lines.length <= 2 && !lines[lines.length - 1].endsWith("…") && joined.length >= catStrings[idx].length * 0.85;
    });
    if (fitsWrap) {
      labelMode = "wrap2";
      wrappedCats = candidateWrap;
    } else {
      labelMode = "rot";
    }
  }

  const rotAngle = -0.61; // ~ -35 degrees
  let padBottom;
  if (labelMode === "horiz") {
    padBottom = opts.xLabel ? 40 : 24;
  } else if (labelMode === "wrap2") {
    padBottom = opts.xLabel ? 52 : 36;
  } else {
    const rotCats = catStrings.map((lbl) => (lbl.length > 28 ? lbl.slice(0, 27) + "…" : lbl));
    const maxRotW = Math.max(...rotCats.map((lbl) => probeCtx.measureText(lbl).width));
    const firstRotW = probeCtx.measureText(rotCats[0]).width;
    const leftNeed = Math.ceil(firstRotW * Math.cos(Math.abs(rotAngle)) - estGroupW * 0.5) + 10;
    if (leftNeed > padLeft) padLeft = Math.min(120, leftNeed);
    padBottom = Math.ceil(maxRotW * Math.sin(Math.abs(rotAngle)) + 16) + (opts.xLabel ? 20 : 6);
  }

  const topHeadroom = opts.showValues ? 16 : 6;
  const padTop = Math.max(28, headerH + topHeadroom);
  const minPlotH = opts.minPlotH || 140;
  const h = Math.max(baseH, padTop + minPlotH + padBottom);
  const plotW = Math.max(60, w - padLeft - padRight);
  const plotH = Math.max(60, h - padTop - padBottom);

  const ctx = allocCanvas(canvas, w, h);
  layoutAndDrawHeader(ctx, opts.title, opts.showLegend === false ? [] : seriesList, w, 12, 12, false);

  const toPxY = (v) => padTop + plotH - (v / Math.max(1e-9, yHi)) * plotH;

  // Grid & Y ticks
  ctx.strokeStyle = "#e2e8f0";
  ctx.lineWidth = 1;
  ctx.fillStyle = "#475569";
  ctx.font = "10.5px ui-monospace, SFMono-Regular, monospace";
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  let lastDrawnY = Infinity;
  for (const yt of yTicks) {
    if (yt > yHi + 1e-9) continue;
    const py = toPxY(yt);
    ctx.beginPath();
    ctx.moveTo(padLeft, py);
    ctx.lineTo(padLeft + plotW, py);
    ctx.stroke();
    if (Math.abs(lastDrawnY - py) >= 16) {
      ctx.fillText(fmtTick(yt), padLeft - 6, py);
      lastDrawnY = py;
    }
  }

  ctx.strokeStyle = "#94a3b8";
  ctx.strokeRect(padLeft, padTop, plotW, plotH);

  // Axis labels
  if (opts.xLabel) {
    ctx.fillStyle = "#475569";
    ctx.font = "500 11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(opts.xLabel, padLeft + plotW * 0.5, h - 5);
  }
  if (opts.yLabel) {
    ctx.save();
    ctx.translate(12, padTop + plotH * 0.5);
    ctx.rotate(-Math.PI / 2);
    ctx.fillStyle = "#475569";
    ctx.font = "500 11px Inter, system-ui, sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.yLabel, 0, 0);
    ctx.restore();
  }

  const nSer = seriesList.length;
  const groupW = plotW / nCat;
  const barW = Math.min(30, (groupW * 0.74) / nSer);
  const totalGroupBarW = barW * nSer;
  const catStride = labelMode === "rot" ? Math.max(1, Math.ceil(16 / Math.max(1, groupW))) : 1;
  let lastValRightPx = -Infinity;

  for (let cIdx = 0; cIdx < nCat; cIdx++) {
    const gx = padLeft + cIdx * groupW + (groupW - totalGroupBarW) * 0.5;
    for (let sIdx = 0; sIdx < nSer; sIdx++) {
      const val = seriesList[sIdx].values[cIdx] || 0;
      const bx = gx + sIdx * barW;
      const by = toPxY(val);
      const bh = padTop + plotH - by;
      ctx.fillStyle = seriesList[sIdx].color || "#2563eb";
      ctx.fillRect(bx + 1, by, Math.max(2, barW - 2), Math.max(0, bh));

      if (opts.showValues && val > 0 && barW >= 16) {
        let valText = fmtTick(val);
        ctx.font = "10px ui-monospace, SFMono-Regular, monospace";
        let tw = ctx.measureText(valText).width;
        if (tw > barW + 2 && Math.abs(val) < 10 && Math.abs(val) >= 0.01) {
          valText = val.toFixed(2).replace(/0+$/, "").replace(/\.$/, "");
          tw = ctx.measureText(valText).width;
        }
        const cxBar = bx + barW * 0.5;
        const leftEdge = cxBar - tw * 0.5;
        if (tw <= barW + 2 && leftEdge >= lastValRightPx + 4) {
          ctx.fillStyle = "#1e293b";
          ctx.textAlign = "center";
          ctx.textBaseline = "bottom";
          ctx.fillText(valText, cxBar, Math.max(padTop - 2, by - 2));
          lastValRightPx = cxBar + tw * 0.5;
        }
      }
    }

    // Category label (skip intermediate labels only when crowded)
    if (cIdx % catStride !== 0) continue;
    const cx = padLeft + (cIdx + 0.5) * groupW;
    ctx.fillStyle = "#334155";
    ctx.font = "500 10.5px Inter, system-ui, sans-serif";

    if (labelMode === "horiz") {
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(catStrings[cIdx], cx, padTop + plotH + 6);
    } else if (labelMode === "wrap2" && wrappedCats) {
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      const lines = wrappedCats[cIdx];
      for (let li = 0; li < lines.length; li++) {
        ctx.fillText(lines[li], cx, padTop + plotH + 5 + li * 13);
      }
    } else {
      let lbl = catStrings[cIdx];
      if (lbl.length > 28) lbl = lbl.slice(0, 27) + "…";
      ctx.save();
      ctx.translate(cx + 2, padTop + plotH + 7);
      ctx.rotate(rotAngle);
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(lbl, 0, 0);
      ctx.restore();
    }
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
  drawBarChart(
    canvas,
    cats,
    [{ name: opts.seriesName || "Frecuencia", color: opts.color || "#8b5cf6", values: counts }],
    { xLabel: "Tiempo [s]", yLabel: "Muestras", ...opts }
  );
}
